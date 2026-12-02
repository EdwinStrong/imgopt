# Local OCR pipeline (phase 1)

Status: **core and CLI implemented, not wired to the API/UI/Lambda yet.**
Date: 2026-12-02

## Scope

This phase turns the phase-0 engine spike into the product core:

- Rust domain types and the public JSON/Markdown schema.
- PDF routing between the text layer and OCR, page by page.
- PDF rendering at a bounded 300 DPI through PDFium (`liteparse`).
- Local PP-OCRv6 recognition through `oar-ocr`.
- A CLI that processes one PDF, PNG or JPEG end to end.

The API, queue, DynamoDB, Turnstile, Lambda handler and UI remain phase 2/3
work. The existing image pipeline and image worker are untouched.

## Crates

| Crate | Responsibility |
|---|---|
| `imgopt-ocr-domain` | Schema, limits, validation, Markdown rendering, error codes. No I/O. |
| `imgopt-ocr` | Ports, `liteparse` PDF adapter, `oar-ocr` backend, orchestration. |
| `imgopt-ocr-cli` | `imgopt-ocr` binary: input file to JSON/Markdown. |

The pipeline is generic over `PdfEngine` and `OcrBackend`, so component tests
run the routing and assembly logic with fakes. The production adapters are
`LiteparsePdf` and `OarOcr`.

## Pipeline

```text
bytes
  -> limits: 25 MiB, magic PDF/PNG/JPEG
  -> PDF: is_complex(max_pages + 1)
       -> <= 20 pages?
       -> text pages: parse(target_pages), page Markdown
       -> OCR pages: screenshot(page, 300 DPI) -> PNG -> RGB -> PP-OCRv6
  -> assemble OcrDocument (JSON + whole-document Markdown)
```

For PNG/JPEG the bytes are decoded with `image` limits, EXIF orientation is
applied, and the image is recognized as page 1 without PDF work.

### Routing

`liteparse::is_complex` flags a page for OCR when the text layer is missing,
sparse, garbled, vector-only, an invisible OCR layer, or dominated by embedded
images. The pipeline follows that verdict.

Known trade-off: a born-digital page with a large figure is sent to OCR as a
whole page, so its native text layer is not merged with OCR output. Phase 2 can
add per-region merging or a "substantial text layer wins" override. The current
behavior is deterministic and matches the engine's own routing tests.

### Limits

| Limit | Value | Where enforced |
|---|---:|---|
| Upload size | 25 MiB | before any decoder |
| PDF pages | 20 | router asks for 21, rejects the extra page |
| PDF DPI | 300 | CLI default and `with_dpi` validation |
| Input/rendered pixels | 80 MP | image decode limits, rendered dimensions before PNG decode |
| Formats | PDF, PNG, JPEG | magic bytes, not the file extension |

An A4 page at 300 DPI renders to 2480 x 3508. A double-page Quixote scan
renders to 5756 x 8347 (48 MP), which still fits the 80 MP image bound.

## Output schema

`OcrDocument` is the product contract:

```json
{
  "schema_version": "1",
  "source": {
    "filename": "doc.pdf",
    "content_type": "application/pdf",
    "bytes": 1301172,
    "pages": 4,
    "dpi": 300
  },
  "pages": [
    {
      "number": 1,
      "route": "text_layer",
      "text": "...",
      "markdown": "..."
    },
    {
      "number": 2,
      "route": "ocr",
      "text": "...",
      "markdown": "...",
      "confidence": 0.98,
      "width": 2480,
      "height": 3508
    }
  ],
  "markdown": "# ..."
}
```

Rules:

- `route` is `text_layer` or `ocr`.
- `confidence`, `width` and `height` are omitted for text-layer pages.
- `source.dpi` is omitted for images.
- Multi-page Markdown gets one `## Page N` heading per page, including blanks.
- OCR lines become Markdown paragraphs (blank line between lines) so line
  structure is not collapsed. True paragraph reconstruction is future work.

## CLI

```bash
imgopt-ocr \
  --input doc.pdf \
  --out result.json \
  --markdown result.md \
  --models .local/ocr-models \
  --size small \
  --threads 2 \
  --dpi 300
```

