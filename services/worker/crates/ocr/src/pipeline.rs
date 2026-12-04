//! End-to-end OCR orchestration: validate, route, render, recognize, assemble.

use std::io::Cursor;
use std::path::Path;
use std::sync::Mutex;
use std::sync::atomic::{AtomicBool, AtomicU64, AtomicUsize, Ordering};
use std::time::Instant;

use exif::{In, Reader as ExifReader, Tag};
use image::{DynamicImage, ImageFormat, ImageReader};
use imgopt_ocr_domain::{
    DEFAULT_DPI, OcrContentType, OcrDocument, OcrError, OcrLimits, OcrPage, OcrSource,
};
use tracing::debug;

use crate::ocr::OcrBackend;
use crate::pdf::PdfEngine;
use crate::types::{OcrResult, OcrStats, RenderedPage};

/// Orchestrates PDF routing, page rendering, and local OCR.
pub struct OcrPipeline<P, O> {
    pdf: P,
    /// One backend per page worker. `new` creates a single-worker pipeline.
    ocr: Vec<O>,
    limits: OcrLimits,
    dpi: u32,
    pages: Option<Vec<u32>>,
}

impl<P: PdfEngine, O: OcrBackend> OcrPipeline<P, O> {
    pub fn new(pdf: P, ocr: O, limits: OcrLimits) -> Self {
        Self {
            pdf,
            ocr: vec![ocr],
            limits,
            dpi: DEFAULT_DPI,
            pages: None,
        }
    }

    /// Build a pipeline with one backend per page worker.
    ///
    /// Each worker owns its engine; they run concurrently and share the page
    /// queue. The PDF renderer is serialized by the pipeline.
    pub fn from_workers(pdf: P, workers: Vec<O>, limits: OcrLimits) -> Result<Self, OcrError> {
        if workers.is_empty() {
            return Err(OcrError::Ocr {
                message: "OCR requires at least one worker".to_string(),
            });
        }
        Ok(Self {
            pdf,
            ocr: workers,
            limits,
            dpi: DEFAULT_DPI,
            pages: None,
        })
    }

    /// Number of recognizers configured for PDF page work.
    pub fn workers(&self) -> usize {
        self.ocr.len()
    }

    /// Restrict the run to the given 1-based pages. This is a benchmarking and
    /// preview hook: the output document only contains the selected pages,
    /// while `source.pages` still records the full PDF page count.
    pub fn with_pages(mut self, mut pages: Vec<u32>) -> Result<Self, OcrError> {
        if pages.is_empty() {
            return Err(OcrError::InvalidPdf {
                message: "page selection is empty".to_string(),
            });
        }
        if pages.contains(&0) {
            return Err(OcrError::InvalidPdf {
                message: "page 0 is not a valid 1-based page number".to_string(),
            });
        }
        pages.sort_unstable();
        pages.dedup();
        self.pages = Some(pages);
        Ok(self)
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
        self.process_with_progress(filename, bytes, &|_, _| {})
            .await
    }

