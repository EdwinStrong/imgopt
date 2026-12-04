//! Shared types for the PDF and OCR ports.

use imgopt_ocr_domain::OcrDocument;
use serde::Serialize;

/// Cheap per-page routing verdict from the PDF text layer.
#[derive(Debug, Clone, PartialEq)]
pub struct PdfPageInfo {
    /// 1-based page number.
    pub number: u32,
    /// True when the text layer is missing, sparse, garbled, or not
    /// representative of the rendered page.
    pub needs_ocr: bool,
    /// Number of characters the text layer exposes.
    pub text_length: usize,
    /// Human-readable reason codes from the PDF router.
    pub reasons: Vec<String>,
}

/// A page extracted from the PDF text layer.
#[derive(Debug, Clone, PartialEq)]
pub struct TextLayerPage {
    pub number: u32,
    pub text: String,
    pub markdown: String,
}

/// A page rendered to PNG for OCR.
#[derive(Debug, Clone, PartialEq)]
pub struct RenderedPage {
    pub number: u32,
    pub width: u32,
    pub height: u32,
    pub png: Vec<u8>,
}

/// One recognized text region, kept for diagnostics and future layout work.
#[derive(Debug, Clone, PartialEq)]
pub struct OcrRegion {
    pub text: String,
    pub confidence: f32,
    /// `[x_min, y_min, x_max, y_max]` in image pixels.
    pub bbox: [f32; 4],
}

/// Recognition output for one page.
#[derive(Debug, Clone, PartialEq)]
pub struct OcrText {
    pub text: String,
    /// Text-length-weighted mean confidence in `[0, 1]`.
    pub confidence: Option<f32>,
    pub regions: Vec<OcrRegion>,
}

/// Stage timings for one pipeline run.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq, Serialize)]
pub struct OcrStats {
    pub total_ms: u64,
    pub inspect_ms: u64,
    pub text_layer_ms: u64,
    pub render_ms: u64,
    pub decode_ms: u64,
    /// Sum of recognition time across workers. With more than one worker this
    /// can exceed wall time.
    pub ocr_ms: u64,
    /// Wall time of the pipelined render + recognition phase.
    pub ocr_wall_ms: u64,
    pub text_pages: u32,
    pub ocr_pages: u32,
    /// Pages included in the output document.
    pub page_count: u32,
    /// OCR workers used by this run.
    pub workers: u32,
    /// Process peak resident memory, when the platform exposes it (Linux).
    pub peak_rss_kb: u64,
}

/// Result of one pipeline run: the product document plus local measurements.
#[derive(Debug, Clone)]
pub struct OcrResult {
    pub document: OcrDocument,
    pub stats: OcrStats,
}
