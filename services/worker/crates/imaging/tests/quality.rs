use std::io::Cursor;

use avif_decode::{Decoder as AvifDecoder, Image as AvifImage};
use image::codecs::jpeg::JpegEncoder;
use image::imageops::FilterType;
use image::{DynamicImage, Rgb, RgbImage};
use imgopt_domain::{ContentType, Limits, VariantId};
use imgopt_imaging::{ProcessedImage, ProcessedVariant, process};

/// A deterministic photo-like fixture: smooth gradients, low-frequency
/// texture and a saturated region. It is intentionally not a flat image,
/// which would make JPEG and AVIF look artificially perfect.
fn fixture() -> RgbImage {
    RgbImage::from_fn(1200, 900, |x, y| {
        let r = (x * 255 / 1200) as u8;
        let g = (y * 255 / 900) as u8;
        let texture = (((x / 8) as i32 - (y / 8) as i32).rem_euclid(7) * 6) as u8;
        let sun = if (x as i32 - 900).pow(2) + (y as i32 - 220).pow(2) < 90 * 90 {
            70
        } else {
            0
        };
        Rgb([
            r.saturating_add(texture),
            g.saturating_add(texture),
            90 + sun,
        ])
    })
}

/// Encodes the fixture as a high-quality JPEG, the realistic input for an
/// optimization service. The quality test measures against the decoded sent
/// image, not against an unattainable ideal.
fn jpeg_source(image: &RgbImage) -> Vec<u8> {
    let mut bytes = Vec::new();
    JpegEncoder::new_with_quality(&mut Cursor::new(&mut bytes), 95)
        .encode_image(&DynamicImage::ImageRgb8(image.clone()))
        .expect("jpeg");
    bytes
}

fn variant(result: &ProcessedImage, id: VariantId) -> &ProcessedVariant {
    result
        .variants
        .iter()
        .find(|variant| variant.id == id)
        .expect("variant")
}

fn decode_avif(bytes: &[u8]) -> RgbImage {
    let decoded = AvifDecoder::from_avif(bytes)
        .and_then(|decoder| decoder.to_image())
        .expect("avif decode");
    match decoded {
        AvifImage::Rgb8(image) => {
            RgbImage::from_fn(image.width() as u32, image.height() as u32, |x, y| {
                let pixel = image.buf()[(y * image.width() as u32 + x) as usize];
                Rgb([pixel.r, pixel.g, pixel.b])
            })
        }
        AvifImage::Rgba8(image) => {
            RgbImage::from_fn(image.width() as u32, image.height() as u32, |x, y| {
                let pixel = image.buf()[(y * image.width() as u32 + x) as usize];
                Rgb([pixel.r, pixel.g, pixel.b])
            })
        }
        // ravif defaults to 10-bit encoding, so the decoder returns 16-bit
        // planes that the worker downshifts to 8 bit.
        AvifImage::Rgb16(image) => {
            RgbImage::from_fn(image.width() as u32, image.height() as u32, |x, y| {
                let pixel = image.buf()[(y * image.width() as u32 + x) as usize];
                Rgb([
                    (pixel.r >> 8) as u8,
                    (pixel.g >> 8) as u8,
                    (pixel.b >> 8) as u8,
                ])
            })
        }
        AvifImage::Rgba16(image) => {
            RgbImage::from_fn(image.width() as u32, image.height() as u32, |x, y| {
                let pixel = image.buf()[(y * image.width() as u32 + x) as usize];
                Rgb([
                    (pixel.r >> 8) as u8,
                    (pixel.g >> 8) as u8,
                    (pixel.b >> 8) as u8,
                ])
            })
        }
        _ => panic!("unexpected AVIF pixel format"),
    }
}

fn ssimulacra2_image(image: &RgbImage) -> ssimulacra2::Rgb {
    let pixels = image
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
        pixels,
        image.width() as usize,
        image.height() as usize,
        ssimulacra2::TransferCharacteristic::SRGB,
        ssimulacra2::ColorPrimaries::BT709,
    )
    .expect("rgb")
}

fn score(source: &RgbImage, output: &RgbImage) -> f64 {
    ssimulacra2::compute_frame_ssimulacra2(ssimulacra2_image(source), ssimulacra2_image(output))
        .expect("ssimulacra2")
}

#[test]
fn variants_stay_within_the_quality_and_size_envelope() {
    let source_bytes = jpeg_source(&fixture());
    let reference = image::load_from_memory(&source_bytes)
        .expect("source decode")
        .to_rgb8();
    let result = process(&source_bytes, ContentType::Jpeg, Limits::default()).expect("process");

    let optimized = variant(&result, VariantId::Optimized);
    let avif = variant(&result, VariantId::Avif);
    let thumb = variant(&result, VariantId::Thumb);

    let optimized_image = image::load_from_memory(&optimized.bytes)
        .expect("optimized decode")
        .to_rgb8();
    let avif_image = decode_avif(&avif.bytes);
    let thumb_image = image::load_from_memory(&thumb.bytes)
        .expect("thumb decode")
        .to_rgb8();

    let optimized_score = score(&reference, &optimized_image);
    let avif_score = score(&reference, &avif_image);
    let reference_thumb = DynamicImage::ImageRgb8(reference.clone())
        .resize_exact(480, 360, FilterType::Lanczos3)
        .to_rgb8();
    let thumb_score = score(&reference_thumb, &thumb_image);

    println!(
        "source={} optimized={} avif={} thumb={} scores optimized={optimized_score:.2} \
         avif={avif_score:.2} thumb={thumb_score:.2}",
        source_bytes.len(),
        optimized.bytes.len(),
        avif.bytes.len(),
        thumb.bytes.len(),
    );

    assert!(
        optimized.bytes.len() <= source_bytes.len(),
        "optimized {} vs source {}",
        optimized.bytes.len(),
        source_bytes.len()
    );
    assert!(
        avif.bytes.len() < optimized.bytes.len(),
        "avif {} vs optimized {}",
        avif.bytes.len(),
        optimized.bytes.len()
    );
    assert!(
        thumb.bytes.len() < optimized.bytes.len(),
        "thumb {} vs optimized {}",
        thumb.bytes.len(),
        optimized.bytes.len()
    );

    assert!(optimized_score >= 80.0, "optimized score {optimized_score}");
    assert!(avif_score >= 78.0, "avif score {avif_score}");
    assert!(thumb_score >= 70.0, "thumb score {thumb_score}");
    assert_eq!(thumb.width, 480);
    assert_eq!(thumb.height, 360);
    assert_eq!((avif_image.width(), avif_image.height()), (1200, 900));
}
