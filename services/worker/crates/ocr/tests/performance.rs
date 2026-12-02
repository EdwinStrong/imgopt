use std::path::PathBuf;
use std::time::{Duration, Instant};

use imgopt_ocr::{ModelPaths, OarOcr, OcrBackend, OcrModelSize, OcrRuntimeConfig};

fn env_path(name: &str) -> PathBuf {
    std::env::var_os(name)
        .map(PathBuf::from)
        .unwrap_or_else(|| panic!("set {name}"))
}

#[test]
#[ignore = "requires IMGOPT_OCR_IMAGES and IMGOPT_OCR_MODELS; run with --release"]
fn twenty_page_ocr_envelope() {
    let models = env_path("IMGOPT_OCR_MODELS");
    let images = env_path("IMGOPT_OCR_IMAGES");
    let size = std::env::var("IMGOPT_OCR_MODEL_SIZE")
        .ok()
        .and_then(|value| OcrModelSize::parse(&value))
        .unwrap_or(OcrModelSize::Small);

    let mut paths: Vec<PathBuf> = std::fs::read_dir(&images)
        .expect("read images directory")
        .filter_map(|entry| entry.ok().map(|entry| entry.path()))
        .filter(|path| {
            matches!(
                path.extension().and_then(|value| value.to_str()),
                Some("png" | "jpg" | "jpeg")
            )
        })
        .collect();
    paths.sort();
    paths.truncate(20);
    assert_eq!(paths.len(), 20, "performance corpus must contain 20 images");

    let ocr = OarOcr::new(
        ModelPaths::in_dir(&models, size),
        OcrRuntimeConfig::default(),
    )
    .expect("build OCR");
    let build_started = Instant::now();
    ocr.warm_up().expect("load models");
    let build_ms = build_started.elapsed().as_millis();

    let started = Instant::now();
    for path in &paths {
        let image = image::open(path)
            .unwrap_or_else(|error| panic!("open {}: {error}", path.display()))
            .to_rgb8();
        let text = ocr
            .recognize(image)
            .unwrap_or_else(|error| panic!("OCR {}: {error}", path.display()));
        assert!(
            !text.text.trim().is_empty(),
            "empty OCR output for {}",
            path.display()
        );
    }
    let elapsed = started.elapsed();
    let per_page = elapsed.as_secs_f64() / paths.len() as f64;

    println!(
        "model={} pages={} build_ms={} total_ms={} ms_per_page={:.0}",
        size.as_str(),
        paths.len(),
        build_ms,
        elapsed.as_millis(),
        per_page * 1_000.0
    );

    assert!(
        elapsed < Duration::from_secs(15 * 60),
        "20-page OCR took {elapsed:?}, over the 15-minute Lambda budget"
    );
}