The models directory defaults to `$OAR_HOME`, then `./models`. Model files are
never downloaded at runtime; a missing artifact fails with the path in the
message. Text-only PDFs do not load the OCR model at all, so they work even when
the models directory is absent.

Presets:

- `small` (default): best quality on clean prose and degraded scans.
- `tiny`: about 3.5x faster and half the artifact size; visibly weaker on old
  scan headers.
- `medium` is not exposed: phase 0 measured no CER gain over small and 4.6x
  slower inference.

## Build and test

The native dependencies are Linux x86_64: PDFium and the manylinux_2_28 ONNX
Runtime shared library. Use Docker for Rust builds on Windows.

### Development image

```bash
docker build -f docker/local/ocr-build/Dockerfile -t imgopt-ocr-build .
```

CI uses the same pinned native libraries through
`scripts/ocr/setup-native-libs.sh`; the worker job exports its `KEY=VALUE`
output into `$GITHUB_ENV` before clippy and tests.

Unit and component tests (no corpus, no models):

```bash
docker run --rm \
  -v "$PWD/services/worker:/src/services/worker" \
  -v imgopt-ocr-target:/src/services/worker/target \
  -v imgopt-ocr-registry:/usr/local/cargo/registry \
  --entrypoint sh imgopt-ocr-build -c \
  "mkdir -p target/debug/examples target/debug/build/examples target/debug/build/deps; \
   cargo test -p imgopt-ocr-domain -p imgopt-ocr"
```

Integration tests with the local corpus:

```bash
docker run --rm \
  -v "$PWD/services/worker:/src/services/worker" \
  -v "$PWD/.local/ocr-corpus:/corpus:ro" \
  -v imgopt-ocr-target:/src/services/worker/target \
  -v imgopt-ocr-registry:/usr/local/cargo/registry \
  -e IMGOPT_OCR_CORPUS=/corpus \
  --entrypoint sh imgopt-ocr-build -c \
  "mkdir -p target/debug/examples target/debug/build/examples target/debug/build/deps; \
   cargo test -p imgopt-ocr --test liteparse -- --ignored"
```

Real model test (tiny, one BOE page):

```bash
docker run --rm \
  -v "$PWD/services/worker:/src/services/worker" \
  -v "$PWD/.local/ocr-corpus:/corpus:ro" \
  -v "$PWD/.local/ocr-models:/models:ro" \
  -v imgopt-ocr-target:/src/services/worker/target \
  -v imgopt-ocr-registry:/usr/local/cargo/registry \
  -e IMGOPT_OCR_CORPUS=/corpus -e IMGOPT_OCR_MODELS=/models \
  --entrypoint sh imgopt-ocr-build -c \
  "mkdir -p target/debug/examples target/debug/build/examples target/debug/build/deps; \
   cargo test -p imgopt-ocr --test liteparse -- --ignored tiny_model --nocapture"
```

20-page performance test (release, small model):

```bash
docker run --rm \
  -v "$PWD/services/worker:/src/services/worker" \
  -v "$PWD/.local/ocr-corpus/prepared/boe20:/images:ro" \
  -v "$PWD/.local/ocr-models:/models:ro" \
  -v imgopt-ocr-target:/src/services/worker/target \
  -v imgopt-ocr-registry:/usr/local/cargo/registry \
  -e IMGOPT_OCR_MODELS=/models -e IMGOPT_OCR_IMAGES=/images \
  -e IMGOPT_OCR_MODEL_SIZE=small \
  --entrypoint sh imgopt-ocr-build -c \
  "mkdir -p target/release/examples target/release/build/examples target/release/build/deps; \
   cargo test --release -p imgopt-ocr --test performance -- --ignored --nocapture"
```

The names `imgopt-ocr-target` and `imgopt-ocr-registry` are named volumes. They
cache Cargo output and the registry between runs.

### AL2023 build and artifact

`docker/ocr/Dockerfile` builds the CLI inside Amazon Linux 2023. That is the
clean fix for the phase-0 `hypot`/`hypotf` shim: the binary targets glibc 2.34
directly instead of inheriting 2.35 from Debian bookworm.

```bash
docker build -f docker/ocr/Dockerfile -t imgopt-ocr-runtime .
```