    /// Process an in-memory upload and report how many OCR pages have finished.
    ///
    /// The callback runs on worker threads and may be called concurrently. It
    /// must not block: the Lambda adapter only pushes into an async channel.
    pub async fn process_with_progress(
        &self,
        filename: &str,
        bytes: &[u8],
        progress: &(dyn Fn(u32, u32) + Send + Sync),
    ) -> Result<OcrResult, OcrError> {
        let started = Instant::now();
        self.limits.validate_bytes(bytes.len())?;
        let content_type = OcrContentType::from_bytes(bytes).ok_or(OcrError::UnsupportedType)?;
        match content_type {
            OcrContentType::Pdf => self.process_pdf(filename, bytes, started, progress).await,
            OcrContentType::Png | OcrContentType::Jpeg => {
                self.process_image(filename, bytes, content_type, started, progress)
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
        progress: &(dyn Fn(u32, u32) + Send + Sync),
    ) -> Result<OcrResult, OcrError> {
        let temp = tempfile::Builder::new()
            .prefix("imgopt-ocr-")
            .suffix(".pdf")
            .tempfile()
            .map_err(OcrError::io)?;
        std::fs::write(temp.path(), bytes).map_err(OcrError::io)?;
        let path = temp.path();

        let inspect_started = Instant::now();
        let mut infos = self.pdf.inspect(path, self.limits.max_pages).await?;
        let inspect_ms = inspect_started.elapsed().as_millis() as u64;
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

        let selected = self.selected_pages(page_count)?;
        if selected.len() != page_count as usize {
            infos.retain(|page| selected.binary_search(&page.number).is_ok());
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
            selected_pages = selected.len(),
            text_pages = text_pages.len(),
            ocr_pages = ocr_pages.len(),
            "PDF routed"
        );

        let workers = self.ocr.len().min(ocr_pages.len()) as u32;
        let mut stats = OcrStats {
            inspect_ms,
            text_pages: text_pages.len() as u32,
            ocr_pages: ocr_pages.len() as u32,
            page_count: selected.len() as u32,
            workers,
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

        if !ocr_pages.is_empty() {
            let total = ocr_pages.len() as u32;
            let phase_started = Instant::now();
            // PDFium is not safe to drive concurrently, so a dedicated thread
            // renders one page at a time while the workers recognize previous
            // pages. The channel is the page queue, bounded to the worker count
            // so the renderer cannot outrun recognition and pile up bitmaps.
            let (render_tx, render_rx) = std::sync::mpsc::sync_channel::<
                Result<RenderedPage, OcrError>,
            >(self.ocr.len().max(1));
            let render_rx = Mutex::new(render_rx);
            let render_ms = AtomicU64::new(0);
            let failed = AtomicBool::new(false);
            let first_error: Mutex<Option<OcrError>> = Mutex::new(None);
            let produced: Mutex<Vec<(u32, OcrPage)>> = Mutex::new(Vec::new());
            let completed = AtomicUsize::new(0);
            let decode_ms = AtomicU64::new(0);
            let ocr_ms = AtomicU64::new(0);
            let render_ms_ref = &render_ms;
            let failed_ref = &failed;
            let first_error_ref = &first_error;
            let produced_ref = &produced;
            let completed_ref = &completed;
            let decode_ms_ref = &decode_ms;
            let ocr_ms_ref = &ocr_ms;

            std::thread::scope(|scope| {
                let pages = &ocr_pages;
                scope.spawn(move || {
                    let runtime = match tokio::runtime::Builder::new_current_thread()
                        .enable_all()
                        .build()
                    {
                        Ok(runtime) => runtime,
                        Err(error) => {
                            let _ = render_tx.send(Err(OcrError::io(error)));
                            return;
                        }
                    };
                    for &number in pages {
                        if failed_ref.load(Ordering::Relaxed) {
                            break;
                        }
                        let started = Instant::now();
                        let rendered = runtime.block_on(self.pdf.render(path, &[number], self.dpi));
                        render_ms_ref
                            .fetch_add(started.elapsed().as_millis() as u64, Ordering::Relaxed);
                        let page = rendered.and_then(|mut pages| {
                            if pages.len() != 1 {
                                return Err(OcrError::page(
                                    number,
                                    format!("renderer returned {} pages", pages.len()),
                                ));
                            }
                            let page = pages.pop().expect("length checked");
                            if page.number != number {
                                return Err(OcrError::page(
                                    number,
                                    format!("renderer returned page {}", page.number),
                                ));
                            }
                            // Reject oversized pages before decoding the PNG.
                            self.limits.validate_image_pixels(page.width, page.height)?;
                            Ok(page)
                        });
                        let is_error = page.is_err();
                        if render_tx.send(page).is_err() || is_error {
                            break;
                        }
                    }
                });

                for ocr in self.ocr.iter().take(total as usize) {
                    let rx = &render_rx;
                    scope.spawn(move || {
                        loop {
                            if failed_ref.load(Ordering::Relaxed) {
                                break;
                            }
                            let rendered = match rx.lock().expect("render queue").recv() {
                                Ok(Ok(page)) => page,
                                Ok(Err(error)) => {
                                    failed_ref.store(true, Ordering::Relaxed);
                                    let mut slot = first_error_ref.lock().expect("first error");
                                    if slot.is_none() {
                                        *slot = Some(error);
                                    }
                                    break;
                                }
                                Err(_) => break,
                            };
                            let number = rendered.number;
                            let page = (|| -> Result<OcrPage, OcrError> {
                                let decode_started = Instant::now();
                                let image = image::load_from_memory_with_format(
                                    &rendered.png,
                                    ImageFormat::Png,
                                )
                                .map_err(|error| OcrError::page(number, error))?;
                                let image = image.to_rgb8();
                                decode_ms_ref.fetch_add(
                                    decode_started.elapsed().as_millis() as u64,
                                    Ordering::Relaxed,
                                );
                                let width = image.width();
                                let height = image.height();
                                self.limits.validate_image_pixels(width, height)?;

                                let ocr_started = Instant::now();
                                let text = ocr.recognize(image).map_err(|error| match error {
                                    OcrError::Ocr { message } => OcrError::page(number, message),
                                    OcrError::Io { message } => OcrError::page(number, message),
                                    other => other,
                                })?;
                                ocr_ms_ref.fetch_add(
                                    ocr_started.elapsed().as_millis() as u64,
                                    Ordering::Relaxed,
                                );
                                Ok(OcrPage::ocr(
                                    number,
                                    text.text,
                                    text.confidence,
                                    width,
                                    height,
                                ))
                            })();
                            match page {
                                Ok(page) => {
                                    produced_ref
                                        .lock()
                                        .expect("page results")
                                        .push((number, page));
                                    let done = completed_ref.fetch_add(1, Ordering::Relaxed) + 1;
                                    progress(done as u32, total);
                                }
                                Err(error) => {
                                    failed_ref.store(true, Ordering::Relaxed);
                                    let mut slot = first_error_ref.lock().expect("first error");
                                    if slot.is_none() {
                                        *slot = Some(error);
                                    }
                                    break;
                                }
                            }
                        }
                    });
                }
            });

            stats.render_ms = render_ms.into_inner();
            stats.decode_ms = decode_ms.into_inner();
            stats.ocr_ms = ocr_ms.into_inner();
            stats.ocr_wall_ms = phase_started.elapsed().as_millis() as u64;
            let first_error = first_error
                .into_inner()
                .unwrap_or_else(std::sync::PoisonError::into_inner);
            if let Some(error) = first_error {
                return Err(error);
            }
            let mut produced = produced
                .into_inner()
                .unwrap_or_else(std::sync::PoisonError::into_inner);
            produced.sort_by_key(|(number, _)| *number);
            for (number, page) in produced {
                pages[(number - 1) as usize] = Some(page);
            }
        }

        let pages = complete_pages(pages, &selected)?;
        let source = OcrSource::new(
            filename,
            OcrContentType::Pdf,
            bytes.len() as u64,
            page_count,
            Some(self.dpi),
        );
        stats.total_ms = started.elapsed().as_millis() as u64;
        stats.peak_rss_kb = peak_rss_kb();
        Ok(OcrResult {
            document: OcrDocument::new(source, pages),
            stats,
        })
    }

    fn selected_pages(&self, page_count: u32) -> Result<Vec<u32>, OcrError> {
        let Some(pages) = &self.pages else {
            return Ok((1..=page_count).collect());
        };
        if let Some(invalid) = pages.iter().find(|page| **page > page_count) {
            return Err(OcrError::InvalidPdf {
                message: format!("selected page {invalid} is outside 1..={page_count}"),
            });
        }
        Ok(pages.clone())
    }

    fn process_image(
        &self,
        filename: &str,
        bytes: &[u8],
        content_type: OcrContentType,
        started: Instant,
        progress: &(dyn Fn(u32, u32) + Send + Sync),
    ) -> Result<OcrResult, OcrError> {
        if let Some(pages) = &self.pages
            && pages.as_slice() != [1]
        {
            return Err(OcrError::InvalidPdf {
                message: "image inputs only have page 1".to_string(),
            });
        }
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
        let text = self.ocr[0].recognize(image).map_err(|error| match error {
            OcrError::Ocr { message } => OcrError::page(1, message),
            OcrError::Io { message } => OcrError::page(1, message),
            other => other,
        })?;
        let ocr_ms = ocr_started.elapsed().as_millis() as u64;
        progress(1, 1);

        let source = OcrSource::new(filename, content_type, bytes.len() as u64, 1, None);
        let page = OcrPage::ocr(1, text.text, text.confidence, width, height);
        Ok(OcrResult {
            document: OcrDocument::new(source, vec![page]),
            stats: OcrStats {
                total_ms: started.elapsed().as_millis() as u64,
                text_layer_ms: 0,
                render_ms: 0,
                ocr_ms,
                ocr_wall_ms: ocr_ms,
                text_pages: 0,
                ocr_pages: 1,
                page_count: 1,
                workers: 1,
                peak_rss_kb: peak_rss_kb(),
                ..Default::default()
            },
        })
    }
}

#[cfg(target_os = "linux")]
fn peak_rss_kb() -> u64 {
    std::fs::read_to_string("/proc/self/status")
        .ok()
        .and_then(|status| {
            status
                .lines()
                .find(|line| line.starts_with("VmHWM:"))
                .and_then(|line| line.split_whitespace().nth(1))
                .and_then(|value| value.parse().ok())
        })
        .unwrap_or(0)
}

#[cfg(not(target_os = "linux"))]
fn peak_rss_kb() -> u64 {
    0
}

fn complete_pages(
    mut pages: Vec<Option<OcrPage>>,
    selected: &[u32],
) -> Result<Vec<OcrPage>, OcrError> {
    selected
        .iter()
        .map(|number| {
            pages
                .get_mut(*number as usize - 1)
                .and_then(Option::take)
                .ok_or_else(|| OcrError::page(*number, "pipeline did not produce this page"))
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
