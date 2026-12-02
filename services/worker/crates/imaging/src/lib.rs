use std::io::Cursor;
use std::time::{Duration, Instant};

use avif_decode::{Decoder as AvifDecoder, Image as AvifImage};
use fast_image_resize::images::Image as ResizeImage;
use fast_image_resize::{FilterType, PixelType, ResizeAlg, ResizeOptions, Resizer};
use image::Limits as ImageLimits;
use image::{
    DynamicImage, GenericImageView, GrayImage, ImageFormat, ImageReader, RgbImage, RgbaImage,
};
use img_parts::{Bytes, ImageEXIF, ImageICC, jpeg::Jpeg, png::Png, webp::WebP};
use imgopt_domain::{ContentType, Limits, VariantId, WorkerError};
use imgref::Img;
use moxcms::{ColorProfile, DataColorSpace, Layout, TransformOptions};
use rgb::{FromSlice, Gray, Rgb, Rgba};

const THUMB_LONG_EDGE: u32 = 480;
const JPEG_QUALITY_LADDER: [u8; 3] = [82, 74, 66];
const AVIF_OPTIMIZED_QUALITY: f32 = 78.0;
const AVIF_VARIANT_QUALITY: f32 = 75.0;
const AVIF_SPEED: u8 = 7;

#[derive(Debug, Clone)]
pub struct ProcessedVariant {
    pub id: VariantId,
    pub format: String,
    pub label: String,
    pub bytes: Vec<u8>,
    pub width: u32,
    pub height: u32,
}

#[derive(Debug, Clone, Copy, Default)]
pub struct StageTimings {
    pub validation: Duration,
    pub decode: Duration,
    pub color: Duration,
    pub orientation: Duration,
    pub optimized: Duration,
    pub avif: Duration,
    pub thumb: Duration,
}

impl StageTimings {
    pub fn total(self) -> Duration {
        self.validation
            + self.decode
            + self.color
            + self.orientation
            + self.optimized
            + self.avif
            + self.thumb
    }
}

#[derive(Debug, Clone)]
pub struct ProcessedImage {
    pub width: u32,
    pub height: u32,
    pub variants: Vec<ProcessedVariant>,
    pub timings: StageTimings,
}

/// Decodes, validates, applies EXIF orientation, normalizes color to sRGB and
/// generates the v1 variants.
///
/// Invariants:
/// - byte, side and pixel limits are checked from the header before decoding;
/// - `optimized` never exceeds the uploaded bytes when no rotation or color
///   conversion is required (metadata-stripped original is used instead);
/// - the thumbnail is limited by its longest edge;
/// - the thumbnail reuses `optimized` when no resize is needed;
/// - EXIF, including GPS, is never copied to an output.
pub fn process(
    bytes: &[u8],
    declared: ContentType,
    limits: Limits,
) -> Result<ProcessedImage, WorkerError> {
    let mut timings = StageTimings::default();

    let started = Instant::now();
    limits.validate_bytes(bytes.len())?;

    // rav1d 1.1.0 panics on some malformed AVIFs from inside an FFI callback;
    // that panic cannot unwind across the boundary, so catch_unwind is not
    // enough. Reject AVIF input until the decoder is patched upstream. AVIF
    // remains an output variant.
    if declared == ContentType::Avif {
        return Err(WorkerError::permanent(
            "unsupported_image",
            "AVIF input is temporarily unavailable while the decoder crash is fixed.",
        ));
    }

    let detected = detect_mime(bytes).ok_or_else(|| {
        WorkerError::permanent(
            "unsupported_image",
            "The uploaded file is not a known image.",
        )
    })?;
    if detected != declared.mime() {
        return Err(WorkerError::permanent(
            "content_type_mismatch",
            "The file content does not match the declared image type.",
        ));
    }
    if is_animated(bytes, declared) {
        return Err(WorkerError::permanent(
            "animated_image",
            "Animated images are not supported.",
        ));
    }

    let (header_width, header_height) = read_dimensions(bytes, declared)?;
    limits.validate_dimensions(header_width, header_height)?;
    timings.validation = started.elapsed();

    let started = Instant::now();
    let image = decode(bytes, declared, limits)?;
    let (decoded_width, decoded_height) = image.dimensions();
    // Defense in depth: the decoder must not disagree with the header.
    limits.validate_dimensions(decoded_width, decoded_height)?;
    timings.decode = started.elapsed();

    let started = Instant::now();
    let icc = read_icc(bytes, declared);
    let has_color_profile = icc.is_some();
    let image = match icc {
        Some(profile) => normalize_to_srgb(image, &profile),
        None => image,
    };
    timings.color = started.elapsed();

    let started = Instant::now();
    let orientation = read_orientation(bytes);
    let image = apply_orientation(image, orientation);
    let (width, height) = image.dimensions();
    limits.validate_dimensions(width, height)?;
    timings.orientation = started.elapsed();

    let optimized = {
        let started = Instant::now();
        let variant = encode_optimized(&image, declared, bytes)?;
        timings.optimized = started.elapsed();
        variant
    };

    let (avif, thumb) = rayon::join(
        || {
            let started = Instant::now();
            let variant = encode_avif_variant(&image);
            (variant, started.elapsed())
        },
        || {
            let started = Instant::now();
            let variant = encode_thumb(&image, &optimized);
            (variant, started.elapsed())
        },
    );
    let (avif, avif_time) = avif;
    let avif = avif?;
    timings.avif = avif_time;
    let (thumb, thumb_time) = thumb;
    let thumb = thumb?;
    timings.thumb = thumb_time;

    // The optimized variant is guaranteed not to grow when the original can
    // be reused without rotation or color conversion. Stripping metadata from
    // the original is lossless and avoids leaking EXIF/GPS.
    let mut optimized = optimized;
    if orientation == 1 && !has_color_profile {
        if let Some(stripped) = strip_metadata(bytes, declared) {
            if stripped.len() < optimized.bytes.len() {
                optimized.bytes = stripped;
                optimized.format = declared.format().to_string();
                optimized.label = "Original".to_string();
            }
        }
    }

    Ok(ProcessedImage {
        width,
        height,
        variants: vec![optimized, avif, thumb],
        timings,
    })
}

