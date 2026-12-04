use std::collections::HashMap;
use std::io::Cursor;
use std::path::Path;
use std::sync::atomic::{AtomicBool, AtomicUsize, Ordering};
use std::sync::{Arc, Mutex};
use std::time::Duration;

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
                width: *number,
                height: *number,
                png: png(*number, *number),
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

/// Echoes the rendered page number encoded in the image width and records how
/// many workers overlap. The sleep yields the CPU so the overlap is visible
/// even on a single-core host.
struct PageEchoOcr {
    active: Arc<AtomicUsize>,
    max_active: Arc<AtomicUsize>,
}

impl PageEchoOcr {
    fn new(active: Arc<AtomicUsize>, max_active: Arc<AtomicUsize>) -> Self {
        Self { active, max_active }
    }
}

impl OcrBackend for PageEchoOcr {
    fn recognize(&self, image: RgbImage) -> Result<OcrText, OcrError> {
        let active = self.active.fetch_add(1, Ordering::SeqCst) + 1;
        self.max_active.fetch_max(active, Ordering::SeqCst);
        std::thread::sleep(Duration::from_millis(20));
        self.active.fetch_sub(1, Ordering::SeqCst);
        Ok(OcrText {
            text: format!("rendered page {}", image.width()),
            confidence: Some(0.9),
            regions: Vec::new(),
        })
    }
}

struct SlowPdf {
    pages: Vec<PdfPageInfo>,
    render_active: Arc<AtomicUsize>,
    ocr_active: Arc<AtomicUsize>,
    overlap: Arc<AtomicBool>,
}

impl SlowPdf {
    fn new(
        count: u32,
        render_active: Arc<AtomicUsize>,
        ocr_active: Arc<AtomicUsize>,
        overlap: Arc<AtomicBool>,
    ) -> Self {
        Self {
            pages: (1..=count).map(|number| info(number, true)).collect(),
            render_active,
            ocr_active,
            overlap,
        }
    }
}

#[async_trait]
impl PdfEngine for SlowPdf {
    async fn inspect(&self, _path: &Path, _max_pages: u32) -> Result<Vec<PdfPageInfo>, OcrError> {
        Ok(self.pages.clone())
    }

    async fn extract_text(
        &self,
        _path: &Path,
        _pages: &[u32],
    ) -> Result<Vec<TextLayerPage>, OcrError> {
        Ok(Vec::new())
    }

    async fn render(
        &self,
        _path: &Path,
        pages: &[u32],
        _dpi: u32,
    ) -> Result<Vec<RenderedPage>, OcrError> {
        self.render_active.fetch_add(1, Ordering::SeqCst);
        if self.ocr_active.load(Ordering::SeqCst) > 0 {
            self.overlap.store(true, Ordering::SeqCst);
        }
        std::thread::sleep(Duration::from_millis(30));
        self.render_active.fetch_sub(1, Ordering::SeqCst);
        Ok(pages
            .iter()
            .map(|number| RenderedPage {
                number: *number,
                width: *number,
                height: *number,
                png: png(*number, *number),
            })
            .collect())
    }
}

struct OverlapOcr {
    render_active: Arc<AtomicUsize>,
    ocr_active: Arc<AtomicUsize>,
    overlap: Arc<AtomicBool>,
}

impl OcrBackend for OverlapOcr {
    fn recognize(&self, image: RgbImage) -> Result<OcrText, OcrError> {
        self.ocr_active.fetch_add(1, Ordering::SeqCst);
        if self.render_active.load(Ordering::SeqCst) > 0 {
            self.overlap.store(true, Ordering::SeqCst);
        }
        std::thread::sleep(Duration::from_millis(20));
        self.ocr_active.fetch_sub(1, Ordering::SeqCst);
        Ok(OcrText {
            text: format!("rendered page {}", image.width()),
            confidence: Some(0.9),
            regions: Vec::new(),
        })
    }
}

struct FailOnPageOcr {
    page: u32,
}

