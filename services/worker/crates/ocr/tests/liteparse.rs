use std::path::PathBuf;

use image::RgbImage;
use imgopt_ocr::{
    LiteparsePdf, ModelPaths, OarOcr, OcrBackend, OcrModelSize, OcrPipeline, OcrRuntimeConfig,
    OcrText, PdfEngine,
};
use imgopt_ocr_domain::{OcrError, OcrLimits, PageRoute};

struct CountingOcr;

impl OcrBackend for CountingOcr {
    fn recognize(&self, _image: RgbImage) -> Result<OcrText, OcrError> {
        Ok(OcrText {
            text: "texto reconocido".to_string(),
            confidence: Some(0.9),
            regions: Vec::new(),
        })
    }
}

struct PanicOcr;

impl OcrBackend for PanicOcr {
    fn recognize(&self, _image: RgbImage) -> Result<OcrText, OcrError> {
        panic!("OCR must not run for this fixture");
    }
}

fn corpus() -> PathBuf {
    std::env::var_os("IMGOPT_OCR_CORPUS")
        .map(PathBuf::from)
        .expect("set IMGOPT_OCR_CORPUS to the .local/ocr-corpus directory")
}

#[tokio::test]
#[ignore = "requires IMGOPT_OCR_CORPUS"]
async fn boe_prose_pages_route_to_text_layer_and_render_at_300_dpi() {
    let path = corpus().join("boe-constitution.pdf");
    let pdf = LiteparsePdf::new();

    let infos = pdf.inspect(&path, 12).await.expect("inspect");
    assert_eq!(infos.len(), 13, "inspect asks for max_pages + 1");
    for page in 9..=12 {
        let info = infos
            .iter()
            .find(|info| info.number == page)
            .expect("page present");
        assert!(
            !info.needs_ocr,
            "page {page} should use its text layer, reasons={:?}",
            info.reasons
        );
    }

    let text = pdf.extract_text(&path, &[10]).await.expect("extract text");
    assert_eq!(text.len(), 1);
    assert!(
        text[0].text.contains("CONSTITUCIÓN ESPAÑOLA"),
        "page 10 text did not contain the title: {:?}",
        text[0].text.chars().take(120).collect::<String>()
    );
    assert!(text[0].markdown.contains("Artículo"));

    let rendered = pdf.render(&path, &[10], 300).await.expect("render");
    assert_eq!(rendered.len(), 1);
    assert_eq!(rendered[0].width, 2480);
    assert_eq!(rendered[0].height, 3508);
    assert!(rendered[0].png.starts_with(&[0x89, b'P', b'N', b'G']));
}

#[tokio::test]
#[ignore = "requires IMGOPT_OCR_CORPUS"]
async fn scanned_pdf_routes_every_page_to_ocr() {
    let path = corpus().join("prepared/quixote/quixote-scan.pdf");
    let pdf = LiteparsePdf::new();
    let infos = pdf.inspect(&path, 20).await.expect("inspect");
    assert_eq!(infos.len(), 3);
    assert!(infos.iter().all(|info| info.needs_ocr));
    assert!(infos.iter().all(|info| info.text_length == 0));

    let rendered = pdf.render(&path, &[1], 300).await.expect("render");
    assert_eq!(rendered[0].width, 5756);
    assert_eq!(rendered[0].height, 8347);
}

#[tokio::test]
#[ignore = "requires IMGOPT_OCR_CORPUS"]
async fn mixed_pdf_keeps_text_and_ocr_pages_in_order() {
    let path = corpus().join("prepared/quixote/mixed.pdf");
    let pdf = LiteparsePdf::new();
    let infos = pdf.inspect(&path, 20).await.expect("inspect");
    assert_eq!(infos.len(), 4);
    assert!(!infos[0].needs_ocr);
    assert!(infos[1..].iter().all(|info| info.needs_ocr));

    let pipeline = OcrPipeline::new(pdf, CountingOcr, OcrLimits::default());
    let result = pipeline.process_file(&path).await.expect("process");

    assert_eq!(result.document.pages.len(), 4);
    assert_eq!(result.document.pages[0].route, PageRoute::TextLayer);
    assert!(result.document.pages[0].text.contains("CONSTITUCIÓN"));
    for page in &result.document.pages[1..] {
        assert_eq!(page.route, PageRoute::Ocr);
        assert_eq!(page.text, "texto reconocido");
    }
    assert_eq!(result.stats.text_pages, 1);
    assert_eq!(result.stats.ocr_pages, 3);
}

#[tokio::test]
#[ignore = "requires IMGOPT_OCR_CORPUS"]
async fn text_layer_pdf_never_calls_ocr() {
    let path = corpus().join("prepared/quixote/boe-page-9.pdf");
    let pdf = LiteparsePdf::new();
    let pipeline = OcrPipeline::new(pdf, PanicOcr, OcrLimits::default());
    let result = pipeline.process_file(&path).await.expect("process");

    assert_eq!(result.document.pages.len(), 1);
    assert_eq!(result.document.pages[0].route, PageRoute::TextLayer);
    assert!(result.document.pages[0].text.contains("CONSTITUCIÓN"));
    assert_eq!(result.stats.ocr_pages, 0);
}

#[tokio::test]
#[ignore = "requires IMGOPT_OCR_CORPUS and IMGOPT_OCR_MODELS"]
async fn tiny_model_reads_the_spanish_prose_page() {
    let models = std::env::var_os("IMGOPT_OCR_MODELS")
        .map(PathBuf::from)
        .expect("set IMGOPT_OCR_MODELS to the .local/ocr-models directory");
    let pdf = LiteparsePdf::new();
    let path = corpus().join("boe-constitution.pdf");
    let rendered = pdf.render(&path, &[10], 300).await.expect("render");
    let image = image::load_from_memory(&rendered[0].png)
        .expect("decode render")
        .to_rgb8();

    let ocr = OarOcr::new(
        ModelPaths::in_dir(&models, OcrModelSize::Tiny),
        OcrRuntimeConfig::default(),
    )
    .expect("build OCR");
    let text = ocr.recognize(image).expect("recognize");

    let lower = text.text.to_lowercase();
    assert!(
        lower.contains("constitución") || lower.contains("constitucion"),
        "OCR text did not contain the title: {:?}",
        text.text.chars().take(200).collect::<String>()
    );
    assert!(lower.contains("artículo") || lower.contains("articulo"));
    assert!(
        text.confidence.unwrap_or(0.0) > 0.90,
        "confidence too low: {:?}",
        text.confidence
    );
}
