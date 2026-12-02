//! Domain types for the imgopt OCR pipeline.
//!
//! This crate is deliberately free of I/O and model dependencies. It owns the
//! public result schema, the upload limits, input validation, and Markdown
//! rendering so the HTTP/Lambda layer can share one contract with the CLI.

use std::fmt;

use serde::{Deserialize, Serialize};
use thiserror::Error;

pub mod job;

/// Version of the OCR JSON schema. Bump it when a field changes meaning or a
/// field is removed; additive optional fields do not need a bump.
pub const SCHEMA_VERSION: &str = "1";

/// Maximum accepted upload size: 25 MiB.
pub const MAX_BYTES: u64 = 25 * 1024 * 1024;
/// Maximum pages in one PDF.
pub const MAX_PAGES: u32 = 20;
/// Maximum PDF render resolution.
pub const MAX_DPI: u32 = 300;
/// Default PDF render resolution.
pub const DEFAULT_DPI: u32 = 300;
/// Maximum decoded pixels for PNG/JPEG inputs. PDF pages are capped by the
/// renderer itself; this bound protects the image path from decompression
/// bombs before the OCR model sees a single pixel.
pub const MAX_IMAGE_PIXELS: u64 = 80_000_000;

/// Formats accepted by the OCR pipeline.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum OcrContentType {
    Pdf,
    Png,
    Jpeg,
}

impl OcrContentType {
    /// Detect the format from magic bytes. `None` means the upload is not one
    /// of the formats this pipeline accepts.
    pub fn from_bytes(bytes: &[u8]) -> Option<Self> {
        if bytes.len() >= 5
            && bytes[..1024.min(bytes.len())]
                .windows(5)
                .any(|w| w == b"%PDF-")
        {
            return Some(Self::Pdf);
        }
        if bytes.starts_with(&[0x89, b'P', b'N', b'G', 0x0d, 0x0a, 0x1a, 0x0a]) {
            return Some(Self::Png);
        }
        if bytes.starts_with(&[0xff, 0xd8, 0xff]) {
            return Some(Self::Jpeg);
        }
        None
    }

    /// Parse one of the MIME types accepted by this pipeline.
    pub fn from_mime(value: &str) -> Option<Self> {
        match value.trim().to_ascii_lowercase().as_str() {
            "application/pdf" => Some(Self::Pdf),
            "image/png" => Some(Self::Png),
            "image/jpeg" | "image/jpg" => Some(Self::Jpeg),
            _ => None,
        }
    }

    /// MIME type recorded in the result document.
    pub fn mime(self) -> &'static str {
        match self {
            Self::Pdf => "application/pdf",
            Self::Png => "image/png",
            Self::Jpeg => "image/jpeg",
        }
    }

    /// File extension used for temporary files.
    pub fn extension(self) -> &'static str {
        match self {
            Self::Pdf => "pdf",
            Self::Png => "png",
            Self::Jpeg => "jpg",
        }
    }
}

/// How one page was turned into text.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum PageRoute {
    /// Text extracted from the PDF text layer.
    TextLayer,
    /// Page rendered to an image and recognized by the local OCR model.
    Ocr,
}

impl PageRoute {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::TextLayer => "text_layer",
            Self::Ocr => "ocr",
        }
    }
}

impl fmt::Display for PageRoute {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        formatter.write_str(self.as_str())
    }
}

/// One page of the OCR result.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct OcrPage {
    /// 1-based page number in the source document.
    pub number: u32,
    pub route: PageRoute,
    /// Plain text in reading order.
    pub text: String,
    /// Markdown representation of this page.
    pub markdown: String,
    /// Mean recognition confidence in `[0, 1]` for OCR pages. `None` for text
    /// layer pages, where PDFium gives no comparable score.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub confidence: Option<f32>,
    /// Rendered width in pixels for OCR pages, source width for images.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub width: Option<u32>,
    /// Rendered height in pixels for OCR pages, source height for images.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub height: Option<u32>,
}

impl OcrPage {
    /// Build a page extracted from the PDF text layer.
    pub fn text_layer(number: u32, text: String, markdown: String) -> Self {
        Self {
            number,
            route: PageRoute::TextLayer,
            text,
            markdown,
            confidence: None,
            width: None,
            height: None,
        }
    }