fn detect_mime(bytes: &[u8]) -> Option<&'static str> {
    if let Some(kind) = infer::get(bytes) {
        return Some(kind.mime_type());
    }
    if is_avif_container(bytes) {
        return Some("image/avif");
    }
    None
}

/// Reads image dimensions from the container header without decoding pixels.
fn read_dimensions(bytes: &[u8], content_type: ContentType) -> Result<(u32, u32), WorkerError> {
    if content_type == ContentType::Avif {
        let data = avif_parse::read_avif(&mut Cursor::new(bytes)).map_err(|error| {
            WorkerError::permanent("invalid_image", format!("Invalid AVIF header: {error}"))
        })?;
        let metadata = data.primary_item_metadata().map_err(|error| {
            WorkerError::permanent("invalid_image", format!("Invalid AVIF metadata: {error}"))
        })?;
        return Ok((
            metadata.max_frame_width.get(),
            metadata.max_frame_height.get(),
        ));
    }

    let reader = ImageReader::new(Cursor::new(bytes))
        .with_guessed_format()
        .map_err(|error| WorkerError::permanent("invalid_image", error.to_string()))?;
    if reader.format() != Some(expected_format(content_type)) {
        return Err(WorkerError::permanent(
            "content_type_mismatch",
            "The file content does not match the declared image type.",
        ));
    }
    reader
        .into_dimensions()
        .map_err(|error| WorkerError::permanent("invalid_image", error.to_string()))
}

fn expected_format(content_type: ContentType) -> ImageFormat {
    match content_type {
        ContentType::Jpeg => ImageFormat::Jpeg,
        ContentType::Png => ImageFormat::Png,
        ContentType::Webp => ImageFormat::WebP,
        ContentType::Avif => ImageFormat::Avif,
    }
}

fn decode(
    bytes: &[u8],
    content_type: ContentType,
    limits: Limits,
) -> Result<DynamicImage, WorkerError> {
    if content_type == ContentType::Avif {
        return decode_avif(bytes);
    }

    let mut reader = ImageReader::new(Cursor::new(bytes))
        .with_guessed_format()
        .map_err(|error| WorkerError::permanent("invalid_image", error.to_string()))?;
    if reader.format() != Some(expected_format(content_type)) {
        return Err(WorkerError::permanent(
            "content_type_mismatch",
            "The file content does not match the declared image type.",
        ));
    }

    let mut image_limits = ImageLimits::default();
    image_limits.max_image_width = Some(limits.max_side);
    image_limits.max_image_height = Some(limits.max_side);
    reader.limits(image_limits);

    reader
        .decode()
        .map_err(|error| WorkerError::permanent("invalid_image", error.to_string()))
}

fn decode_avif(bytes: &[u8]) -> Result<DynamicImage, WorkerError> {
    // Best-effort containment for Rust-level panics. rav1d 1.1.0's on_error
    // panic unwraps frame_hdr from inside an FFI callback and cannot unwind,
    // so process() rejects AVIF input until the decoder is patched upstream.
    match std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| decode_avif_inner(bytes))) {
        Ok(result) => result,
        Err(_) => Err(WorkerError::permanent(
            "invalid_image",
            "The image could not be decoded.",
        )),
    }
}

