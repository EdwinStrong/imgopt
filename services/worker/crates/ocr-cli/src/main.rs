use std::fs;
use std::path::{Path, PathBuf};

use anyhow::{Context, Result};
use clap::{Parser, ValueEnum};
use imgopt_ocr::{LiteparsePdf, ModelPaths, OarOcr, OcrModelSize, OcrPipeline, OcrRuntimeConfig};
use imgopt_ocr_domain::OcrLimits;

#[derive(Debug, Parser)]
#[command(name = "imgopt-ocr", about = "Local PDF/image OCR for imgopt")]
struct Cli {
    /// Input PDF, PNG or JPEG.
    #[arg(long)]
    input: PathBuf,

    /// Destination JSON document.
    #[arg(long)]
    out: PathBuf,

    /// Optional destination Markdown document.
    #[arg(long)]
    markdown: Option<PathBuf>,

    /// Directory containing the PP-OCRv6 model files. Defaults to $OAR_HOME,
    /// then ./models.
    #[arg(long)]
    models: Option<PathBuf>,

    /// Model preset. Medium is intentionally not exposed (slower, no CER gain).
    #[arg(long, value_enum, default_value_t = ModelSize::Small)]
    size: ModelSize,

    /// ONNX Runtime intra-op threads.
    #[arg(long, default_value_t = 2)]
    threads: usize,

    /// PDF render DPI (1..=300).
    #[arg(long, default_value_t = 300)]
    dpi: u32,

    /// Text detector long-side limit in pixels.
    #[arg(long, default_value_t = 960)]
    det_limit: u32,
}

#[derive(Debug, Clone, Copy, ValueEnum)]
enum ModelSize {
    Tiny,
    Small,
}

impl From<ModelSize> for OcrModelSize {
    fn from(value: ModelSize) -> Self {
        match value {
            ModelSize::Tiny => Self::Tiny,
            ModelSize::Small => Self::Small,
        }
    }
}

#[tokio::main]
async fn main() -> Result<()> {
    let filter = tracing_subscriber::EnvFilter::try_from_default_env()
        .unwrap_or_else(|_| tracing_subscriber::EnvFilter::new("warn"));
    tracing_subscriber::fmt()
        .with_env_filter(filter)
        .without_time()
        .init();

    run(Cli::parse()).await
}

async fn run(cli: Cli) -> Result<()> {
    let models_dir = cli
        .models
        .clone()
        .or_else(|| std::env::var_os("OAR_HOME").map(PathBuf::from))
        .unwrap_or_else(|| PathBuf::from("models"));
    let models = ModelPaths::in_dir(&models_dir, cli.size.into());
    let ocr = OarOcr::new(
        models,
        OcrRuntimeConfig {
            threads: cli.threads,
            det_limit: cli.det_limit,
        },
    )?;
    let pipeline =
        OcrPipeline::new(LiteparsePdf::new(), ocr, OcrLimits::default()).with_dpi(cli.dpi)?;

    let result = pipeline
        .process_file(&cli.input)
        .await
        .with_context(|| format!("process {}", cli.input.display()))?;

    write_json(&cli.out, &result.document)?;
    if let Some(markdown) = &cli.markdown {
        write_text(markdown, &result.document.markdown)?;
    }

    let stats = result.stats;
    println!(
        "{}: {} pages ({} text, {} ocr) {:.1}s",
        cli.input.display(),
        result.document.pages.len(),
        stats.text_pages,
        stats.ocr_pages,
        stats.total_ms as f64 / 1_000.0
    );
    println!(
        "timings ms: text_layer={} render={} ocr={} total={}",
        stats.text_layer_ms, stats.render_ms, stats.ocr_ms, stats.total_ms
    );
    println!("json: {}", cli.out.display());
    if let Some(markdown) = &cli.markdown {
        println!("markdown: {}", markdown.display());
    }
    Ok(())
}

fn write_json(path: &Path, document: &imgopt_ocr_domain::OcrDocument) -> Result<()> {
    let bytes = serde_json::to_vec_pretty(document).context("serialize OCR document")?;
    write_bytes(path, &bytes)
}

fn write_text(path: &Path, text: &str) -> Result<()> {
    write_bytes(path, text.as_bytes())
}

fn write_bytes(path: &Path, bytes: &[u8]) -> Result<()> {
    if let Some(parent) = path.parent()
        && !parent.as_os_str().is_empty()
    {
        fs::create_dir_all(parent)
            .with_context(|| format!("create directory {}", parent.display()))?;
    }
    fs::write(path, bytes).with_context(|| format!("write {}", path.display()))
}
