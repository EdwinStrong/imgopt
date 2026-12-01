use std::hint::black_box;
use std::io::Cursor;

use criterion::{Criterion, Throughput, criterion_group, criterion_main};
use image::{DynamicImage, ImageFormat, Rgb, RgbImage};
use imgopt_domain::{ContentType, Limits};
use imgopt_imaging::process;

fn png_fixture(width: u32, height: u32) -> Vec<u8> {
    let image = RgbImage::from_fn(width, height, |x, y| {
        let r = (x * 255 / width.max(1)) as u8;
        let g = (y * 255 / height.max(1)) as u8;
        let b = (120 + ((x + y) % 96)) as u8;
        Rgb([r, g, b])
    });
    let mut bytes = Vec::new();
    DynamicImage::ImageRgb8(image)
        .write_to(&mut Cursor::new(&mut bytes), ImageFormat::Png)
        .expect("fixture");
    bytes
}

fn pipeline(criterion: &mut Criterion) {
    let bytes = png_fixture(1024, 768);
    let mut group = criterion.benchmark_group("image_pipeline");
    group.sample_size(10);
    group.throughput(Throughput::Bytes(bytes.len() as u64));
    group.bench_function("png_1024x768", |bencher| {
        bencher.iter(|| {
            process(black_box(&bytes), ContentType::Png, Limits::default()).expect("process")
        });
    });
    group.finish();
}

criterion_group!(benches, pipeline);
criterion_main!(benches);