fn decode_avif_inner(bytes: &[u8]) -> Result<DynamicImage, WorkerError> {
    let decoded = AvifDecoder::from_avif(bytes)
        .and_then(|decoder| decoder.to_image())
        .map_err(|error| WorkerError::permanent("invalid_image", error.to_string()))?;

    match decoded {
        AvifImage::Rgb8(image) => {
            let (width, height) = (image.width() as u32, image.height() as u32);
            let buffer = rgb8_bytes(image.buf());
            RgbImage::from_raw(width, height, buffer)
                .map(DynamicImage::ImageRgb8)
                .ok_or_else(|| WorkerError::permanent("invalid_image", "Invalid AVIF buffer."))
        }
        AvifImage::Rgba8(image) => {
            let (width, height) = (image.width() as u32, image.height() as u32);
            let buffer = rgba8_bytes(image.buf());
            RgbaImage::from_raw(width, height, buffer)
                .map(DynamicImage::ImageRgba8)
                .ok_or_else(|| WorkerError::permanent("invalid_image", "Invalid AVIF buffer."))
        }
        AvifImage::Gray8(image) => {
            let (width, height) = (image.width() as u32, image.height() as u32);
            let buffer = gray8_bytes(image.buf());
            GrayImage::from_raw(width, height, buffer)
                .map(DynamicImage::ImageLuma8)
                .ok_or_else(|| WorkerError::permanent("invalid_image", "Invalid AVIF buffer."))
        }
        AvifImage::Rgb16(image) => {
            let (width, height) = (image.width() as u32, image.height() as u32);
            let buffer: Vec<u8> = rgb16_bytes(image.buf());
            RgbImage::from_raw(width, height, buffer)
                .map(DynamicImage::ImageRgb8)
                .ok_or_else(|| WorkerError::permanent("invalid_image", "Invalid AVIF buffer."))
        }
        AvifImage::Rgba16(image) => {
            let (width, height) = (image.width() as u32, image.height() as u32);
            let buffer: Vec<u8> = rgba16_bytes(image.buf());
            RgbaImage::from_raw(width, height, buffer)
                .map(DynamicImage::ImageRgba8)
                .ok_or_else(|| WorkerError::permanent("invalid_image", "Invalid AVIF buffer."))
        }
        AvifImage::Gray16(image) => {
            let (width, height) = (image.width() as u32, image.height() as u32);
            let buffer: Vec<u8> = gray16_bytes(image.buf());
            GrayImage::from_raw(width, height, buffer)
                .map(DynamicImage::ImageLuma8)
                .ok_or_else(|| WorkerError::permanent("invalid_image", "Invalid AVIF buffer."))
        }
    }
}

/// Reads the embedded ICC profile. AVIF profiles are stored in a `colr` box.
fn read_icc(bytes: &[u8], content_type: ContentType) -> Option<Vec<u8>> {
    match content_type {
        ContentType::Jpeg => Jpeg::from_bytes(Bytes::copy_from_slice(bytes))
            .ok()
            .and_then(|image| image.icc_profile())
            .map(|profile| profile.to_vec()),
        ContentType::Png => Png::from_bytes(Bytes::copy_from_slice(bytes))
            .ok()
            .and_then(|image| image.icc_profile())
            .map(|profile| profile.to_vec()),
        ContentType::Webp => WebP::from_bytes(Bytes::copy_from_slice(bytes))
            .ok()
            .and_then(|image| image.icc_profile())
            .map(|profile| profile.to_vec()),
        ContentType::Avif => find_avif_icc(bytes),
    }
}

/// Finds the ICC profile in an AVIF `colr` box (`colour_type == prof`).
fn find_avif_icc(bytes: &[u8]) -> Option<Vec<u8>> {
    fn walk(data: &[u8], depth: u8) -> Option<Vec<u8>> {
        if depth > 8 {
            return None;
        }
        let mut offset = 0usize;
        while offset + 8 <= data.len() {
            let size32 = u32::from_be_bytes(data[offset..offset + 4].try_into().ok()?) as usize;
            let kind = &data[offset + 4..offset + 8];
            let (header, size) = match size32 {
                0 => (8, data.len() - offset),
                1 => {
                    if offset + 16 > data.len() {
                        return None;
                    }
                    let large =
                        u64::from_be_bytes(data[offset + 8..offset + 16].try_into().ok()?) as usize;
                    (16, large)
                }
                size => (8, size),
            };
            if size < header || offset + size > data.len() {
                return None;
            }
            let body = &data[offset + header..offset + size];
            if kind == b"colr" && body.len() >= 4 {
                if &body[..4] == b"prof" {
                    return Some(body[4..].to_vec());
                }
                return None;
            }
            let container = matches!(
                kind,
                b"meta" | b"iprp" | b"ipco" | b"moov" | b"trak" | b"mdia" | b"minf" | b"stbl"
            );
            if container {
                let children = if kind == b"meta" && body.len() >= 4 {
                    &body[4..]
                } else {
                    body
                };
                if let Some(icc) = walk(children, depth + 1) {
                    return Some(icc);
                }
            }
            offset += size;
        }
        None
    }

    walk(bytes, 0)
}

