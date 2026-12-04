//! Local PP-OCRv6 backend.
//!
//! `oar-ocr` builds its ONNX Runtime sessions lazily so a text-only PDF never
//! loads the models. Model files are always read from disk; the pipeline never
//! downloads weights at runtime.

use std::path::{Path, PathBuf};
use std::sync::Mutex;

use image::RgbImage;
use imgopt_ocr_domain::OcrError;
use oar_ocr::core::config::OrtGraphOptimizationLevel;
use oar_ocr::core::config::OrtSessionConfig;
use oar_ocr::domain::tasks::TextDetectionConfig;
use oar_ocr::prelude::*;

use crate::types::{OcrRegion, OcrText};

/// Model sizes exposed by the product. Medium is intentionally omitted: it
/// added no measurable CER gain over small on the phase-0 corpus and was 4.6x
/// slower.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum OcrModelSize {
    Tiny,
    Small,
}

impl OcrModelSize {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Tiny => "tiny",
            Self::Small => "small",
        }
    }

    pub fn parse(value: &str) -> Option<Self> {
        match value.to_ascii_lowercase().as_str() {
            "tiny" => Some(Self::Tiny),
            "small" => Some(Self::Small),
            _ => None,
        }
    }

    /// Detection model, recognition model, and matching dictionary.
    pub fn file_names(self) -> (&'static str, &'static str, &'static str) {
        match self {
            Self::Tiny => (
                "pp-ocrv6_tiny_det.onnx",
                "pp-ocrv6_tiny_rec.onnx",
                "ppocrv6_tiny_dict.txt",
            ),
            Self::Small => (
                "pp-ocrv6_small_det.onnx",
                "pp-ocrv6_small_rec.onnx",
                "ppocrv6_dict.txt",
            ),
        }
    }
}

/// Paths to the three PP-OCRv6 artifacts.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ModelPaths {
    pub det: PathBuf,
    pub rec: PathBuf,
    pub dict: PathBuf,
}

impl ModelPaths {
    /// Resolve the names of `size` inside `directory`.
    pub fn in_dir(directory: &Path, size: OcrModelSize) -> Self {
        let (det, rec, dict) = size.file_names();
        Self {
            det: directory.join(det),
            rec: directory.join(rec),
            dict: directory.join(dict),
        }
    }

    /// Fail with a message naming the first missing artifact.
    pub fn validate(&self) -> Result<(), OcrError> {
        for path in [&self.det, &self.rec, &self.dict] {
            if !path.is_file() {
                return Err(OcrError::Ocr {
                    message: format!("missing OCR model file: {}", path.display()),
                });
            }
        }
        Ok(())
    }
}

/// Runtime knobs for the local OCR engine.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct OcrRuntimeConfig {
    /// ONNX Runtime intra-op threads.
    pub threads: usize,
    /// Detector input long-side limit in pixels.
    pub det_limit: u32,
    /// Recognition crops batched per inference. `None` keeps the `oar-ocr`
    /// default for the selected model.
    pub region_batch: Option<usize>,
    /// Pages batched per inference. `None` keeps the `oar-ocr` default.
    pub image_batch: Option<usize>,
    /// ONNX Runtime graph optimization level, `0..=3`.
    pub optimization_level: u8,
    /// ONNX Runtime spin-wait policy. `None` leaves the ORT default.
    pub allow_spinning: Option<bool>,
}

impl Default for OcrRuntimeConfig {
    fn default() -> Self {
        Self {
            threads: 2,
            det_limit: 960,
            region_batch: None,
            image_batch: None,
            optimization_level: 1,
            allow_spinning: None,
        }
    }
}

impl OcrRuntimeConfig {
    fn graph_optimization(&self) -> OrtGraphOptimizationLevel {
        match self.optimization_level {
            0 => OrtGraphOptimizationLevel::DisableAll,
            1 => OrtGraphOptimizationLevel::Level1,
            2 => OrtGraphOptimizationLevel::Level2,
            _ => OrtGraphOptimizationLevel::Level3,
        }
    }
}

