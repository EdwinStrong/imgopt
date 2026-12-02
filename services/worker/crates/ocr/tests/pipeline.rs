use std::collections::HashMap;
use std::io::Cursor;
use std::path::Path;
use std::sync::{Arc, Mutex};

use async_trait::async_trait;
use image::{DynamicImage, ImageFormat, Rgb, RgbImage};
use imgopt_ocr::{
    OcrBackend, OcrPipeline, OcrText, PdfEngine, PdfPageInfo, RenderedPage, TextLayerPage,
};
use imgopt_ocr_domain::{OcrError, OcrLimits, PageRoute};

struct FakePdf {
    pages: Vec<PdfPageInfo>,
    text: HashMap<u32, (String, String)>,
    renders: Arc<Mutex<Vec<u32>>>,
}

impl FakePdf {
    fn new(pages: Vec<PdfPageInfo>, text: &[(u32, &str, &str)]) -> Self {
        Self {
            pages,
            text: text
                .iter()
                .map(|(number, plain, markdown)| {
                    (*number, ((*plain).to_string(), (*markdown).to_string()))
                })
                .collect(),
            renders: Arc::new(Mutex::new(Vec::new())),
        }
    }
}

#[async_trait]
impl PdfEngine for FakePdf {
    async fn inspect(&self, _path: &Path, _max_pages: u32) -> Result<Vec<PdfPageInfo>, OcrError> {
        Ok(self.pages.clone())
    }

    async fn extract_text(
        &self,
        _path: &Path,
        pages: &[u32],
    ) -> Result<Vec<TextLayerPage>, OcrError> {
        Ok(pages
            .iter()
            .map(|number| {
                let (text, markdown) = self
                    .text
                    .get(number)
                    .cloned()
                    .unwrap_or_else(|| (String::new(), String::new()));
                TextLayerPage {
                    number: *number,
                    text,
                    markdown,
                }
            })
            .collect())
    }

    async fn render(
        &self,
        _path: &Path,
        pages: &[u32],
        _dpi: u32,
    ) -> Result<Vec<RenderedPage>, OcrError> {
        self.renders
            .lock()
            .expect("render log")
            .extend_from_slice(pages);
        Ok(pages
            .iter()
            .map(|number| RenderedPage {
                number: *number,
                width: 2,
                height: 2,
                png: tiny_png(),
            })
            .collect())
    }
}

#[derive(Default)]
struct FakeOcr {
    calls: Arc<Mutex<Vec<(u32, u32)>>>,
    fail: bool,
}

impl FakeOcr {
    fn failing() -> Self {
        Self {
            calls: Arc::new(Mutex::new(Vec::new())),
            fail: true,
        }
    }
}

impl OcrBackend for FakeOcr {
    fn recognize(&self, image: RgbImage) -> Result<OcrText, OcrError> {
        if self.fail {
            return Err(OcrError::Ocr {
                message: "boom".to_string(),
            });
        }
        let mut calls = self.calls.lock().expect("OCR calls");
        calls.push((image.width(), image.height()));
        let page = calls.len();
        Ok(OcrText {
            text: format!("ocr page {page}"),
            confidence: Some(0.9),
            regions: Vec::new(),
        })
    }
}

struct PanicOcr;

impl OcrBackend for PanicOcr {
    fn recognize(&self, _image: RgbImage) -> Result<OcrText, OcrError> {
        panic!("OCR must not run for a text-layer-only document");
    }
}

fn info(number: u32, needs_ocr: bool) -> PdfPageInfo {
    PdfPageInfo {
        number,
        needs_ocr,
        text_length: if needs_ocr { 0 } else { 100 },
        reasons: Vec::new(),
    }
}

fn tiny_png() -> Vec<u8> {
    let image = DynamicImage::ImageRgb8(RgbImage::from_pixel(2, 2, Rgb([10, 20, 30])));
    let mut bytes = Cursor::new(Vec::new());
    image
        .write_to(&mut bytes, ImageFormat::Png)
        .expect("encode PNG");
    bytes.into_inner()
}

fn png(width: u32, height: u32) -> Vec<u8> {
    let image = DynamicImage::ImageRgb8(RgbImage::from_pixel(width, height, Rgb([1, 2, 3])));
    let mut bytes = Cursor::new(Vec::new());
    image
        .write_to(&mut bytes, ImageFormat::Png)
        .expect("encode PNG");
    bytes.into_inner()
}

#[tokio::test]
async fn text_only_pdf_skips_ocr() {
    let pdf = FakePdf::new(
        vec![info(1, false), info(2, false)],
        &[(1, "uno", "# uno"), (2, "dos", "dos")],
    );
    let pipeline = OcrPipeline::new(pdf, PanicOcr, OcrLimits::default());
    let result = pipeline
        .process("doc.pdf", b"%PDF-1.7\n")
        .await
        .expect("process");

    assert_eq!(result.document.pages.len(), 2);
    assert!(
        result
            .document
            .pages
            .iter()
            .all(|page| page.route == PageRoute::TextLayer)
    );
    assert_eq!(result.stats.text_pages, 2);
    assert_eq!(result.stats.ocr_pages, 0);
    assert!(result.document.markdown.contains("## Page 1"));
    assert!(result.document.markdown.contains("# uno"));
}