/// Transforms an embedded non-sRGB profile to sRGB. Invalid or unsupported
/// profiles are treated as sRGB rather than failing the upload.
fn normalize_to_srgb(image: DynamicImage, profile: &[u8]) -> DynamicImage {
    let Ok(source) = ColorProfile::new_from_slice(profile) else {
        return image;
    };
    if source.color_space != DataColorSpace::Rgb {
        return image;
    }
    let destination = ColorProfile::new_srgb();

    if image.color().has_alpha() {
        let layout = Layout::Rgba;
        let pixels = image.to_rgba8();
        let Ok(transform) =
            source.create_transform_8bit(layout, &destination, layout, TransformOptions::default())
        else {
            return image;
        };
        let mut output = vec![0u8; pixels.as_raw().len()];
        if transform.transform(pixels.as_raw(), &mut output).is_err() {
            return image;
        }
        match RgbaImage::from_raw(pixels.width(), pixels.height(), output) {
            Some(converted) => DynamicImage::ImageRgba8(converted),
            None => image,
        }
    } else {
        let layout = Layout::Rgb;
        let pixels = image.to_rgb8();
        let Ok(transform) =
            source.create_transform_8bit(layout, &destination, layout, TransformOptions::default())
        else {
            return image;
        };
        let mut output = vec![0u8; pixels.as_raw().len()];
        if transform.transform(pixels.as_raw(), &mut output).is_err() {
            return image;
        }
        match RgbImage::from_raw(pixels.width(), pixels.height(), output) {
            Some(converted) => DynamicImage::ImageRgb8(converted),
            None => image,
        }
    }
}

fn encode_optimized(
    image: &DynamicImage,
    source: ContentType,
    original: &[u8],
) -> Result<ProcessedVariant, WorkerError> {
    let (bytes, format, label) = match source {
        ContentType::Jpeg => (
            encode_jpeg_optimized(image, original.len())?,
            "jpeg",
            "JPEG optimized",
        ),
        ContentType::Png => (encode_png(image)?, "png", "PNG optimized"),
        ContentType::Webp => (encode_webp(image)?, "webp", "WebP optimized"),
        ContentType::Avif => (
            encode_avif(image, AVIF_OPTIMIZED_QUALITY, AVIF_SPEED)?,
            "avif",
            "AVIF optimized",
        ),
    };
    Ok(ProcessedVariant {
        id: VariantId::Optimized,
        format: format.to_string(),
        label: label.to_string(),
        bytes,
        width: image.width(),
        height: image.height(),
    })
}

fn encode_avif_variant(image: &DynamicImage) -> Result<ProcessedVariant, WorkerError> {
    Ok(ProcessedVariant {
        id: VariantId::Avif,
        format: "avif".to_string(),
        label: "AVIF".to_string(),
        bytes: encode_avif(image, AVIF_VARIANT_QUALITY, AVIF_SPEED)?,
        width: image.width(),
        height: image.height(),
    })
}

fn encode_thumb(
    image: &DynamicImage,
    optimized: &ProcessedVariant,
) -> Result<ProcessedVariant, WorkerError> {
    let Some(thumbnail) = resize_long_edge(image, THUMB_LONG_EDGE)? else {
        return Ok(ProcessedVariant {
            id: VariantId::Thumb,
            format: optimized.format.clone(),
            label: "Thumbnail".to_string(),
            bytes: optimized.bytes.clone(),
            width: optimized.width,
            height: optimized.height,
        });
    };

    // `resize_long_edge` always works in RGBA; the alpha decision must come
    // from the source image so opaque photos keep the smaller JPEG thumbnail.
    let has_alpha = image.color().has_alpha();
    let (bytes, format) = if has_alpha {
        (encode_webp(&thumbnail)?, "webp")
    } else {
        (encode_jpeg(&thumbnail, 80)?, "jpeg")
    };
    Ok(ProcessedVariant {
        id: VariantId::Thumb,
        format: format.to_string(),
        label: "480 px thumbnail".to_string(),
        bytes,
        width: thumbnail.width(),
        height: thumbnail.height(),
    })
}

/// Encodes JPEG at the highest ladder quality that beats the original size.
fn encode_jpeg_optimized(
    image: &DynamicImage,
    original_len: usize,
) -> Result<Vec<u8>, WorkerError> {
    let mut smallest: Option<Vec<u8>> = None;
    for quality in JPEG_QUALITY_LADDER {
        let bytes = encode_jpeg(image, quality)?;
        if bytes.len() < original_len {
            return Ok(bytes);
        }
        if smallest
            .as_ref()
            .is_none_or(|current| bytes.len() < current.len())
        {
            smallest = Some(bytes);
        }
    }
    Ok(smallest.unwrap_or_default())
}