    /// Build a page recognized from a rendered image.
    pub fn ocr(
        number: u32,
        text: String,
        confidence: Option<f32>,
        width: u32,
        height: u32,
    ) -> Self {
        let confidence = confidence
            .filter(|value| value.is_finite())
            .map(|value| value.clamp(0.0, 1.0));
        Self {
            number,
            route: PageRoute::Ocr,
            markdown: ocr_text_to_markdown(&text),
            text,
            confidence,
            width: Some(width),
            height: Some(height),
        }
    }
}

/// Source metadata recorded next to the extracted pages.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct OcrSource {
    /// Original upload name, when the caller knows it.
    pub filename: String,
    /// MIME type of the uploaded bytes.
    pub content_type: String,
    /// Upload size in bytes.
    pub bytes: u64,
    /// Page count (always 1 for PNG/JPEG).
    pub pages: u32,
    /// PDF render resolution. `None` for image inputs.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub dpi: Option<u32>,
}

impl OcrSource {
    pub fn new(
        filename: impl Into<String>,
        content_type: OcrContentType,
        bytes: u64,
        pages: u32,
        dpi: Option<u32>,
    ) -> Self {
        Self {
            filename: filename.into(),
            content_type: content_type.mime().to_string(),
            bytes,
            pages,
            dpi,
        }
    }
}

/// Product JSON document returned by the OCR pipeline.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct OcrDocument {
    pub schema_version: String,
    pub source: OcrSource,
    pub pages: Vec<OcrPage>,
    /// Whole-document Markdown assembled from the pages.
    pub markdown: String,
}

impl OcrDocument {
    /// Build a document and derive its whole-document Markdown.
    pub fn new(source: OcrSource, pages: Vec<OcrPage>) -> Self {
        let markdown = render_markdown(&pages);
        Self {
            schema_version: SCHEMA_VERSION.to_string(),
            source,
            pages,
            markdown,
        }
    }
}

/// Upload and render limits enforced before expensive work starts.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct OcrLimits {
    pub max_bytes: u64,
    pub max_pages: u32,
    pub max_dpi: u32,
    pub max_image_pixels: u64,
}

impl Default for OcrLimits {
    fn default() -> Self {
        Self {
            max_bytes: MAX_BYTES,
            max_pages: MAX_PAGES,
            max_dpi: MAX_DPI,
            max_image_pixels: MAX_IMAGE_PIXELS,
        }
    }
}

impl OcrLimits {
    pub fn validate_bytes(&self, bytes: usize) -> Result<(), OcrError> {
        if bytes == 0 {
            return Err(OcrError::EmptyInput);
        }
        if bytes as u64 > self.max_bytes {
            return Err(OcrError::TooLarge {
                bytes: bytes as u64,
                max: self.max_bytes,
            });
        }
        Ok(())
    }

    pub fn validate_pages(&self, pages: u32) -> Result<(), OcrError> {
        if pages == 0 {
            return Err(OcrError::InvalidPdf {
                message: "document has no pages".to_string(),
            });
        }
        if pages > self.max_pages {
            return Err(OcrError::TooManyPages {
                pages,
                max: self.max_pages,
            });
        }
        Ok(())
    }

    pub fn validate_dpi(&self, dpi: u32) -> Result<(), OcrError> {
        if dpi == 0 || dpi > self.max_dpi {
            return Err(OcrError::DpiOutOfRange {
                dpi,
                max: self.max_dpi,
            });
        }
        Ok(())
    }

    pub fn validate_image_pixels(&self, width: u32, height: u32) -> Result<(), OcrError> {
        let pixels = u64::from(width) * u64::from(height);
        if pixels == 0 || pixels > self.max_image_pixels {
            return Err(OcrError::ImageTooLarge {
                width,
                height,
                max_pixels: self.max_image_pixels,
            });
        }
        Ok(())
    }
}

/// Errors exposed by validation, PDF routing, and OCR.
#[derive(Debug, Error)]
pub enum OcrError {
    #[error("input is empty")]
    EmptyInput,
    #[error("input is {bytes} bytes, limit is {max} bytes")]
    TooLarge { bytes: u64, max: u64 },
    #[error("unsupported content type; expected PDF, PNG or JPEG")]
    UnsupportedType,
    #[error("document has at least {pages} pages, limit is {max}")]
    TooManyPages { pages: u32, max: u32 },
    #[error("dpi {dpi} is out of range; expected 1..={max}")]
    DpiOutOfRange { dpi: u32, max: u32 },
    #[error("image is {width}x{height}, limit is {max_pixels} pixels")]
    ImageTooLarge {
        width: u32,
        height: u32,
        max_pixels: u64,
    },
    #[error("invalid PDF: {message}")]
    InvalidPdf { message: String },
    #[error("invalid image: {message}")]
    InvalidImage { message: String },
    #[error("page {page}: {message}")]
    Page { page: u32, message: String },
    #[error("OCR failed: {message}")]
    Ocr { message: String },
    #[error("I/O error: {message}")]
    Io { message: String },
}