#[tokio::test]
async fn scanned_pdf_uses_ocr_in_page_order() {
    let pdf = FakePdf::new(vec![info(1, true), info(2, true), info(3, true)], &[]);
    let renders = pdf.renders.clone();
    let ocr = FakeOcr::default();
    let calls = ocr.calls.clone();
    let pipeline = OcrPipeline::new(pdf, ocr, OcrLimits::default());
    let result = pipeline
        .process("scan.pdf", b"%PDF-1.7\n")
        .await
        .expect("process");

    assert_eq!(*renders.lock().unwrap(), vec![1, 2, 3]);
    assert_eq!(calls.lock().unwrap().len(), 3);
    assert!(
        result
            .document
            .pages
            .iter()
            .all(|page| page.route == PageRoute::Ocr)
    );
    assert_eq!(result.document.pages[0].text, "ocr page 1");
    assert_eq!(result.document.pages[1].text, "ocr page 2");
    assert_eq!(result.document.pages[2].text, "ocr page 3");
    assert_eq!(result.stats.ocr_pages, 3);
}

#[tokio::test]
async fn mixed_pdf_preserves_page_order() {
    let pdf = FakePdf::new(
        vec![info(1, false), info(2, true), info(3, false)],
        &[(1, "uno", "uno"), (3, "tres", "tres")],
    );
    let ocr = FakeOcr::default();
    let pipeline = OcrPipeline::new(pdf, ocr, OcrLimits::default());
    let result = pipeline
        .process("mixed.pdf", b"%PDF-1.7\n")
        .await
        .expect("process");

    let pages = &result.document.pages;
    assert_eq!(pages[0].text, "uno");
    assert_eq!(pages[0].route, PageRoute::TextLayer);
    assert_eq!(pages[1].text, "ocr page 1");
    assert_eq!(pages[1].route, PageRoute::Ocr);
    assert_eq!(pages[2].text, "tres");
    assert_eq!(pages[2].route, PageRoute::TextLayer);
    assert_eq!(result.stats.text_pages, 2);
    assert_eq!(result.stats.ocr_pages, 1);
}

#[tokio::test]
async fn too_many_pages_are_rejected_before_rendering() {
    let pdf = FakePdf::new((1..=21).map(|number| info(number, true)).collect(), &[]);
    let renders = pdf.renders.clone();
    let pipeline = OcrPipeline::new(pdf, PanicOcr, OcrLimits::default());
    let error = pipeline
        .process("big.pdf", b"%PDF-1.7\n")
        .await
        .expect_err("must reject");

    assert!(matches!(
        error,
        OcrError::TooManyPages { pages: 21, max: 20 }
    ));
    assert!(renders.lock().unwrap().is_empty());
}

#[tokio::test]
async fn oversized_upload_is_rejected_before_pdf_work() {
    let pdf = FakePdf::new(vec![info(1, true)], &[]);
    let renders = pdf.renders.clone();
    let pipeline = OcrPipeline::new(pdf, PanicOcr, OcrLimits::default());
    let bytes = vec![0_u8; 25 * 1024 * 1024 + 1];
    let error = pipeline
        .process("big.pdf", &bytes)
        .await
        .expect_err("must reject");

    assert!(matches!(error, OcrError::TooLarge { .. }));
    assert!(renders.lock().unwrap().is_empty());
}

#[tokio::test]
async fn unsupported_input_is_rejected() {
    let pipeline = OcrPipeline::new(FakePdf::new(vec![], &[]), PanicOcr, OcrLimits::default());
    let error = pipeline
        .process("image.gif", b"GIF89a")
        .await
        .expect_err("must reject");
    assert!(matches!(error, OcrError::UnsupportedType));
}

#[tokio::test]
async fn png_input_uses_ocr_and_records_dimensions() {
    let pipeline = OcrPipeline::new(
        FakePdf::new(vec![], &[]),
        FakeOcr::default(),
        OcrLimits::default(),
    );
    let result = pipeline
        .process("photo.png", &png(6, 4))
        .await
        .expect("process");

    let page = &result.document.pages[0];
    assert_eq!(page.route, PageRoute::Ocr);
    assert_eq!(page.width, Some(6));
    assert_eq!(page.height, Some(4));
    assert_eq!(result.document.source.pages, 1);
    assert_eq!(result.document.source.dpi, None);
    assert_eq!(result.stats.ocr_pages, 1);
}

#[tokio::test]
async fn ocr_failure_names_the_page() {
    let pipeline = OcrPipeline::new(
        FakePdf::new(vec![info(1, true)], &[]),
        FakeOcr::failing(),
        OcrLimits::default(),
    );
    let error = pipeline
        .process("scan.pdf", b"%PDF-1.7\n")
        .await
        .expect_err("must fail");
    assert!(matches!(
        error,
        OcrError::Page { page: 1, ref message } if message.contains("boom")
    ));
}

#[tokio::test]
async fn dpi_above_limit_is_rejected() {
    let invalid = OcrPipeline::new(
        FakePdf::new(vec![], &[]),
        FakeOcr::default(),
        OcrLimits::default(),
    );
    assert!(invalid.with_dpi(301).is_err());

    let valid = OcrPipeline::new(
        FakePdf::new(vec![], &[]),
        FakeOcr::default(),
        OcrLimits::default(),
    );
    assert!(valid.with_dpi(300).is_ok());
}