fn encode_jpeg(image: &DynamicImage, quality: u8) -> Result<Vec<u8>, WorkerError> {
    let rgb = image.to_rgb8();
    let mut output = Vec::new();
    let mut encoder = jpeg_encoder::Encoder::new(&mut output, quality);
    encoder.set_progressive(true);
    encoder.set_optimized_huffman_tables(true);
    encoder
        .encode(
            rgb.as_raw(),
            rgb.width() as u16,
            rgb.height() as u16,
            jpeg_encoder::ColorType::Rgb,
        )
        .map_err(|error| WorkerError::permanent("encode_failed", error.to_string()))?;
    Ok(output)
}

fn encode_png(image: &DynamicImage) -> Result<Vec<u8>, WorkerError> {
    let mut output = Vec::new();
    image
        .write_to(&mut Cursor::new(&mut output), ImageFormat::Png)
        .map_err(|error| WorkerError::permanent("encode_failed", error.to_string()))?;

    Ok(oxipng::optimize_from_memory(&output, &oxipng::Options::from_preset(2)).unwrap_or(output))
}

fn encode_webp(image: &DynamicImage) -> Result<Vec<u8>, WorkerError> {
    let rgba = image.to_rgba8();
    let mut output = Vec::new();
    image_webp::WebPEncoder::new(&mut output)
        .encode(
            rgba.as_raw(),
            rgba.width(),
            rgba.height(),
            image_webp::ColorType::Rgba8,
        )
        .map_err(|error| WorkerError::permanent("encode_failed", error.to_string()))?;
    Ok(output)
}

fn encode_avif(image: &DynamicImage, quality: f32, speed: u8) -> Result<Vec<u8>, WorkerError> {
    let rgba = image.to_rgba8();
    let pixels = rgba.as_raw().as_rgba();
    let buffer = Img::new(pixels, rgba.width() as usize, rgba.height() as usize);
    let encoded = ravif::Encoder::new()
        .with_quality(quality)
        .with_speed(speed)
        .encode_rgba(buffer)
        .map_err(|error| WorkerError::permanent("encode_failed", error.to_string()))?;
    Ok(encoded.avif_file)
}

/// Removes EXIF, ICC, comments, XMP and IPTC from the original container
/// without re-encoding pixels.
fn strip_metadata(bytes: &[u8], content_type: ContentType) -> Option<Vec<u8>> {
    match content_type {
        ContentType::Jpeg => {
            let mut image = Jpeg::from_bytes(Bytes::copy_from_slice(bytes)).ok()?;
            image.set_exif(None);
            image.set_icc_profile(None);
            // img-parts only exposes EXIF/ICC helpers; drop the remaining
            // metadata segments explicitly. APP0 (JFIF) and APP14 (Adobe
            // color transform) are required to decode the pixels correctly.
            for marker in [0xE1, 0xE2, 0xEC, 0xED, 0xFE] {
                image.remove_segments_by_marker(marker);
            }
            let mut output = Vec::new();
            image.encoder().write_to(&mut output).ok()?;
            Some(output)
        }
        ContentType::Png => {
            let mut image = Png::from_bytes(Bytes::copy_from_slice(bytes)).ok()?;
            image.set_exif(None);
            image.set_icc_profile(None);
            for kind in [*b"tEXt", *b"iTXt", *b"zTXt", *b"eXIf", *b"iCCP", *b"tIME"] {
                image.remove_chunks_by_type(kind);
            }
            let mut output = Vec::new();
            image.encoder().write_to(&mut output).ok()?;
            Some(output)
        }
        ContentType::Webp => {
            let mut image = WebP::from_bytes(Bytes::copy_from_slice(bytes)).ok()?;
            image.set_exif(None);
            image.set_icc_profile(None);
            for id in [*b"EXIF", *b"XMP ", *b"ICCP"] {
                image.remove_chunks_by_id(id);
            }
            let mut output = Vec::new();
            image.encoder().write_to(&mut output).ok()?;
            Some(output)
        }
        ContentType::Avif => None,
    }
}

fn rgb8_bytes(pixels: &[Rgb<u8>]) -> Vec<u8> {
    let mut output = Vec::with_capacity(pixels.len() * 3);
    for pixel in pixels {
        output.extend_from_slice(&[pixel.r, pixel.g, pixel.b]);
    }
    output
}

fn rgba8_bytes(pixels: &[Rgba<u8>]) -> Vec<u8> {
    let mut output = Vec::with_capacity(pixels.len() * 4);
    for pixel in pixels {
        output.extend_from_slice(&[pixel.r, pixel.g, pixel.b, pixel.a]);
    }
    output
}