The final image contains `imgopt-ocr`, `libonnxruntime.so.1.28.0`,
`libonnxruntime_providers_shared.so` and `libpdfium.so` in `/opt/ocr`. Models
are mounted at `/opt/ocr/models` or passed with `--models`.

Verified on the built image:

| Check | Result |
|---|---|
| Maximum binary symbol | `GLIBC_2.34` (no `hypot` shim) |
| OCR, 3 Quixote pages, tiny | 13.7 s (render 3.8 s, OCR 8.5 s) |
| Text-only BOE page | 42 ms |
| Artifact, tiny | 54.3 MiB raw / 24.6 MiB ZIP |
| Artifact, small | 78.0 MiB raw / 44.0 MiB ZIP |

Small is still under the 50 MiB direct-Lambda limit, but the margin is small;
keep the S3 artifact path as the fallback once the Lambda handler and its
dependencies are added.

To build the deployable ZIP:

```bash
docker create --name imgopt-ocr-runtime imgopt-ocr-runtime
mkdir -p artifact
docker cp imgopt-ocr-runtime:/opt/ocr/imgopt-ocr artifact/
docker cp imgopt-ocr-runtime:/opt/ocr/libonnxruntime.so.1.28.0 artifact/
docker cp imgopt-ocr-runtime:/opt/ocr/libonnxruntime_providers_shared.so artifact/
docker cp imgopt-ocr-runtime:/opt/ocr/libpdfium.so artifact/
docker rm imgopt-ocr-runtime
python scripts/ocr/package_artifact.py \
  --binary ./artifact/imgopt-ocr \
  --libs ./artifact \
  --models .local/ocr-models \
  --size small
```

Copy the files individually, not `/opt/ocr`: the container has a
`libonnxruntime.so.1` symlink that Windows `docker cp` cannot always create.
`package_artifact.py` recreates that symlink entry in the ZIP.

The script prints raw and ZIP sizes and warns when the 50 MiB direct-Lambda
limit is crossed. Medium is not packaged.

## Test coverage

| Layer | Tests |
|---|---|
| Unit (`imgopt-ocr-domain`) | magic bytes, limits, Markdown, non-finite confidence, JSON field contract |
| Unit (`imgopt-ocr`) | model names, runtime config, confidence weighting, EXIF orientation |
| Component (`ocr/tests/pipeline.rs`) | text-only skips OCR, scanned uses OCR in order, mixed order, 21-page rejection, 25 MiB rejection, unsupported type, PNG dimensions, OCR failure page number, DPI cap |
| Integration (`ocr/tests/liteparse.rs`) | BOE text routing + 300 DPI render, Quixote scanned routing, mixed PDF, text-only pipeline, real tiny-model OCR |
| Performance (`ocr/tests/performance.rs`) | 20-page release envelope, 15-minute budget |

## Phase 1 measurements

Release build, 20 BOE pages already rendered at 300 DPI, `small`, 2 threads,
local Docker (not Lambda):

| Stage | Measurement |
|---|---:|
| Model load (`warm_up`) | 1.28 s |
| OCR, 20 pages | 151.2 s |
| OCR per page | 7.56 s |
| Budget | 900 s |

The phase-0 run measured 118.3 s for the same 20-page slice; the phase-1 number
includes PNG decode through the `image` crate and model load, and the local
Docker CPU allocation varies between runs. Both are well inside the 15-minute
Lambda limit. Render time is excluded here and remains the 12.3 s JPEG / 36.3 s
PNG measurement from phase 0.

## Open items for phase 2

- Lambda event handler and artifact named `bootstrap`; queue, S3 keys, DynamoDB.
- `/api/v1/ocr/*` endpoints, Turnstile, rate limits, presigned uploads.
- UI pages `/es/ocr` and `/en/ocr`, polling and download.
- Real Lambda cold start, concurrency, and artifact size with PDFium included.
- Merge text layer and OCR output on mixed pages; improve OCR reading order.
- Verify PP-OCRv6 weight redistribution terms and add third-party notices for
  PDFium, `liteparse`, ONNX Runtime and the models before shipping.
- Dense index pages still use detector limit 960; tiling is a later optimization.
