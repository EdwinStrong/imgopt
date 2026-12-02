//! Local OCR core for imgopt.
//!
//! The pipeline routes each PDF page through the text layer or through
//! PP-OCRv6, renders scanned pages with PDFium at a bounded DPI, and returns
//! the product JSON/Markdown document. No network provider is involved.

mod ocr;
mod pdf;
mod pipeline;
mod types;

pub use ocr::{ModelPaths, OarOcr, OcrBackend, OcrModelSize, OcrRuntimeConfig};
pub use pdf::{LiteparsePdf, PdfEngine};
pub use pipeline::OcrPipeline;
pub use types::{
    OcrRegion, OcrResult, OcrStats, OcrText, PdfPageInfo, RenderedPage, TextLayerPage,
};