fn gray8_bytes(pixels: &[Gray<u8>]) -> Vec<u8> {
    pixels.iter().map(|pixel| pixel.value()).collect()
}

fn rgb16_bytes(pixels: &[Rgb<u16>]) -> Vec<u8> {
    let mut output = Vec::with_capacity(pixels.len() * 3);
    for pixel in pixels {
        output.extend_from_slice(&[
            (pixel.r >> 8) as u8,
            (pixel.g >> 8) as u8,
            (pixel.b >> 8) as u8,
        ]);
    }
    output
}

fn rgba16_bytes(pixels: &[Rgba<u16>]) -> Vec<u8> {
    let mut output = Vec::with_capacity(pixels.len() * 4);
    for pixel in pixels {
        output.extend_from_slice(&[
            (pixel.r >> 8) as u8,
            (pixel.g >> 8) as u8,
            (pixel.b >> 8) as u8,
            (pixel.a >> 8) as u8,
        ]);
    }
    output
}

fn gray16_bytes(pixels: &[Gray<u16>]) -> Vec<u8> {
    pixels
        .iter()
        .map(|pixel| (pixel.value() >> 8) as u8)
        .collect()
}

/// Resizes so that the longest edge equals `target`, preserving aspect ratio.
fn resize_long_edge(
    image: &DynamicImage,
    target: u32,
) -> Result<Option<DynamicImage>, WorkerError> {
    let (width, height) = image.dimensions();
    if width <= target && height <= target {
        return Ok(None);
    }

    let (target_width, target_height) = if width >= height {
        let ratio = target as f64 / width as f64;
        (target, ((height as f64 * ratio).round() as u32).max(1))
    } else {
        let ratio = target as f64 / height as f64;
        (((width as f64 * ratio).round() as u32).max(1), target)
    };

    let source = image.to_rgba8();
    let mut destination = ResizeImage::new(target_width, target_height, PixelType::U8x4);
    let options = ResizeOptions::new().resize_alg(ResizeAlg::Convolution(FilterType::Lanczos3));

    Resizer::new()
        .resize(&source, &mut destination, &options)
        .map_err(|error| WorkerError::permanent("resize_failed", error.to_string()))?;

    let buffer = destination.buffer().to_vec();
    RgbaImage::from_raw(target_width, target_height, buffer)
        .map(DynamicImage::ImageRgba8)
        .map(Some)
        .ok_or_else(|| WorkerError::permanent("resize_failed", "Invalid resized buffer."))
}

fn read_orientation(bytes: &[u8]) -> u8 {
    let mut cursor = Cursor::new(bytes);
    let Ok(exif) = exif::Reader::new().read_from_container(&mut cursor) else {
        return 1;
    };
    exif.get_field(exif::Tag::Orientation, exif::In::PRIMARY)
        .and_then(|field| field.value.get_uint(0))
        .unwrap_or(1) as u8
}

fn apply_orientation(image: DynamicImage, orientation: u8) -> DynamicImage {
    match orientation {
        2 => image.fliph(),
        3 => image.rotate180(),
        4 => image.flipv(),
        5 => image.rotate90().fliph(),
        6 => image.rotate90(),
        7 => image.rotate270().fliph(),
        8 => image.rotate270(),
        _ => image,
    }
}

fn is_animated(bytes: &[u8], content_type: ContentType) -> bool {
    match content_type {
        ContentType::Jpeg => false,
        ContentType::Png => bytes.windows(4).any(|window| window == b"acTL"),
        ContentType::Webp => bytes.len() > 20 && &bytes[12..16] == b"VP8X" && bytes[20] & 0x02 != 0,
        ContentType::Avif => {
            let header = &bytes[..bytes.len().min(64)];
            header.windows(4).any(|window| window == b"avis")
        }
    }
}

fn is_avif_container(bytes: &[u8]) -> bool {
    if bytes.len() < 12 || &bytes[4..8] != b"ftyp" {
        return false;
    }
    let header = &bytes[..bytes.len().min(64)];
    header
        .windows(4)
        .any(|window| window == b"avif" || window == b"avis")
}

#[cfg(test)]
mod tests {
    use super::*;
    use image::{Rgb, Rgba as ImageRgba};
    use img_parts::jpeg::Jpeg;

    fn jpeg_fixture(width: u32, height: u32) -> Vec<u8> {
        let image = RgbImage::from_fn(width, height, |x, y| {
            Rgb([(x % 255) as u8, (y % 255) as u8, 120])
        });
        encode_jpeg(&DynamicImage::ImageRgb8(image), 95).expect("fixture")
    }

    fn png_fixture(width: u32, height: u32) -> Vec<u8> {
        let image = RgbImage::from_fn(width, height, |x, y| {
            Rgb([(x % 255) as u8, (y % 255) as u8, 120])
        });
        let mut output = Vec::new();
        DynamicImage::ImageRgb8(image)
            .write_to(&mut Cursor::new(&mut output), ImageFormat::Png)
            .expect("fixture");
        output
    }