impl OcrError {
    /// Stable machine-readable code for the future HTTP layer.
    pub fn code(&self) -> &'static str {
        match self {
            Self::EmptyInput => "empty_input",
            Self::TooLarge { .. } => "too_large",
            Self::UnsupportedType => "unsupported_type",
            Self::TooManyPages { .. } => "too_many_pages",
            Self::DpiOutOfRange { .. } => "dpi_out_of_range",
            Self::ImageTooLarge { .. } => "image_too_large",
            Self::InvalidPdf { .. } => "invalid_pdf",
            Self::InvalidImage { .. } => "invalid_image",
            Self::Page { .. } => "page_error",
            Self::Ocr { .. } => "ocr_error",
            Self::Io { .. } => "io_error",
        }
    }

    /// Whether retrying the same input could succeed. Validation and malformed
    /// PDFs are permanent; backend and I/O failures may be transient.
    pub fn is_permanent(&self) -> bool {
        matches!(
            self,
            Self::EmptyInput
                | Self::TooLarge { .. }
                | Self::UnsupportedType
                | Self::TooManyPages { .. }
                | Self::DpiOutOfRange { .. }
                | Self::ImageTooLarge { .. }
                | Self::InvalidPdf { .. }
                | Self::InvalidImage { .. }
        )
    }

    pub fn io(error: impl fmt::Display) -> Self {
        Self::Io {
            message: error.to_string(),
        }
    }

    pub fn pdf(error: impl fmt::Display) -> Self {
        Self::InvalidPdf {
            message: error.to_string(),
        }
    }

    pub fn image(error: impl fmt::Display) -> Self {
        Self::InvalidImage {
            message: error.to_string(),
        }
    }

    pub fn ocr(error: impl fmt::Display) -> Self {
        Self::Ocr {
            message: error.to_string(),
        }
    }

    pub fn page(page: u32, error: impl fmt::Display) -> Self {
        Self::Page {
            page,
            message: error.to_string(),
        }
    }
}

/// Render the whole-document Markdown. A single page is returned as-is;
/// multi-page documents get one `## Page N` heading per page, including blank
/// pages, so the output preserves the source pagination.
pub fn render_markdown(pages: &[OcrPage]) -> String {
    let multi_page = pages.len() > 1;
    let mut output = String::new();
    for page in pages {
        let body = page.markdown.trim();
        if multi_page {
            if !output.is_empty() {
                output.push_str("\n\n");
            }
            output.push_str("## Page ");
            output.push_str(&page.number.to_string());
            output.push('\n');
            if !body.is_empty() {
                output.push('\n');
                output.push_str(body);
                output.push('\n');
            }
        } else if !body.is_empty() {
            output.push_str(body);
            output.push('\n');
        }
    }
    if !output.is_empty() && !output.ends_with('\n') {
        output.push('\n');
    }
    output
}

