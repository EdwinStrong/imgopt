# OCR artifact and performance audit (2026-12)

Local audit of the phase-2 OCR Lambda artifact and runtime knobs. All numbers
come from the release build in Docker on the development machine, not from AWS
Lambda. The goal was to shrink the deployment package and find free-tier levers
without changing OCR quality.

## Artifact size

The Lambda ZIP contains `bootstrap`, ONNX Runtime, PDFium and one PP-OCRv6 model
set. The original phase-2 artifact was 89.6 MiB raw / 48.5 MiB ZIP.

| Entry | Before (bytes) | After (bytes) | Change |
|---|---:|---:|---:|
| `bootstrap` | 30,500,640 | 29,149,144 | AWS feature trim |
| `libonnxruntime.so.1` | 24,272,944 | 24,272,944 | already stripped by the wheel |
| `libonnxruntime_providers_shared.so` | 14,632 | 14,632 | - |
| `libpdfium.so` | 8,093,160 | 6,891,744 | `strip --strip-unneeded` |
| `pp-ocrv6_small_det.onnx` | 9,880,512 | 9,880,512 | - |
| `pp-ocrv6_small_rec.onnx` | 21,159,378 | 21,159,378 | - |
| `ppocrv6_dict.txt` | 74,947 | 74,947 | - |
| **Raw total** | **93,996,213** | **91,443,301** | **-2.43 MiB** |
| **ZIP** | **50,861,846** | **50,179,356** | **-0.65 MiB** |

The final ZIP is 47.9 MiB, about 2.1 MiB under the 50 MiB direct-Lambda limit.

### AWS SDK feature trim

`aws-config` now disables `credentials-process` and `sso`; `aws-sdk-s3`
disables `sigv4a`. The Lambda uses the execution role or environment
credentials, so neither provider is needed. `Cargo.lock` lost 302 lines of
SSO/OIDC, P-256 and `sha1` 0.10 dependencies, and `bootstrap` shrank by
1.35 MB. The build still uses `--locked`.

### PDFium strip

`strip --strip-unneeded` removes `.symtab` and debug sections from
`libpdfium.so`: 8,093,160 -> 6,891,744 bytes, about 0.25 MiB in the ZIP.
PDF routing and rendering still passed the full Floci E2E after the strip.

### ONNX Runtime

The manylinux wheel ships `libonnxruntime.so.1.28.0` already stripped;
`strip --strip-unneeded` only removed 256 bytes. There is no size gain there.

## ZIP compression and extraction

Measured with `zipfile.extractall` on 2 vCPU / 3 GB, five runs per variant:

| Variant | ZIP | Raw | Median extract |
|---|---:|---:|---:|
| deflate 1 | 51.13 MiB | 89.64 MiB | 1,463 ms |
| deflate 6 | 48.64 MiB | 89.64 MiB | 1,505 ms |
| deflate 9 | 48.51 MiB | 89.64 MiB | 1,296 ms |
| stored | 89.64 MiB | 89.64 MiB | 831 ms |
| deflate 9, stripped PDFium | 48.26 MiB | 88.50 MiB | 1,274 ms |
| stored, stripped PDFium | 88.50 MiB | 88.50 MiB | 848 ms |

Stored removes ~450 ms of decompression but roughly doubles the artifact and
would force the S3 code path. The 170 ms difference between levels 1 and 9 is
noise; level 9 keeps the smallest artifact. The final package uses deflate 9.

## Model and detector knobs

BOE page 10 at 300 DPI, 2 threads:

| Setting | Run 1 | Run 2 | Confidence |
|---|---:|---:|---:|
| small, detector 960 | 7.3 s | 7.1 s | 0.9935 |
| small, detector 736 | 6.3 s | 8.2 s | - |
| small, detector 640 | 7.7 s | 7.5 s | 0.9942 |
| small, detector 1280 | 8.8 s | 7.2 s | - |
| tiny, detector 960 | 2.2 s | 2.1 s | 0.9812 |

Detector 640 is not faster and its text is 88 characters shorter: it drops the
line "política. Su creación y el ejercicio..." from Article 6. Detector changes
are rejected. `tiny` is ~3.4x faster but loses 1.2 percentage points of
confidence; it remains an opt-in preset.

## DPI

BOE single A4 pages showed no latency difference between 200 and 300 DPI
because detection input is normalized. A double-page Quixote scan is different:

| DPI | Run 1 | Run 2 | Render | OCR |
|---|---:|---:|---:|---:|
| 300 | 36.8 s | 33.8 s | 2.7-3.1 s | 29.7-32.2 s |
| 200 | 29.3 s | 29.1 s | 1.8-1.9 s | 26.1-26.2 s |

200 DPI saves ~15% on the double-page scan, but the text is not identical
(page similarity 0.972 / 0.997 / 0.990). The default stays at 300 DPI; an
adaptive render cap for double-page scans is a future option.

## Cold start

Floci cold start is about 1 s for a text-layer PDF. The first OCR page adds
about 2.5 s of model load. ZIP extraction is ~1.3 s of that local time. These
are container numbers; AWS Lambda init and SnapStart were not measured.

## Cost envelope

Lambda always-free is 1M requests + 400,000 GB-seconds shared with the image
worker. At 3.008 GB:

| Scenario | GB-s per job | Jobs inside 400,000 GB-s |
|---|---:|---:|
| Text-layer PDF, 1 page | ~0.09 | request-bound (~1M) |
| 1 OCR page at 7.56 s | ~22.7 | ~17,600 |
| 20-page scan at 7.56 s/page | ~455 | ~880 |
| 20-page scan at 10.4 s/page | ~625 | ~640 |

Beyond the free tier, x86 is $0.0000166667/GB-s and ARM
$0.0000133334/GB-s, about $0.00038 and $0.00030 per scanned page. Requests,
SQS (1M) and CloudFront (1 TB + 10M) have separate allowances. DynamoDB
on-demand, S3 storage and data transfer do not.

Levers that do not hurt quality:

- Validate format, size and page count before OCR so invalid jobs never load
  models.
- Keep the 20-page cap; it bounds each job to ~455-625 GB-s.
- Fail permanent errors on the first receive and cap retries at three.
- Set reserved concurrency in production as a hard cost cap.
- Keep 7-day log retention and short artifact TTL.
- Text-layer PDFs bypass models entirely.

## Rejected or deferred levers

- Stored ZIP: faster to extract but 88.5 MiB and over the direct limit.
- Detector 640/736/1280: no reliable speed win; 640 loses a text line.
- 200 DPI by default: ~15% faster only on double-page scans, changes text.
- `tiny` by default: 3.4x faster but visibly weaker (0.981 vs 0.993).
- SnapStart: container images only and not free-tier; OCR still takes seconds
  per page.
- `liteparse` EXR/`image` default formats: the dependency hardcodes
  `image/default-formats`; an unstripped build shows a large EXR table. Cutting
  it needs a vendored/patched `liteparse` and is the next size lever.
- ARM64: ONNX Runtime and PDFium publish arm64 builds. It lowers the GB-s price
  by 20% beyond the free tier but needs a separate build and benchmark.