impl OcrBackend for FailOnPageOcr {
    fn recognize(&self, image: RgbImage) -> Result<OcrText, OcrError> {
        if image.width() == self.page {
            return Err(OcrError::Ocr {
                message: "boom".to_string(),
            });
        }
        Ok(OcrText {
            text: format!("rendered page {}", image.width()),
            confidence: Some(0.9),
            regions: Vec::new(),
        })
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
    assert_eq!(result.stats.page_count, 3);
    assert_eq!(result.stats.workers, 1);
    #[cfg(target_os = "linux")]
    assert!(result.stats.peak_rss_kb > 0);
}

#[tokio::test]
async fn parallel_workers_process_pages_concurrently_and_keep_order() {
    let pdf = FakePdf::new((1..=6).map(|number| info(number, true)).collect(), &[]);
    let active = Arc::new(AtomicUsize::new(0));
    let max_active = Arc::new(AtomicUsize::new(0));
    let workers = (0..3)
        .map(|_| PageEchoOcr::new(active.clone(), max_active.clone()))
        .collect();
    let pipeline =
        OcrPipeline::from_workers(pdf, workers, OcrLimits::default()).expect("valid worker set");
    let result = pipeline
        .process("scan.pdf", b"%PDF-1.7\n")
        .await
        .expect("process");

    assert_eq!(result.stats.workers, 3);
    assert_eq!(result.stats.ocr_pages, 6);
    assert_eq!(result.stats.page_count, 6);
    assert!(
        max_active.load(Ordering::SeqCst) >= 2,
        "three workers must overlap"
    );
    assert!(result.stats.ocr_wall_ms > 0);
    assert!(result.stats.ocr_ms > 0);
    assert!(
        result
            .document
            .pages
            .iter()
            .map(|page| page.text.as_str())
            .eq([
                "rendered page 1",
                "rendered page 2",
                "rendered page 3",
                "rendered page 4",
                "rendered page 5",
                "rendered page 6",
            ])
    );
}

#[tokio::test]
async fn rendering_overlaps_with_recognition() {
    let render_active = Arc::new(AtomicUsize::new(0));
    let ocr_active = Arc::new(AtomicUsize::new(0));
    let overlap = Arc::new(AtomicBool::new(false));
    let pdf = SlowPdf::new(
        5,
        render_active.clone(),
        ocr_active.clone(),
        overlap.clone(),
    );
    let workers = (0..2)
        .map(|_| OverlapOcr {
            render_active: render_active.clone(),
            ocr_active: ocr_active.clone(),
            overlap: overlap.clone(),
        })
        .collect();
    let pipeline =
        OcrPipeline::from_workers(pdf, workers, OcrLimits::default()).expect("valid worker set");
    let result = pipeline
        .process("scan.pdf", b"%PDF-1.7\n")
        .await
        .expect("process");

    assert_eq!(result.stats.ocr_pages, 5);
    assert!(
        overlap.load(Ordering::SeqCst),
        "the renderer and the OCR workers must overlap"
    );
    assert_eq!(result.document.pages[0].text, "rendered page 1");
    assert_eq!(result.document.pages[4].text, "rendered page 5");
}

#[tokio::test]
async fn progress_callback_reports_each_completed_page() {
    let pdf = FakePdf::new((1..=5).map(|number| info(number, true)).collect(), &[]);
    let active = Arc::new(AtomicUsize::new(0));
    let max_active = Arc::new(AtomicUsize::new(0));
    let workers = (0..2)
        .map(|_| PageEchoOcr::new(active.clone(), max_active.clone()))
        .collect();
    let pipeline =
        OcrPipeline::from_workers(pdf, workers, OcrLimits::default()).expect("valid worker set");
    let seen = Arc::new(Mutex::new(Vec::new()));
    let sink = seen.clone();
    pipeline
        .process_with_progress("scan.pdf", b"%PDF-1.7\n", &move |done, total| {
            sink.lock().expect("progress").push((done, total));
        })
        .await
        .expect("process");

    let mut seen = seen.lock().expect("progress").clone();
    seen.sort_unstable();
    assert_eq!(seen, vec![(1, 5), (2, 5), (3, 5), (4, 5), (5, 5)]);
}

#[tokio::test]
async fn parallel_worker_failure_names_the_page() {
    let pdf = FakePdf::new((1..=6).map(|number| info(number, true)).collect(), &[]);
    let workers = (0..3).map(|_| FailOnPageOcr { page: 3 }).collect();
    let pipeline =
        OcrPipeline::from_workers(pdf, workers, OcrLimits::default()).expect("valid worker set");
    let error = pipeline
        .process("scan.pdf", b"%PDF-1.7\n")
        .await
        .expect_err("page 3 must fail");

    assert!(matches!(
        error,
        OcrError::Page { page: 3, ref message } if message.contains("boom")
    ));
}

#[test]
fn empty_worker_set_is_rejected() {
    assert!(
        OcrPipeline::from_workers(
            FakePdf::new(vec![info(1, true)], &[]),
            Vec::<FakeOcr>::new(),
            OcrLimits::default(),
        )
        .is_err()
    );
}

#[test]
fn from_workers_keeps_every_engine() {
    let active = Arc::new(AtomicUsize::new(0));
    let max_active = Arc::new(AtomicUsize::new(0));
    let workers = (0..5)
        .map(|_| PageEchoOcr::new(active.clone(), max_active.clone()))
        .collect();
    let pipeline =
        OcrPipeline::from_workers(FakePdf::new(vec![], &[]), workers, OcrLimits::default())
            .expect("valid worker set");
    assert_eq!(pipeline.workers(), 5);
}

#[tokio::test]
async fn page_selection_only_processes_selected_pages() {
    let pdf = FakePdf::new(vec![info(1, true), info(2, true), info(3, true)], &[]);
    let renders = pdf.renders.clone();
    let pipeline = OcrPipeline::new(pdf, FakeOcr::default(), OcrLimits::default())
        .with_pages(vec![3, 1])
        .expect("valid selection");
    let result = pipeline
        .process("scan.pdf", b"%PDF-1.7\n")
        .await
        .expect("process");

    assert_eq!(*renders.lock().unwrap(), vec![1, 3]);
    assert_eq!(
        result
            .document
            .pages
            .iter()
            .map(|page| page.number)
            .collect::<Vec<_>>(),
        vec![1, 3]
    );
    assert_eq!(result.document.source.pages, 3);
    assert_eq!(result.stats.page_count, 2);
    assert_eq!(result.stats.ocr_pages, 2);
}

#[tokio::test]
async fn page_selection_outside_the_document_is_rejected_before_rendering() {
    let pdf = FakePdf::new(vec![info(1, true)], &[]);
    let renders = pdf.renders.clone();
    let pipeline = OcrPipeline::new(pdf, PanicOcr, OcrLimits::default())
        .with_pages(vec![2])
        .expect("selection syntax is valid");
    let error = pipeline
        .process("scan.pdf", b"%PDF-1.7\n")
        .await
        .expect_err("page 2 does not exist");

    assert!(matches!(error, OcrError::InvalidPdf { ref message } if message.contains("page 2")));
    assert!(renders.lock().unwrap().is_empty());
}

#[test]
fn empty_page_selection_is_rejected() {
    let pipeline = OcrPipeline::new(
        FakePdf::new(vec![info(1, true)], &[]),
        FakeOcr::default(),
        OcrLimits::default(),
    );
    assert!(pipeline.with_pages(Vec::new()).is_err());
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