/// Port for local recognition. Tests use a fake; production uses [`OarOcr`].
///
/// The pipeline shares one backend per worker across scoped OS threads, so
/// implementations must be safe to call from any thread.
pub trait OcrBackend: Send + Sync {
    fn recognize(&self, image: RgbImage) -> Result<OcrText, OcrError>;
}

/// `oar-ocr` + PP-OCRv6 adapter.
pub struct OarOcr {
    models: ModelPaths,
    config: OcrRuntimeConfig,
    engine: Mutex<Option<OAROCR>>,
}

impl OarOcr {
    pub fn new(models: ModelPaths, config: OcrRuntimeConfig) -> Result<Self, OcrError> {
        if config.threads == 0 {
            return Err(OcrError::Ocr {
                message: "OCR threads must be at least 1".to_string(),
            });
        }
        if config.det_limit == 0 {
            return Err(OcrError::Ocr {
                message: "OCR detector limit must be at least 1".to_string(),
            });
        }
        if config.optimization_level > 3 {
            return Err(OcrError::Ocr {
                message: "OCR optimization level must be between 0 and 3".to_string(),
            });
        }
        for (name, value) in [
            ("region batch", config.region_batch),
            ("image batch", config.image_batch),
        ] {
            if value == Some(0) {
                return Err(OcrError::Ocr {
                    message: format!("OCR {name} size must be at least 1"),
                });
            }
        }
        Ok(Self {
            models,
            config,
            engine: Mutex::new(None),
        })
    }

    /// Load the ONNX models and build the sessions now instead of on the first
    /// page. Useful for measuring cold start and for warming a Lambda instance.
    pub fn warm_up(&self) -> Result<(), OcrError> {
        let _guard = self.ensure_engine()?;
        Ok(())
    }

    fn ensure_engine(&self) -> Result<std::sync::MutexGuard<'_, Option<OAROCR>>, OcrError> {
        let mut guard = self.engine.lock().map_err(|_| OcrError::Ocr {
            message: "OCR engine lock poisoned".to_string(),
        })?;
        if guard.is_none() {
            self.models.validate()?;
            let mut session = OrtSessionConfig::new()
                .with_intra_threads(self.config.threads)
                .with_optimization_level(self.config.graph_optimization());
            if let Some(allow_spinning) = self.config.allow_spinning {
                let value = if allow_spinning { "1" } else { "0" };
                session = session
                    .add_config_entry("session.intra_op.allow_spinning", value)
                    .add_config_entry("session.inter_op.allow_spinning", value);
            }
            let mut builder = OAROCRBuilder::new(
                self.models.det.as_path(),
                self.models.rec.as_path(),
                self.models.dict.as_path(),
            )
            .text_detection_config(TextDetectionConfig {
                limit_side_len: Some(self.config.det_limit),
                ..Default::default()
            })
            .ort_session(session);
            if let Some(size) = self.config.region_batch {
                builder = builder.region_batch_size(size);
            }
            if let Some(size) = self.config.image_batch {
                builder = builder.image_batch_size(size);
            }
            let engine = builder.build().map_err(OcrError::ocr)?;
            *guard = Some(engine);
        }
        Ok(guard)
    }
}

impl OcrBackend for OarOcr {
    fn recognize(&self, image: RgbImage) -> Result<OcrText, OcrError> {
        let guard = self.ensure_engine()?;
        let engine = guard.as_ref().expect("engine initialized above");
        let mut results = engine.predict(vec![image]).map_err(OcrError::ocr)?;
        let result = results
            .pop()
            .ok_or_else(|| OcrError::ocr("OCR returned no page"))?;

        let mut regions: Vec<OcrRegion> = result
            .text_regions
            .iter()
            .filter_map(|region| {
                let text = region
                    .text
                    .as_ref()
                    .map(|text| text.to_string())
                    .unwrap_or_default();
                if text.trim().is_empty() {
                    return None;
                }
                let bbox = &region.bounding_box;
                let confidence = region.confidence.unwrap_or(0.0);
                Some(OcrRegion {
                    text,
                    confidence: if confidence.is_finite() {
                        confidence.clamp(0.0, 1.0)
                    } else {
                        0.0
                    },
                    bbox: [bbox.x_min(), bbox.y_min(), bbox.x_max(), bbox.y_max()],
                })
            })
            .collect();
        // Detection order is generally reading order already; sorting by top
        // edge and then left edge makes it deterministic for tests and batches.
        regions.sort_by(|left, right| {
            left.bbox[1]
                .total_cmp(&right.bbox[1])
                .then(left.bbox[0].total_cmp(&right.bbox[0]))
        });

        let text = regions
            .iter()
            .map(|region| region.text.as_str())
            .collect::<Vec<_>>()
            .join("\n");
        let confidence = weighted_confidence(&regions);
        Ok(OcrText {
            text,
            confidence,
            regions,
        })
    }
}

