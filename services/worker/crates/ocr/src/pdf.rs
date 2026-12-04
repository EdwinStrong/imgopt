//! PDF routing, text-layer extraction, and page rendering.
//!
//! The production adapter is [`LiteparsePdf`]. The [`PdfEngine`] port keeps the
//! pipeline testable without PDFium and without the OCR models.

use std::collections::HashMap;
use std::path::Path;

use async_trait::async_trait;
use imgopt_ocr_domain::{MAX_PAGES, OcrError};
use liteparse::config::{ImageMode, LiteParseConfig};
use liteparse::types::PdfInput;
use liteparse::{LiteParse, OutputFormat};

use crate::types::{PdfPageInfo, RenderedPage, TextLayerPage};

/// PDF operations the OCR pipeline needs. Implementations are synchronous
/// internally (PDFium is process-global and serialized) but exposed as async
/// because `liteparse` is async.
#[async_trait]
pub trait PdfEngine: Send + Sync {
    /// Inspect at most `max_pages + 1` pages and decide which need OCR.
    async fn inspect(&self, path: &Path, max_pages: u32) -> Result<Vec<PdfPageInfo>, OcrError>;

    /// Extract the text layer and Markdown for the requested pages.
    async fn extract_text(
        &self,
        path: &Path,
        pages: &[u32],
    ) -> Result<Vec<TextLayerPage>, OcrError>;

    /// Render the requested pages to PNG at `dpi`.
    async fn render(
        &self,
        path: &Path,
        pages: &[u32],
        dpi: u32,
    ) -> Result<Vec<RenderedPage>, OcrError>;
}

/// `liteparse` + PDFium adapter.
#[derive(Debug, Clone, Copy, Default)]
pub struct LiteparsePdf;

impl LiteparsePdf {
    pub fn new() -> Self {
        Self
    }
}

fn path_string(path: &Path) -> String {
    path.to_string_lossy().into_owned()
}

fn base_config() -> LiteParseConfig {
    LiteParseConfig {
        ocr_enabled: false,
        quiet: true,
        continue_on_page_error: false,
        // We do not extract raster images, so emitting placeholders would
        // leave broken `![](img_p1_1.png)` links in the product Markdown.
        image_mode: ImageMode::Off,
        ..Default::default()
    }
}

#[async_trait]
impl PdfEngine for LiteparsePdf {
    async fn inspect(&self, path: &Path, max_pages: u32) -> Result<Vec<PdfPageInfo>, OcrError> {
        let config = LiteParseConfig {
            // Ask for one extra page so the pipeline can distinguish "exactly
            // the limit" from "over the limit" without scanning a 191-page PDF.
            max_pages: (max_pages as usize).saturating_add(1),
            ..base_config()
        };
        let parser = LiteParse::new(config);
        let stats = parser
            .is_complex(PdfInput::Path(path_string(path)))
            .await
            .map_err(OcrError::pdf)?;
        if stats.is_empty() {
            return Err(OcrError::InvalidPdf {
                message: "PDF has no readable pages".to_string(),
            });
        }
        Ok(stats
            .into_iter()
            .map(|page| PdfPageInfo {
                number: page.page_number as u32,
                needs_ocr: page.needs_ocr,
                text_length: page.text_length,
                reasons: page
                    .reasons
                    .iter()
                    .map(|reason| reason.as_str().to_string())
                    .collect(),
            })
            .collect())
    }

    async fn extract_text(
        &self,
        path: &Path,
        pages: &[u32],
    ) -> Result<Vec<TextLayerPage>, OcrError> {
        if pages.is_empty() {
            return Ok(Vec::new());
        }
        let target_pages = pages
            .iter()
            .map(u32::to_string)
            .collect::<Vec<_>>()
            .join(",");
        let config = LiteParseConfig {
            max_pages: MAX_PAGES as usize,
            target_pages: Some(target_pages),
            output_format: OutputFormat::Markdown,
            ..base_config()
        };
        let parser = LiteParse::new(config);
        let result = parser
            .parse_input(PdfInput::Path(path_string(path)))
            .await
            .map_err(OcrError::pdf)?;

        let mut by_number: HashMap<u32, TextLayerPage> = result
            .pages
            .into_iter()
            .map(|page| {
                let markdown = if page.markdown.trim().is_empty() {
                    page.text.clone()
                } else {
                    page.markdown
                };
                (
                    page.page_number as u32,
                    TextLayerPage {
                        number: page.page_number as u32,
                        text: page.text,
                        markdown,
                    },
                )
            })
            .collect();

        let mut extracted = Vec::with_capacity(pages.len());
        for number in pages {
            let page = by_number
                .remove(number)
                .ok_or_else(|| OcrError::page(*number, "text layer extraction returned no page"))?;
            extracted.push(page);
        }
        extracted.sort_by_key(|page| page.number);
        Ok(extracted)
    }

    async fn render(
        &self,
        path: &Path,
        pages: &[u32],
        dpi: u32,
    ) -> Result<Vec<RenderedPage>, OcrError> {
        if pages.is_empty() {
            return Ok(Vec::new());
        }
        let config = LiteParseConfig {
            dpi: Some(dpi as f32),
            ..base_config()
        };
        let parser = LiteParse::new(config);
        let page_error = pages.first().copied().unwrap_or(0);
        let screenshots = parser
            .screenshot_input(PdfInput::Path(path_string(path)), Some(pages.to_vec()))
            .await
            .map_err(|error| OcrError::page(page_error, error))?;

        let mut by_number: HashMap<u32, RenderedPage> = screenshots
            .into_iter()
            .map(|shot| {
                (
                    shot.page_num,
                    RenderedPage {
                        number: shot.page_num,
                        width: shot.width,
                        height: shot.height,
                        png: shot.image_bytes,
                    },
                )
            })
            .collect();

        let mut rendered = Vec::with_capacity(pages.len());
        for number in pages {
            let page = by_number
                .remove(number)
                .ok_or_else(|| OcrError::page(*number, "renderer returned no page"))?;
            rendered.push(page);
        }
        rendered.sort_by_key(|page| page.number);
        Ok(rendered)
    }
}
