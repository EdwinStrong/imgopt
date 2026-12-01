# Image quality and size envelope

- Status: Accepted (M1 tuning baseline)
- Date: 2026-12-01

## What "good" means

This project measures perceptual quality with
[SSIMULACRA2](https://github.com/cloudinary/ssimulacra2) instead of byte-exact
golden files. Scores are reported on its usual 0-100 scale:

| Score | Interpretation |
| --- | --- |
| ≥ 90 | visually lossless |
| ≥ 80 | excellent |
| ≥ 70 | good |
| ≥ 50 | poor |
| < 50 | unusable for photos |

The metric is a regression guard, not a substitute for human review. A change
that raises the score is only accepted if the size envelope also holds.

## Invariants

- `optimized` is never larger than the uploaded file.
- Every variant is generated from the orientation-corrected, sRGB image.
- Metadata (EXIF, GPS, ICC) is never copied to any output.
- The thumbnail's longest edge is at most 480 px.
- Alpha is preserved in both full-size variants and the thumbnail.

## Encoder settings (M1)

| Variant | Encoder | Settings |
| --- | --- | --- |
| `optimized` JPEG | `jpeg-encoder` | quality ladder 82 → 74 → 66, progressive, optimized Huffman |
| `optimized` PNG | `oxipng` | preset 2 over the decoded pixels |
| `optimized` WebP | `image-webp` | lossless |
| `optimized` AVIF input | `ravif` | quality 78, speed 7 |
| `avif` | `ravif` | quality 75, speed 7, 10-bit output |
| `thumb` JPEG | `jpeg-encoder` | quality 80, 480 px longest edge |
| `thumb` WebP | `image-webp` | lossless when the source has alpha |

`ravif` defaults to 10-bit (`BitDepth::Auto` = `Ten`), which improves quality
per byte even for 8-bit inputs. The worker downshifts 16-bit decoder output to
8 bit with `>> 8` when an AVIF is uploaded again. The AVIF color description is
sRGB (BT.709 primaries), and no ICC profile is embedded.

## Measured envelope

The integration test uses a deterministic 1200×900 photo-like fixture:
gradients, low-frequency texture and a saturated region, encoded as JPEG q95.
It is deliberately not a flat image, because flat images make lossy codecs look
artificially perfect.

Measured on 2026-12-01 with the test fixture:

| Variant | Bytes | % of source | SSIMULACRA2 |
| --- | ---: | ---: | ---: |
| source (JPEG q95) | 134,187 | 100 % | reference |
| `optimized` (JPEG q82) | 45,909 | 34.2 % | 86.23 |
| `avif` (q75, speed 7) | 18,197 | 13.6 % | 80.60 |
| `thumb` (JPEG q80, 480×360) | 30,205 | 22.5 % | 83.50* |

\* The thumbnail is scored against a Lanczos3 downscale of the decoded source,
not against the full-size source.

Regression floors in `crates/imaging/tests/quality.rs` are:

- `optimized` ≥ 80.0
- `avif` ≥ 78.0
- `thumb` ≥ 70.0
- `optimized ≤ source`, `avif < optimized`, `thumb < optimized`

The floors leave roughly two SSIMULACRA2 points of headroom on this fixture.
They are intentionally not tuned to the exact scores, so normal encoder updates
do not cause false failures.

## Tuning notes

- The AVIF variant started at quality 60: 15,247 bytes and SSIMULACRA2 73.30.
  Raising it to 75 costs 19 % more bytes but gains 7.3 points (80.60), which is
  the best knee on the measured curve. Quality 70 was 17,613 bytes / 78.58.
- Quality 80 on this synthetic fixture showed a metric cliff (81.33 at q79 to
  63.94 at q80) while the mean absolute pixel error barely changed. That looks
  like an encoder or measurement artifact on this content, so values above 79
  are not used as evidence and the pipeline stays at 75/78.
- Speed 6, 7 and 8 produced identical bytes at quality 70 for this fixture.
  Speed 7 is kept as the fastest point that still matches the quality of the
  slower presets on this content; real-photo checks may revisit it.
- AVIF input is re-encoded at quality 78, above the q75 variant, so
  `optimized` remains the highest-quality full-size output.
- JPEG output is progressive with optimized Huffman tables. The quality ladder
  stops at the first rung smaller than the uploaded file, so the invariant holds
  even for already-compressed inputs.

## How to run

From `services/worker`, with the GNU toolchain and NASM available on Windows:

```powershell
cargo +stable-x86_64-pc-windows-gnu test -p imgopt-imaging --test quality -- --nocapture
```

On Linux/macOS:

```bash
cargo test -p imgopt-imaging --test quality -- --nocapture
```

The test prints the measured sizes and scores even when it passes, so a CI log
keeps the evidence. The full pipeline benchmark is:

```bash
cargo bench -p imgopt-imaging --bench pipeline
```

## Limitations and next steps

- One synthetic fixture is a regression guard, not a corpus. A license-clean
  set of real photos with percentile thresholds is the next quality milestone.
- The 12 MP Lambda budget still needs a measured cold/warm run at 3008 MB.
- `jpegli` is not part of M1; it is evaluated after the real-photo corpus exists.