fn weighted_confidence(regions: &[OcrRegion]) -> Option<f32> {
    let mut weighted = 0.0_f32;
    let mut weight = 0_u32;
    for region in regions {
        let characters = region.text.chars().count().max(1) as u32;
        weighted += region.confidence * characters as f32;
        weight += characters;
    }
    if weight == 0 {
        return None;
    }
    let mean = weighted / weight as f32;
    mean.is_finite().then(|| mean.clamp(0.0, 1.0))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn model_names_match_the_pinned_release() {
        assert_eq!(
            OcrModelSize::Tiny.file_names(),
            (
                "pp-ocrv6_tiny_det.onnx",
                "pp-ocrv6_tiny_rec.onnx",
                "ppocrv6_tiny_dict.txt"
            )
        );
        assert_eq!(
            OcrModelSize::Small.file_names(),
            (
                "pp-ocrv6_small_det.onnx",
                "pp-ocrv6_small_rec.onnx",
                "ppocrv6_dict.txt"
            )
        );
        assert_eq!(OcrModelSize::parse("SMALL"), Some(OcrModelSize::Small));
        assert_eq!(OcrModelSize::parse("medium"), None);
    }

    #[test]
    fn rejects_invalid_runtime_config() {
        let models = ModelPaths::in_dir(Path::new("models"), OcrModelSize::Small);
        assert!(
            OarOcr::new(
                models.clone(),
                OcrRuntimeConfig {
                    threads: 0,
                    det_limit: 960,
                    ..OcrRuntimeConfig::default()
                }
            )
            .is_err()
        );
        assert!(
            OarOcr::new(
                models.clone(),
                OcrRuntimeConfig {
                    threads: 1,
                    det_limit: 0,
                    ..OcrRuntimeConfig::default()
                }
            )
            .is_err()
        );
        for config in [
            OcrRuntimeConfig {
                region_batch: Some(0),
                ..OcrRuntimeConfig::default()
            },
            OcrRuntimeConfig {
                image_batch: Some(0),
                ..OcrRuntimeConfig::default()
            },
            OcrRuntimeConfig {
                optimization_level: 4,
                ..OcrRuntimeConfig::default()
            },
        ] {
            assert!(
                OarOcr::new(models.clone(), config).is_err(),
                "invalid tuning config must be rejected"
            );
        }
    }

    #[test]
    fn default_runtime_config_is_the_pinned_baseline() {
        let config = OcrRuntimeConfig::default();
        assert_eq!(config.threads, 2);
        assert_eq!(config.det_limit, 960);
        assert_eq!(config.region_batch, None);
        assert_eq!(config.image_batch, None);
        assert_eq!(config.optimization_level, 1);
        assert_eq!(config.allow_spinning, None);
    }

    #[test]
    fn confidence_is_length_weighted() {
        let regions = vec![
            OcrRegion {
                text: "aaaa".to_string(),
                confidence: 0.5,
                bbox: [0.0, 0.0, 1.0, 1.0],
            },
            OcrRegion {
                text: "b".to_string(),
                confidence: 1.0,
                bbox: [0.0, 1.0, 1.0, 2.0],
            },
        ];
        let confidence = weighted_confidence(&regions).expect("confidence");
        assert!((confidence - 0.6).abs() < 1e-6);
    }
}