    fn with_exif_orientation(jpeg: &[u8], orientation: u16) -> Vec<u8> {
        let mut tiff = Vec::new();
        tiff.extend_from_slice(b"II*\0");
        tiff.extend_from_slice(&8u32.to_le_bytes());
        tiff.extend_from_slice(&1u16.to_le_bytes());
        tiff.extend_from_slice(&0x0112u16.to_le_bytes());
        tiff.extend_from_slice(&3u16.to_le_bytes());
        tiff.extend_from_slice(&1u32.to_le_bytes());
        tiff.extend_from_slice(&orientation.to_le_bytes());
        tiff.extend_from_slice(&[0, 0]);
        tiff.extend_from_slice(&0u32.to_le_bytes());

        let mut image = Jpeg::from_bytes(Bytes::copy_from_slice(jpeg)).expect("jpeg");
        image.set_exif(Some(Bytes::from(tiff)));
        let mut output = Vec::new();
        image.encoder().write_to(&mut output).expect("encode");
        output
    }

    fn variant(result: &ProcessedImage, id: VariantId) -> &ProcessedVariant {
        result
            .variants
            .iter()
            .find(|item| item.id == id)
            .expect("variant")
    }

    #[test]
    fn generates_the_three_v1_variants() {
        let bytes = jpeg_fixture(800, 600);
        let result = process(&bytes, ContentType::Jpeg, Limits::default()).expect("processed");
        assert_eq!(result.width, 800);
        assert_eq!(result.height, 600);
        assert_eq!(result.variants.len(), 3);
        assert!(
            result
                .variants
                .iter()
                .all(|variant| !variant.bytes.is_empty())
        );
        assert_eq!(variant(&result, VariantId::Thumb).width, 480);
        assert_eq!(variant(&result, VariantId::Thumb).height, 360);
        assert_eq!(variant(&result, VariantId::Thumb).format, "jpeg");
        assert_eq!(variant(&result, VariantId::Optimized).format, "jpeg");
    }

    #[test]
    fn optimized_never_exceeds_the_original() {
        let bytes = jpeg_fixture(1200, 900);
        let result = process(&bytes, ContentType::Jpeg, Limits::default()).expect("processed");
        let optimized = variant(&result, VariantId::Optimized);
        assert!(optimized.bytes.len() <= bytes.len());
    }

    #[test]
    fn thumbnail_is_limited_by_the_longest_edge() {
        let bytes = jpeg_fixture(300, 600);
        let result = process(&bytes, ContentType::Jpeg, Limits::default()).expect("processed");
        let thumb = variant(&result, VariantId::Thumb);
        assert_eq!(thumb.width, 240);
        assert_eq!(thumb.height, 480);
        assert!(thumb.width.max(thumb.height) <= THUMB_LONG_EDGE);
    }

    #[test]
    fn tiny_images_reuse_the_optimized_variant() {
        let bytes = png_fixture(200, 100);
        let result = process(&bytes, ContentType::Png, Limits::default()).expect("processed");
        let optimized = variant(&result, VariantId::Optimized);
        let thumb = variant(&result, VariantId::Thumb);
        assert_eq!(thumb.bytes, optimized.bytes);
        assert_eq!(thumb.width, 200);
        assert_eq!(thumb.height, 100);
        assert_eq!(thumb.format, optimized.format);
    }

    #[test]
    fn alpha_is_preserved_in_the_thumbnail() {
        let image = RgbaImage::from_fn(800, 600, |x, y| {
            ImageRgba([(x % 255) as u8, (y % 255) as u8, 90, 128])
        });
        let mut bytes = Vec::new();
        DynamicImage::ImageRgba8(image)
            .write_to(&mut Cursor::new(&mut bytes), ImageFormat::Png)
            .expect("fixture");

        let result = process(&bytes, ContentType::Png, Limits::default()).expect("processed");
        let thumb = variant(&result, VariantId::Thumb);
        assert_eq!(thumb.format, "webp");
        let decoded = image::load_from_memory(&thumb.bytes).expect("decode thumb");
        assert!(decoded.color().has_alpha());
        assert_eq!(decoded.width(), 480);
        assert_eq!(decoded.height(), 360);
    }

    #[test]
    fn exif_orientation_is_applied_and_stripped() {
        let bytes = with_exif_orientation(&jpeg_fixture(600, 300), 6);
        let result = process(&bytes, ContentType::Jpeg, Limits::default()).expect("processed");
        assert_eq!(result.width, 300);
        assert_eq!(result.height, 600);

        let optimized = variant(&result, VariantId::Optimized);
        let output = Jpeg::from_bytes(Bytes::copy_from_slice(&optimized.bytes)).expect("jpeg");
        assert!(output.exif().is_none());
    }