/// Convert recognized lines to Markdown paragraphs. OCR regions are lines, not
/// paragraphs, so joining them with a blank line keeps the visual line
/// structure instead of silently collapsing it. A later reading-order pass can
/// replace this with true paragraph reconstruction.
pub fn ocr_text_to_markdown(text: &str) -> String {
    text.lines()
        .map(str::trim)
        .filter(|line| !line.is_empty())
        .collect::<Vec<_>>()
        .join("\n\n")
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn detects_supported_magic_bytes() {
        assert_eq!(
            OcrContentType::from_bytes(b"%PDF-1.7\n"),
            Some(OcrContentType::Pdf)
        );
        assert_eq!(
            OcrContentType::from_bytes(b"junk\n%PDF-1.7\n"),
            Some(OcrContentType::Pdf)
        );
        assert_eq!(
            OcrContentType::from_bytes(&[0x89, b'P', b'N', b'G', 0x0d, 0x0a, 0x1a, 0x0a]),
            Some(OcrContentType::Png)
        );
        assert_eq!(
            OcrContentType::from_bytes(&[0xff, 0xd8, 0xff, 0xe0]),
            Some(OcrContentType::Jpeg)
        );
        assert_eq!(OcrContentType::from_bytes(b"GIF89a"), None);
        assert_eq!(OcrContentType::from_bytes(b""), None);
    }

    #[test]
    fn rejects_empty_and_oversized_inputs() {
        let limits = OcrLimits::default();
        assert!(matches!(
            limits.validate_bytes(0),
            Err(OcrError::EmptyInput)
        ));
        assert!(limits.validate_bytes(25 * 1024 * 1024).is_ok());
        assert!(matches!(
            limits.validate_bytes(25 * 1024 * 1024 + 1),
            Err(OcrError::TooLarge { .. })
        ));
        assert_eq!(OcrError::TooLarge { bytes: 1, max: 2 }.code(), "too_large");
    }

    #[test]
    fn rejects_page_and_dpi_limits() {
        let limits = OcrLimits::default();
        assert!(limits.validate_pages(20).is_ok());
        assert!(matches!(
            limits.validate_pages(21),
            Err(OcrError::TooManyPages { pages: 21, max: 20 })
        ));
        assert!(matches!(
            limits.validate_pages(0),
            Err(OcrError::InvalidPdf { .. })
        ));
        assert!(limits.validate_dpi(300).is_ok());
        assert!(matches!(
            limits.validate_dpi(301),
            Err(OcrError::DpiOutOfRange { .. })
        ));
        assert!(matches!(
            limits.validate_dpi(0),
            Err(OcrError::DpiOutOfRange { .. })
        ));
        assert!(limits.validate_image_pixels(5756, 8347).is_ok());
        assert!(matches!(
            limits.validate_image_pixels(20_000, 20_000),
            Err(OcrError::ImageTooLarge { .. })
        ));
    }

    #[test]
    fn renders_single_page_without_heading() {
        let page = OcrPage::ocr(1, "Línea uno\nLínea dos".into(), Some(0.9), 100, 200);
        let document = OcrDocument::new(
            OcrSource::new("scan.png", OcrContentType::Png, 10, 1, None),
            vec![page],
        );
        assert_eq!(document.markdown, "Línea uno\n\nLínea dos\n");
    }

    #[test]
    fn renders_multi_page_with_numbered_headings_and_blank_pages() {
        let pages = vec![
            OcrPage::text_layer(1, "uno".into(), "uno".into()),
            OcrPage::text_layer(2, String::new(), String::new()),
            OcrPage::ocr(3, "tres".into(), Some(0.8), 10, 10),
        ];
        let markdown = render_markdown(&pages);
        assert!(markdown.contains("## Page 1\n\nuno"));
        assert!(markdown.contains("## Page 2\n"));
        assert!(markdown.contains("## Page 3\n\ntres"));
    }

    #[test]
    fn json_contract_has_stable_top_level_fields() {
        let document = OcrDocument::new(
            OcrSource::new("doc.pdf", OcrContentType::Pdf, 123, 1, Some(DEFAULT_DPI)),
            vec![OcrPage::text_layer(1, "hola".into(), "hola".into())],
        );
        let value = serde_json::to_value(&document).expect("serialize");
        let object = value.as_object().expect("object");
        assert_eq!(object["schema_version"], SCHEMA_VERSION);
        assert_eq!(object["source"]["content_type"], "application/pdf");
        assert_eq!(object["source"]["dpi"], 300);
        assert_eq!(object["pages"][0]["route"], "text_layer");
        assert_eq!(object["pages"][0]["number"], 1);
        assert_eq!(object["pages"][0]["text"], "hola");
        assert_eq!(object["markdown"], "hola\n");
    }

    #[test]
    fn non_finite_confidence_is_dropped() {
        let page = OcrPage::ocr(1, "x".into(), Some(f32::NAN), 1, 1);
        assert_eq!(page.confidence, None);
        let page = OcrPage::ocr(1, "x".into(), Some(2.0), 1, 1);
        assert_eq!(page.confidence, Some(1.0));
    }

    #[test]
    fn ocr_markdown_drops_empty_lines_and_keeps_breaks() {
        assert_eq!(ocr_text_to_markdown("  uno  \n\n dos \n"), "uno\n\ndos");
        assert_eq!(ocr_text_to_markdown(""), "");
    }
}
