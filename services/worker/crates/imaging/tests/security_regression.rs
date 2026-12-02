use imgopt_domain::{ContentType, Limits, VariantId};
use imgopt_imaging::process;

fn contains(haystack: &[u8], needle: &[u8]) -> bool {
    !needle.is_empty()
        && haystack
            .windows(needle.len())
            .any(|window| window == needle)
}

fn optimized_bytes(bytes: &[u8], content_type: ContentType) -> Vec<u8> {
    let processed =
        process(bytes, content_type, Limits::default()).expect("fixture should process");
    processed
        .variants
        .iter()
        .find(|variant| variant.id == VariantId::Optimized)
        .expect("optimized variant")
        .bytes
        .clone()
}

#[test]
fn avif_input_is_rejected_without_panicking() {
    let bytes = &include_bytes!("fixtures/avif-099.avif")[..];
    let result = std::panic::catch_unwind(|| process(bytes, ContentType::Avif, Limits::default()));
    match result {
        Ok(Ok(_)) => panic!("AVIF input should be rejected"),
        Ok(Err(error)) => assert_eq!(error.code, "unsupported_image"),
        Err(_) => panic!("AVIF input panicked instead of returning unsupported_image"),
    }
}

#[test]
fn jpeg_metadata_is_removed_from_optimized() {
    let fixtures: [(&str, &[u8]); 3] = [
        ("com", &include_bytes!("fixtures/jpg-com.jpg")[..]),
        ("xmp", &include_bytes!("fixtures/jpg-small-xmp.jpg")[..]),
        ("iptc", &include_bytes!("fixtures/jpg-iptc.jpg")[..]),
    ];
    let markers: [&[u8]; 2] = [
        &b"SECRET-METADATA-GPS-12.34,56.78"[..],
        &b"SECRET-XMP-GPS-12.34,56.78"[..],
    ];

    for (name, bytes) in fixtures {
        assert!(
            markers.iter().any(|marker| contains(bytes, marker)),
            "{name}: fixture no longer contains its metadata marker"
        );
        let optimized = optimized_bytes(bytes, ContentType::Jpeg);
        assert!(
            !markers.iter().any(|marker| contains(&optimized, marker)),
            "{name}: optimized variant still contains metadata"
        );
    }
}