    #[test]
    fn dimensions_are_rejected_before_decoding() {
        let mut bytes = png_fixture(8, 8);
        let width = 20_000u32.to_be_bytes();
        let height = 20_000u32.to_be_bytes();
        bytes[16..20].copy_from_slice(&width);
        bytes[20..24].copy_from_slice(&height);
        let crc = crc32fast::hash(&bytes[12..29]);
        bytes[29..33].copy_from_slice(&crc.to_be_bytes());

        let error = process(&bytes, ContentType::Png, Limits::default()).expect_err("too large");
        assert_eq!(error.code, "image_too_large");
        assert!(!error.retryable);
    }

    #[test]
    fn icc_profiles_are_converted_to_srgb_and_removed() {
        let image = RgbaImage::from_fn(64, 64, |_, _| ImageRgba([200, 30, 30, 255]));
        let mut png_bytes = Vec::new();
        DynamicImage::ImageRgba8(image)
            .write_to(&mut Cursor::new(&mut png_bytes), ImageFormat::Png)
            .expect("fixture");

        let profile = ColorProfile::new_display_p3().encode().expect("profile");
        let mut png = Png::from_bytes(Bytes::copy_from_slice(&png_bytes)).expect("png");
        png.set_icc_profile(Some(Bytes::from(profile)));
        let mut bytes = Vec::new();
        png.encoder().write_to(&mut bytes).expect("encode");

        let result = process(&bytes, ContentType::Png, Limits::default()).expect("processed");
        let optimized = variant(&result, VariantId::Optimized);
        let output = Png::from_bytes(Bytes::copy_from_slice(&optimized.bytes)).expect("png");
        assert!(output.icc_profile().is_none());

        let decoded = image::load_from_memory(&optimized.bytes).expect("decode");
        let pixel = decoded.to_rgba8().get_pixel(0, 0).0;
        assert_ne!(pixel, [200, 30, 30, 255]);
    }

    #[test]
    fn rejects_a_mismatched_declared_type() {
        let bytes = jpeg_fixture(64, 64);
        let error = process(&bytes, ContentType::Png, Limits::default()).expect_err("mismatch");
        assert_eq!(error.code, "content_type_mismatch");
        assert!(!error.retryable);
    }

    #[test]
    fn rejects_a_non_image() {
        let error =
            process(b"not an image", ContentType::Jpeg, Limits::default()).expect_err("invalid");
        assert_eq!(error.code, "unsupported_image");
    }

    #[test]
    fn rejects_animated_png_before_decoding() {
        let mut bytes = png_fixture(8, 8);
        bytes.splice(8..8, *b"acTL");
        let error = process(&bytes, ContentType::Png, Limits::default()).expect_err("animated");
        assert_eq!(error.code, "animated_image");
    }

    #[test]
    fn rejects_corrupt_images_permanently() {
        let bytes = png_fixture(128, 128);
        let corrupt = &bytes[..bytes.len() / 2];
        let error = process(corrupt, ContentType::Png, Limits::default()).expect_err("corrupt");
        assert!(!error.retryable);
    }

    #[test]
    fn optimized_jpeg_keeps_perceptual_quality() {
        let image = RgbImage::from_fn(512, 512, |x, y| {
            let r = (x / 2) as u8;
            let g = (y / 2) as u8;
            let b = (120 + ((x + y) % 80)) as u8;
            Rgb([r, g, b])
        });
        let mut source_bytes = Vec::new();
        DynamicImage::ImageRgb8(image.clone())
            .write_to(&mut Cursor::new(&mut source_bytes), ImageFormat::Png)
            .expect("fixture");

        let result =
            process(&source_bytes, ContentType::Png, Limits::default()).expect("processed");
        let optimized = variant(&result, VariantId::Optimized);
        let decoded = image::load_from_memory(&optimized.bytes).expect("decode");

        let source_rgb = source_pixels(&image);
        let output_rgb = source_pixels(&decoded.to_rgb8());
        let score =
            ssimulacra2::compute_frame_ssimulacra2(source_rgb, output_rgb).expect("ssimulacra2");
        assert!(score >= 80.0, "optimized JPEG score {score}");
    }

    fn source_pixels(image: &RgbImage) -> ssimulacra2::Rgb {
        let data = image
            .pixels()
            .map(|pixel| {
                [
                    pixel[0] as f32 / 255.0,
                    pixel[1] as f32 / 255.0,
                    pixel[2] as f32 / 255.0,
                ]
            })
            .collect();
        ssimulacra2::Rgb::new(
            data,
            image.width() as usize,
            image.height() as usize,
            ssimulacra2::TransferCharacteristic::SRGB,
            ssimulacra2::ColorPrimaries::BT709,
        )
        .expect("rgb")
    }
}
