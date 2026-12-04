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

    /// ONNX Runtime intra-op threads per worker.
    #[arg(long, default_value_t = 2)]
    threads: usize,

    /// Page workers, each with its own OCR engine. Use 1 thread per worker.
    #[arg(long, default_value_t = 1, value_parser = parse_workers)]
    workers: usize,

    /// PDF render DPI (1..=300).
    #[arg(long, default_value_t = 300)]
    dpi: u32,

    /// Text detector long-side limit in pixels.
    #[arg(long, default_value_t = 960)]
    det_limit: u32,

    /// Recognition crops per inference. Omit to use the `oar-ocr` default.
    #[arg(long)]
    region_batch: Option<usize>,

    /// Pages per inference. Omit to use the `oar-ocr` default.
    #[arg(long)]
    image_batch: Option<usize>,

    /// ONNX Runtime graph optimization level (0..=3).
    #[arg(long, default_value_t = 1, value_parser = parse_opt_level)]
    opt_level: u8,

    /// ONNX Runtime spin-wait policy. Omit to use the ORT default.
    #[arg(long)]
    allow_spinning: Option<bool>,

    /// Benchmark only: process these 1-based pages (for example `1-5,9`).
    #[arg(long)]
    pages: Option<String>,

    /// Write stage timings as JSON.
    #[arg(long)]
    stats_out: Option<PathBuf>,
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
    let config = OcrRuntimeConfig {
        threads: cli.threads,
        det_limit: cli.det_limit,
        region_batch: cli.region_batch,
        image_batch: cli.image_batch,
        optimization_level: cli.opt_level,
        allow_spinning: cli.allow_spinning,
    };
    let mut workers = Vec::with_capacity(cli.workers);
    for _ in 0..cli.workers {
        workers.push(OarOcr::new(models.clone(), config)?);
    }
    let mut pipeline =
        OcrPipeline::from_workers(LiteparsePdf::new(), workers, OcrLimits::default())?
            .with_dpi(cli.dpi)?;
    if let Some(pages) = &cli.pages {
        let pages = parse_pages(pages).map_err(anyhow::Error::msg)?;
        pipeline = pipeline.with_pages(pages)?;
    }

    let result = pipeline
        .process_file(&cli.input)
        .await
        .with_context(|| format!("process {}", cli.input.display()))?;

    write_json(&cli.out, &result.document)?;
    if let Some(markdown) = &cli.markdown {
        write_text(markdown, &result.document.markdown)?;
    }
    if let Some(stats_out) = &cli.stats_out {
        write_json(stats_out, &result.stats)?;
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
        "timings ms: inspect={} text_layer={} render={} decode={} ocr={} ocr_wall={} total={}",
        stats.inspect_ms,
        stats.text_layer_ms,
        stats.render_ms,
        stats.decode_ms,
        stats.ocr_ms,
        stats.ocr_wall_ms,
        stats.total_ms
    );
    println!("json: {}", cli.out.display());
    if let Some(markdown) = &cli.markdown {
        println!("markdown: {}", markdown.display());
    }
    if let Some(stats_out) = &cli.stats_out {
        println!("stats: {}", stats_out.display());
    }
    Ok(())
}

fn parse_workers(value: &str) -> Result<usize, String> {
    let workers: usize = value
        .parse()
        .map_err(|_| "expected an integer from 1 to 16".to_string())?;
    if !(1..=16).contains(&workers) {
        return Err("expected an integer from 1 to 16".to_string());
    }
    Ok(workers)
}

fn parse_opt_level(value: &str) -> Result<u8, String> {
    let level: u8 = value
        .parse()
        .map_err(|_| "expected an integer from 0 to 3".to_string())?;
    if level > 3 {
        return Err("expected an integer from 0 to 3".to_string());
    }
    Ok(level)
}

fn parse_pages(value: &str) -> Result<Vec<u32>, String> {
    let mut pages = Vec::new();
    for part in value.split(',') {
        let part = part.trim();
        if part.is_empty() {
            return Err("page selection contains an empty item".to_string());
        }
        let (start, end) = match part.split_once('-') {
            Some((start, end)) => (parse_page_number(start)?, parse_page_number(end)?),
            None => {
                let page = parse_page_number(part)?;
                (page, page)
            }
        };
        if end < start {
            return Err(format!("page range {part} is reversed"));
        }
        pages.extend(start..=end);
    }
    pages.sort_unstable();
    pages.dedup();
    Ok(pages)
}

fn parse_page_number(value: &str) -> Result<u32, String> {
    let value = value.trim();
    if value.is_empty() {
        return Err("page selection contains an empty number".to_string());
    }
    let page: u32 = value
        .parse()
        .map_err(|_| format!("{value} is not a page number"))?;
    if page == 0 {
        return Err("page numbers start at 1".to_string());
    }
    Ok(page)
}

fn write_json<T: serde::Serialize>(path: &Path, value: &T) -> Result<()> {
    let bytes = serde_json::to_vec_pretty(value).context("serialize JSON")?;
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

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_page_ranges_and_sorts_them() {
        assert_eq!(parse_pages("3,1-2,5").expect("valid"), vec![1, 2, 3, 5]);
        assert_eq!(parse_pages(" 4 ").expect("valid"), vec![4]);
    }

    #[test]
    fn rejects_invalid_page_ranges() {
        for value in ["", "0", "3-1", "1,,2", "two", "1-", "-2"] {
            assert!(parse_pages(value).is_err(), "{value} must be rejected");
        }
    }

    #[test]
    fn opt_level_rejects_values_above_three() {
        assert!(parse_opt_level("0").is_ok());
        assert!(parse_opt_level("3").is_ok());
        assert!(parse_opt_level("4").is_err());
    }

    #[test]
    fn cli_accepts_benchmark_flags() {
        let cli = Cli::try_parse_from([
            "imgopt-ocr",
            "--input",
            "in.pdf",
            "--out",
            "out.json",
            "--pages",
            "1-3",
            "--region-batch",
            "16",
            "--allow-spinning",
            "false",
            "--workers",
            "5",
        ])
        .expect("benchmark flags must parse");
        assert_eq!(cli.pages.as_deref(), Some("1-3"));
        assert_eq!(cli.region_batch, Some(16));
        assert_eq!(cli.allow_spinning, Some(false));
        assert_eq!(cli.workers, 5);
    }

    #[test]
    fn cli_rejects_zero_workers() {
        assert!(
            Cli::try_parse_from([
                "imgopt-ocr",
                "--input",
                "in.pdf",
                "--out",
                "out.json",
                "--workers",
                "0",
            ])
            .is_err()
        );
    }
}
