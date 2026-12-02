//! End-to-end OCR orchestration: validate, route, render, recognize, assemble.

use std::io::Cursor;
use std::path::Path;
use std::time::Instant;

use exif::{In, Reader as ExifReader, Tag};
use image::{DynamicImage, ImageFormat, ImageReader};
use imgopt_ocr_domain::{
    DEFAULT_DPI, OcrContentType, OcrDocument, OcrError, OcrLimits, OcrPage, OcrSource,
};
use tracing::debug;

use crate::ocr::OcrBackend;
use crate::pdf::PdfEngine;
use crate::types::{OcrResult, OcrStats};

/// Orchestrates PDF routing, page rendering, and local OCR.
pub struct OcrPipeline<P, O> {
    pdf: P,
    ocr: O,
    limits: OcrLimits,
    dpi: u32,
}

impl<P: PdfEngine, O: OcrBackend> OcrPipeline<P, O> {
    pub fn new(pdf: P, ocr: O, limits: OcrLimits) -> Self {
        Self {
            pdf,
            ocr,
            limits,
            dpi: DEFAULT_DPI,
        }
    }

    /// Override the PDF render resolution. Values outside `1..=max_dpi` fail
    /// before any PDF work starts.
    pub fn with_dpi(mut self, dpi: u32) -> Result<Self, OcrError> {
        self.limits.validate_dpi(dpi)?;
        self.dpi = dpi;
        Ok(self)
    }

    pub fn limits(&self) -> OcrLimits {
        self.limits
    }

    pub fn dpi(&self) -> u32 {
        self.dpi
    }

    /// Process an in-memory upload.
    pub async fn process(&self, filename: &str, bytes: &[u8]) -> Result<OcrResult, OcrError> {
        let started = Instant::now();
        self.limits.validate_bytes(bytes.len())?;
        let content_type = OcrContentType::from_bytes(bytes).ok_or(OcrError::UnsupportedType)?;
        match content_type {
            OcrContentType::Pdf => self.process_pdf(filename, bytes, started).await,
            OcrContentType::Png | OcrContentType::Jpeg => {
                self.process_image(filename, bytes, content_type, started)
            }
        }
    }

    /// Process a file from disk. The file name is preserved in the result.
    pub async fn process_file(&self, path: &Path) -> Result<OcrResult, OcrError> {
        let metadata = std::fs::metadata(path).map_err(OcrError::io)?;
        let bytes = metadata.len();
        if bytes > self.limits.max_bytes {
            return Err(OcrError::TooLarge {
                bytes,
                max: self.limits.max_bytes,
            });
        }
        let bytes = std::fs::read(path).map_err(OcrError::io)?;
        let filename = path
            .file_name()
            .and_then(|name| name.to_str())
            .unwrap_or("upload");
        self.process(filename, &bytes).await
    }

    async fn process_pdf(
        &self,
        filename: &str,
        bytes: &[u8],
        started: Instant,
    ) -> Result<OcrResult, OcrError> {
        let temp = tempfile::Builder::new()
            .prefix("imgopt-ocr-")
            .suffix(".pdf")
            .tempfile()
            .map_err(OcrError::io)?;
        std::fs::write(temp.path(), bytes).map_err(OcrError::io)?;
        let path = temp.path();

        let mut infos = self.pdf.inspect(path, self.limits.max_pages).await?;
        infos.sort_by_key(|page| page.number);
        let page_count = u32::try_from(infos.len()).map_err(|_| OcrError::InvalidPdf {
            message: "page count does not fit in u32".to_string(),
        })?;
        self.limits.validate_pages(page_count)?;
        for (index, info) in infos.iter().enumerate() {
            if info.number != index as u32 + 1 {
                return Err(OcrError::InvalidPdf {
                    message: format!(
                        "expected page {}, router returned page {}",
                        index + 1,
                        info.number
                    ),
                });
            }
        }

        let text_pages: Vec<u32> = infos
            .iter()
            .filter(|page| !page.needs_ocr)
            .map(|page| page.number)
            .collect();
        let ocr_pages: Vec<u32> = infos
            .iter()
            .filter(|page| page.needs_ocr)
            .map(|page| page.number)
            .collect();
        debug!(
            pages = page_count,
            text_pages = text_pages.len(),
            ocr_pages = ocr_pages.len(),
            "PDF routed"
        );

        let mut stats = OcrStats {
            text_pages: text_pages.len() as u32,
            ocr_pages: ocr_pages.len() as u32,
            ..Default::default()
        };
        let mut pages: Vec<Option<OcrPage>> = (0..page_count).map(|_| None).collect();

        if !text_pages.is_empty() {
            let text_started = Instant::now();
            let text_layers = self.pdf.extract_text(path, &text_pages).await?;
            stats.text_layer_ms = text_started.elapsed().as_millis() as u64;
            for layer in text_layers {
                let index = (layer.number - 1) as usize;
                pages[index] = Some(OcrPage::text_layer(
                    layer.number,
                    layer.text,
                    layer.markdown,
                ));
            }
        }

        for number in ocr_pages {
            let render_started = Instant::now();
            let rendered = self.pdf.render(path, &[number], self.dpi).await?;
            stats.render_ms += render_started.elapsed().as_millis() as u64;
            let rendered = rendered
                .into_iter()
                .find(|page| page.number == number)
                .ok_or_else(|| OcrError::page(number, "renderer returned no page"))?;
            // Reject oversized pages before decoding the PNG, not after.
            self.limits
                .validate_image_pixels(rendered.width, rendered.height)?;

            let image = image::load_from_memory_with_format(&rendered.png, ImageFormat::Png)
                .map_err(|error| OcrError::page(number, error))?;
            let image = image.to_rgb8();
            let width = image.width();
            let height = image.height();
            self.limits.validate_image_pixels(width, height)?;

            let ocr_started = Instant::now();
            let text = self.ocr.recognize(image).map_err(|error| match error {
                OcrError::Ocr { message } => OcrError::page(number, message),
                OcrError::Io { message } => OcrError::page(number, message),
                other => other,
            })?;
            stats.ocr_ms += ocr_started.elapsed().as_millis() as u64;
            pages[(number - 1) as usize] = Some(OcrPage::ocr(
                number,
                text.text,
                text.confidence,
                width,
                height,
            ));
        }

        let pages = complete_pages(pages)?;
        let source = OcrSource::new(
            filename,
            OcrContentType::Pdf,
            bytes.len() as u64,
            page_count,
            Some(self.dpi),
        );
        stats.total_ms = started.elapsed().as_millis() as u64;
        Ok(OcrResult {
            document: OcrDocument::new(source, pages),
            stats,
        })
    }

