use std::io::Cursor;

use avif_decode::{Decoder as AvifDecoder, Image as AvifImage};
use fast_image_resize::images::Image as ResizeImage;
use fast_image_resize::{FilterType, PixelType, ResizeAlg, ResizeOptions, Resizer};
use image::{
    DynamicImage, GenericImageView, GrayImage, ImageFormat, ImageReader, RgbImage, RgbaImage,
};
use imgopt_domain::{ContentType, Limits, VariantId, WorkerError};
use imgref::Img;
use rayon::prelude::*;
use rgb::{FromSlice, Gray, Rgb, Rgba};

#[derive(Debug, Clone)]
pub struct ProcessedVariant {
    pub id: VariantId,
    pub format: String,
    pub label: String,
    pub bytes: Vec<u8>,
    pub width: u32,
    pub height: u32,
}

#[derive(Debug, Clone)]
pub struct ProcessedImage {
    pub width: u32,
    pub height: u32,
    pub variants: Vec<ProcessedVariant>,
}

/// Decodes, validates, applies EXIF orientation and generates the v1 variants.
pub fn process(
    bytes: &[u8],
    declared: ContentType,
    limits: Limits,
) -> Result<ProcessedImage, WorkerError> {
    limits.validate_bytes(bytes.len())?;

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

    let image = decode(bytes, declared)?;
    let image = apply_orientation(image, read_orientation(bytes));
    let (width, height) = image.dimensions();
    limits.validate_dimensions(width, height)?;

    let variants = [VariantId::Optimized, VariantId::Avif, VariantId::Thumb]
        .par_iter()
        .map(|variant| encode_variant(&image, declared, *variant))
        .collect::<Result<Vec<_>, _>>()?;

    Ok(ProcessedImage {
        width,
        height,
        variants,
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

fn decode(bytes: &[u8], content_type: ContentType) -> Result<DynamicImage, WorkerError> {
    if content_type == ContentType::Avif {
        return decode_avif(bytes);
    }

    let reader = ImageReader::new(Cursor::new(bytes))
        .with_guessed_format()
        .map_err(|error| WorkerError::permanent("invalid_image", error.to_string()))?;

    let expected = match content_type {
        ContentType::Jpeg => ImageFormat::Jpeg,
        ContentType::Png => ImageFormat::Png,
        ContentType::Webp => ImageFormat::WebP,
        ContentType::Avif => unreachable!(),
    };
    if reader.format() != Some(expected) {
        return Err(WorkerError::permanent(
            "content_type_mismatch",
            "The file content does not match the declared image type.",
        ));
    }

    reader
        .decode()
        .map_err(|error| WorkerError::permanent("invalid_image", error.to_string()))
}

fn decode_avif(bytes: &[u8]) -> Result<DynamicImage, WorkerError> {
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

fn encode_variant(
    image: &DynamicImage,
    source: ContentType,
    variant: VariantId,
) -> Result<ProcessedVariant, WorkerError> {
    match variant {
        VariantId::Optimized => {
            let (bytes, format, label) = match source {
                ContentType::Jpeg => (encode_jpeg(image, 82)?, "jpeg", "JPEG optimized"),
                ContentType::Png => (encode_png(image)?, "png", "PNG optimized"),
                ContentType::Webp => (encode_webp(image)?, "webp", "WebP optimized"),
                ContentType::Avif => (encode_avif(image, 70.0, 7)?, "avif", "AVIF optimized"),
            };
            Ok(ProcessedVariant {
                id: variant,
                format: format.to_string(),
                label: label.to_string(),
                bytes,
                width: image.width(),
                height: image.height(),
            })
        }
        VariantId::Avif => Ok(ProcessedVariant {
            id: variant,
            format: "avif".to_string(),
            label: "AVIF".to_string(),
            bytes: encode_avif(image, 60.0, 7)?,
            width: image.width(),
            height: image.height(),
        }),
        VariantId::Thumb => {
            let thumbnail = resize_width(image, 480)?;
            let has_alpha = image.color().has_alpha();
            let (bytes, format, label) = if has_alpha {
                (encode_webp(&thumbnail)?, "webp", "480 px thumbnail")
            } else {
                (encode_jpeg(&thumbnail, 80)?, "jpeg", "480 px thumbnail")
            };
            Ok(ProcessedVariant {
                id: variant,
                format: format.to_string(),
                label: label.to_string(),
                bytes,
                width: thumbnail.width(),
                height: thumbnail.height(),
            })
        }
        VariantId::Webp => Err(WorkerError::permanent(
            "variant_disabled",
            "Lossy WebP is not enabled in v1.",
        )),
    }
}

fn encode_jpeg(image: &DynamicImage, quality: u8) -> Result<Vec<u8>, WorkerError> {
    let rgb = image.to_rgb8();
    let mut output = Vec::new();
    jpeg_encoder::Encoder::new(&mut output, quality)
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

fn resize_width(image: &DynamicImage, target_width: u32) -> Result<DynamicImage, WorkerError> {
    if image.width() <= target_width {
        return Ok(image.clone());
    }
    let ratio = target_width as f64 / image.width() as f64;
    let target_height = ((image.height() as f64 * ratio).round() as u32).max(1);

    let source = image.to_rgba8();
    let mut destination = ResizeImage::new(target_width, target_height, PixelType::U8x4);
    let options = ResizeOptions::new().resize_alg(ResizeAlg::Convolution(FilterType::Lanczos3));

    Resizer::new()
        .resize(&source, &mut destination, &options)
        .map_err(|error| WorkerError::permanent("resize_failed", error.to_string()))?;

    let buffer = destination.buffer().to_vec();
    RgbaImage::from_raw(target_width, target_height, buffer)
        .map(DynamicImage::ImageRgba8)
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
    use image::Rgb;

    fn jpeg_fixture() -> Vec<u8> {
        let image = RgbImage::from_fn(800, 600, |x, y| {
            Rgb([(x % 255) as u8, (y % 255) as u8, 120])
        });
        encode_jpeg(&DynamicImage::ImageRgb8(image), 90).expect("fixture")
    }

    #[test]
    fn generates_the_three_v1_variants() {
        let bytes = jpeg_fixture();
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
        let thumb = result
            .variants
            .iter()
            .find(|variant| variant.id == VariantId::Thumb)
            .expect("thumb");
        assert_eq!(thumb.width, 480);
        assert_eq!(thumb.format, "jpeg");
    }

    #[test]
    fn rejects_a_mismatched_declared_type() {
        let bytes = jpeg_fixture();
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
}
