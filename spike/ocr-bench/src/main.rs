use std::env;
use std::fs;
use std::path::{Path, PathBuf};
use std::time::Instant;

use anyhow::{bail, Context, Result};
use oar_ocr::core::config::OrtSessionConfig;
use oar_ocr::domain::tasks::TextDetectionConfig;
use oar_ocr::prelude::*;
use serde::Serialize;

// The bookworm toolchain links `hypot`/`hypotf` against libm's GLIBC_2.35
// symbol version, which Lambda AL2023 (glibc 2.34) does not provide. Defining
// them here keeps the spike binary runnable on AL2023 without changing the
// ONNX Runtime library, which only needs glibc 2.27.
#[no_mangle]
pub extern "C" fn hypot(x: f64, y: f64) -> f64 {
    let x = x.abs();
    let y = y.abs();
    let (high, low) = if x >= y { (x, y) } else { (y, x) };
    if high == 0.0 {
        0.0
    } else {
        let ratio = low / high;
        high * (1.0 + ratio * ratio).sqrt()
    }
}

#[no_mangle]
pub extern "C" fn hypotf(x: f32, y: f32) -> f32 {
    hypot(f64::from(x), f64::from(y)) as f32
}

#[derive(Debug, Serialize)]
#[serde(rename_all = "camelCase")]
struct BenchmarkResult {
    model: String,
    build_ms: f64,
    pages: Vec<PageResult>,
}

#[derive(Debug, Serialize)]
#[serde(rename_all = "camelCase")]
struct PageResult {
    input: String,
    width: u32,
    height: u32,
    inference_ms: f64,
    text: String,
    regions: Vec<RegionResult>,
}

#[derive(Debug, Serialize)]
struct RegionResult {
    text: String,
    confidence: f32,
    bbox: [f32; 4],
}

fn arg_values(args: &[String], name: &str) -> Vec<String> {
    let mut values = Vec::new();
    let mut index = 0;
    while index < args.len() {
        if args[index] == name {
            if let Some(value) = args.get(index + 1) {
                values.push(value.clone());
                index += 2;
                continue;
            }
        }
        index += 1;
    }
    values
}

fn arg_value(args: &[String], name: &str) -> Option<String> {
    arg_values(args, name).into_iter().next()
}

fn parse_size(raw: &str) -> Result<(PpOcrV6Size, &'static str)> {
    match raw.to_ascii_lowercase().as_str() {
        "tiny" => Ok((PpOcrV6Size::Tiny, "tiny")),
        "small" => Ok((PpOcrV6Size::Small, "small")),
        "medium" => Ok((PpOcrV6Size::Medium, "medium")),
        other => bail!("unknown model size: {other}"),
    }
}

fn main() -> Result<()> {
    let args: Vec<String> = env::args().collect();
    let inputs = arg_values(&args, "--input");
    if inputs.is_empty() {
        bail!("at least one --input is required");
    }
    let size_name = arg_value(&args, "--size").unwrap_or_else(|| "small".to_string());
    let (size, model) = parse_size(&size_name)?;
    let out = arg_value(&args, "--out");
    let text_dir = arg_value(&args, "--text-dir").map(PathBuf::from);
    let repeat: u32 = arg_value(&args, "--repeat")
        .unwrap_or_else(|| "1".to_string())
        .parse()
        .context("--repeat must be an integer")?;
    let threads: Option<usize> = arg_value(&args, "--threads")
        .map(|value| value.parse().context("--threads must be an integer"))
        .transpose()?;
    let region_batch: Option<usize> = arg_value(&args, "--region-batch")
        .map(|value| value.parse().context("--region-batch must be an integer"))
        .transpose()?;
    let det_limit: Option<u32> = arg_value(&args, "--det-limit")
        .map(|value| value.parse().context("--det-limit must be an integer"))
        .transpose()?;

    let build_start = Instant::now();
    let mut builder = OAROCRBuilder::pp_ocrv6(size);
    if let Some(limit) = det_limit {
        builder = builder.text_detection_config(TextDetectionConfig {
            limit_side_len: Some(limit),
            ..Default::default()
        });
    }
    if let Some(threads) = threads {
        builder = builder.ort_session(OrtSessionConfig::new().with_intra_threads(threads));
    }
    if let Some(batch) = region_batch {
        builder = builder.region_batch_size(batch);
    }
    let ocr = builder.build().context("build OCR pipeline")?;
    let build_ms = build_start.elapsed().as_secs_f64() * 1_000.0;

    if let Some(directory) = &text_dir {
        fs::create_dir_all(directory).with_context(|| format!("create {}", directory.display()))?;
    }

    let mut pages = Vec::with_capacity(inputs.len());
    for input in inputs {
        let image = load_image(Path::new(&input)).with_context(|| format!("load {input}"))?;
        let width = image.width();
        let height = image.height();

        let mut inference_ms = 0.0;
        let mut results = Vec::new();
        for _ in 0..repeat.max(1) {
            let inference_start = Instant::now();
            results = ocr
                .predict(vec![image.clone()])
                .with_context(|| format!("OCR {input}"))?;
            inference_ms = inference_start.elapsed().as_secs_f64() * 1_000.0;
        }

        let result = results.into_iter().next().context("OCR returned no page")?;
        let mut regions: Vec<RegionResult> = result
            .text_regions
            .iter()
            .map(|region| {
                let bbox = &region.bounding_box;
                RegionResult {
                    text: region
                        .text
                        .as_ref()
                        .map(|text| text.to_string())
                        .unwrap_or_default(),
                    confidence: region.confidence.unwrap_or(0.0),
                    bbox: [bbox.x_min(), bbox.y_min(), bbox.x_max(), bbox.y_max()],
                }
            })
            .collect();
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

        if let Some(directory) = &text_dir {
            let stem = Path::new(&input)
                .file_stem()
                .and_then(|value| value.to_str())
                .unwrap_or("page");
            fs::write(directory.join(format!("{stem}.txt")), &text)
                .with_context(|| format!("write text for {input}"))?;
        }

        pages.push(PageResult {
            input,
            width,
            height,
            inference_ms,
            text,
            regions,
        });
    }

    let output = BenchmarkResult {
        model: model.to_string(),
        build_ms,
        pages,
    };
    let json = serde_json::to_string_pretty(&output)?;
    if let Some(path) = out {
        fs::write(&path, &json).with_context(|| format!("write {path}"))?;
    } else {
        println!("{json}");
    }
    Ok(())
}
