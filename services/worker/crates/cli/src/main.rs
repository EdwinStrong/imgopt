use std::fs;
use std::path::{Path, PathBuf};

use anyhow::{Context, Result};
use clap::{Parser, Subcommand};
use imgopt_domain::{ContentType, Limits};
use imgopt_imaging::process;

#[derive(Debug, Parser)]
#[command(name = "imgopt-worker", about = "Local imgopt image pipeline")]
struct Cli {
    #[command(subcommand)]
    command: Command,
}

#[derive(Debug, Subcommand)]
enum Command {
    /// Process one image into the v1 variants.
    Process {
        /// Input image (JPEG, PNG, WebP or AVIF).
        #[arg(long)]
        input: PathBuf,
        /// Directory for the generated variants.
        #[arg(long, default_value = "out")]
        out: PathBuf,
    },
}

#[tokio::main]
async fn main() -> Result<()> {
    tracing_subscriber::fmt()
        .with_env_filter("info")
        .without_time()
        .init();

    match Cli::parse().command {
        Command::Process { input, out } => process_file(&input, &out),
    }
}

fn process_file(input: &Path, out: &Path) -> Result<()> {
    let bytes = fs::read(input).with_context(|| format!("read {}", input.display()))?;
    let content_type = content_type_for(input)
        .with_context(|| format!("unsupported extension for {}", input.display()))?;

    let result = process(&bytes, content_type, Limits::default())
        .with_context(|| format!("process {}", input.display()))?;
    fs::create_dir_all(out).with_context(|| format!("create {}", out.display()))?;

    println!(
        "{}x{} source={} bytes",
        result.width,
        result.height,
        bytes.len()
    );
    let timings = result.timings;
    println!(
        "timings ms: validate={:.1} decode={:.1} color={:.1} orientation={:.1} \
         optimized={:.1} avif={:.1} thumb={:.1} total={:.1}",
        timings.validation.as_secs_f64() * 1_000.0,
        timings.decode.as_secs_f64() * 1_000.0,
        timings.color.as_secs_f64() * 1_000.0,
        timings.orientation.as_secs_f64() * 1_000.0,
        timings.optimized.as_secs_f64() * 1_000.0,
        timings.avif.as_secs_f64() * 1_000.0,
        timings.thumb.as_secs_f64() * 1_000.0,
        timings.total().as_secs_f64() * 1_000.0,
    );
    for variant in result.variants {
        let extension = extension_for(&variant.format);
        let path = out.join(format!("{}.{}", variant.id.as_str(), extension));
        fs::write(&path, &variant.bytes).with_context(|| format!("write {}", path.display()))?;
        println!(
            "{} {}x{} {} bytes",
            path.display(),
            variant.width,
            variant.height,
            variant.bytes.len()
        );
    }
    Ok(())
}

fn content_type_for(path: &Path) -> Option<ContentType> {
    let extension = path.extension()?.to_str()?.to_ascii_lowercase();
    match extension.as_str() {
        "jpg" | "jpeg" => Some(ContentType::Jpeg),
        "png" => Some(ContentType::Png),
        "webp" => Some(ContentType::Webp),
        "avif" => Some(ContentType::Avif),
        _ => None,
    }
}

fn extension_for(format: &str) -> &'static str {
    match format {
        "jpeg" => "jpg",
        "png" => "png",
        "webp" => "webp",
        "avif" => "avif",
        _ => "bin",
    }
}