    fn process_image(
        &self,
        filename: &str,
        bytes: &[u8],
        content_type: OcrContentType,
        started: Instant,
    ) -> Result<OcrResult, OcrError> {
        let format = match content_type {
            OcrContentType::Png => ImageFormat::Png,
            OcrContentType::Jpeg => ImageFormat::Jpeg,
            OcrContentType::Pdf => unreachable!("PDF handled by the PDF path"),
        };
        let mut reader = ImageReader::new(Cursor::new(bytes));
        reader.set_format(format);
        let mut image_limits = image::Limits::default();
        image_limits.max_image_width = Some(20_000);
        image_limits.max_image_height = Some(20_000);
        image_limits.max_alloc = Some(self.limits.max_image_pixels.saturating_mul(4));
        reader.limits(image_limits);
        let image = reader.decode().map_err(OcrError::image)?;
        let image = apply_exif_orientation(image, bytes);
        let image = image.to_rgb8();
        self.limits
            .validate_image_pixels(image.width(), image.height())?;

        let width = image.width();
        let height = image.height();
        let ocr_started = Instant::now();
        let text = self.ocr.recognize(image).map_err(|error| match error {
            OcrError::Ocr { message } => OcrError::page(1, message),
            OcrError::Io { message } => OcrError::page(1, message),
            other => other,
        })?;
        let ocr_ms = ocr_started.elapsed().as_millis() as u64;

        let source = OcrSource::new(filename, content_type, bytes.len() as u64, 1, None);
        let page = OcrPage::ocr(1, text.text, text.confidence, width, height);
        Ok(OcrResult {
            document: OcrDocument::new(source, vec![page]),
            stats: OcrStats {
                total_ms: started.elapsed().as_millis() as u64,
                text_layer_ms: 0,
                render_ms: 0,
                ocr_ms,
                text_pages: 0,
                ocr_pages: 1,
            },
        })
    }
}

fn complete_pages(pages: Vec<Option<OcrPage>>) -> Result<Vec<OcrPage>, OcrError> {
    pages
        .into_iter()
        .enumerate()
        .map(|(index, page)| {
            page.ok_or_else(|| {
                OcrError::page(index as u32 + 1, "pipeline did not produce this page")
            })
        })
        .collect()
}

fn apply_exif_orientation(image: DynamicImage, bytes: &[u8]) -> DynamicImage {
    let reader = ExifReader::new();
    let Ok(exif) = reader.read_from_container(&mut Cursor::new(bytes)) else {
        return image;
    };
    let Some(field) = exif.get_field(Tag::Orientation, In::PRIMARY) else {
        return image;
    };
    let Some(orientation) = field.value.get_uint(0) else {
        return image;
    };
    orient_image(image, orientation)
}

fn orient_image(image: DynamicImage, orientation: u32) -> DynamicImage {
    match orientation {
        2 => image.fliph(),
        3 => image.rotate180(),
        4 => image.flipv(),
        5 => image.rotate90().fliph(),
        6 => image.rotate90(),
        7 => image.rotate270().fliph(),
        8 => image.rotate270(),
        _ => image,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use image::{Rgb, RgbImage};

    fn striped() -> DynamicImage {
        DynamicImage::ImageRgb8(RgbImage::from_fn(2, 1, |x, _| {
            if x == 0 {
                Rgb([255, 0, 0])
            } else {
                Rgb([0, 0, 255])
            }
        }))
    }

    #[test]
    fn exif_orientation_rotates_and_mirrors() {
        assert_eq!(orient_image(striped(), 1).width(), 2);
        assert_eq!(orient_image(striped(), 3).width(), 2);
        assert_eq!(orient_image(striped(), 6).width(), 1);
        assert_eq!(orient_image(striped(), 6).height(), 2);
        assert_eq!(orient_image(striped(), 8).width(), 1);
        assert_eq!(orient_image(striped(), 8).height(), 2);
        let mirrored = orient_image(striped(), 2).to_rgb8();
        assert_eq!(mirrored.get_pixel(0, 0), &Rgb([0, 0, 255]));
    }
}
