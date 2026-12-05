# OCR pipeline

Status: **core, CLI, OCR Lambda, API, browser UI and the full Floci flow
re-verified locally with five workers; architecture A passes the local
performance gate at 8,846 MB / 5 vCPU (67.7 s p50, 68.2 s p95, identical text,
45.1% RSS). The 7,077 MB tier is 4 vCPU and misses the gate (82.4 s). The stack
is deployed to dev with the extracted-text endpoint and copy panel. Production
rollout, licensing review and the AWS performance gate are still pending.**
Date: 2026-12-05

## Scope

The OCR feature runs the same Rust core in the CLI, in tests, in the local stack
and in the Lambda. No external OCR provider is involved.

- Rust domain types and the public JSON/Markdown schema.
- PDF routing between the text layer and OCR, page by page.
- PDF rendering at a bounded 300 DPI through PDFium (`liteparse`).
- Local PP-OCRv6 recognition through `oar-ocr`.
- A CLI that processes one PDF, PNG or JPEG end to end.
- An SQS/S3 Lambda worker, API endpoints (including the extracted-text route),
  dev Terraform and local Floci provisioning.

The existing image pipeline and image worker are untouched.

## Crates

| Crate | Responsibility |
|---|---|
| `imgopt-ocr-domain` | Schema, limits, validation, Markdown rendering, error codes, OCR job state. No I/O. |
| `imgopt-ocr` | Ports, `liteparse` PDF adapter, `oar-ocr` backend, orchestration. |
| `imgopt-ocr-cli` | `imgopt-ocr` binary: input file to JSON/Markdown. |
| `imgopt-ocr-lambda` | `bootstrap` binary: SQS/S3 event, DynamoDB job, S3 artifacts. |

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
  --threads 1 \
  --workers 5 \
  --dpi 300
```

Benchmark and tuning flags:

| Flag | Purpose |
|---|---|
| `--workers 1..16` | Page workers, each with its own OCR engine. Default 1 locally; the Lambda defaults to 5. |
| `--threads N` | ONNX Runtime intra-op threads **per worker**. Use 1 thread per worker for architecture A. |
| `--opt-level 0..3` | ONNX Runtime graph optimization. Default 1; 3 is 20-25% faster with identical text on the phase-1 corpus. |
| `--allow-spinning true\|false` | ONNX Runtime spin-wait policy. Omitting it keeps the ORT default. |
| `--region-batch N` | Recognition crops per inference. Default is the `oar-ocr` value (4 for small); larger values were slower and used more memory. |
| `--image-batch N` | Pages per inference. The current backend recognizes one page at a time. |
| `--pages 1-5,9` | Benchmark/preview only. Selects 1-based pages; `source.pages` still records the full PDF. |
| `--stats-out path.json` | Writes stage timings, page count, workers and peak RSS. |

`--stats-out` records `inspect_ms`, `text_layer_ms`, `render_ms`, `decode_ms`,
`ocr_ms`, `ocr_wall_ms`, `total_ms`, `page_count`, `workers` and `peak_rss_kb`
(Linux). In a parallel run `decode_ms`, `ocr_ms` and `render_ms` are summed
worker work and can exceed `total_ms`; `ocr_wall_ms` is the wall time of the
pipelined render + recognition phase. The product document JSON is unchanged
by benchmark runs; use `--pages` only for the benchmark harness.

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

The `imgopt-ocr-build` dev image is the fast local loop. To test the same four
OCR crates in the AL2023/glibc environment used by the Lambda, use the `test`
stage. It is the release-equivalent check for the GLIBC class of failures:

```bash
docker build --target test -f docker/ocr/Dockerfile .
```

The Dockerfile splits `base` / `source` / `test` / `cli` / `lambda` / `runtime`.
The test stage branches from `source` before `cli` and `lambda`, so it does not
build either release binary first. The first AL2023 test build compiles debug
dependencies (~5.5 minutes on the reference laptop); the
`/src/services/worker/target` cache mount makes later runs incremental and the
test execution itself takes seconds (4.2 s for the cached run). `cli`, `lambda`
and `runtime` remain separate targets, so building one does not build the
other. The `lambda` and `runtime` targets were rebuilt after the split and both
succeed.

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

To build the deployable Lambda ZIP:

```powershell
.\scripts\local\build-ocr.ps1
```

That script builds the `lambda` target of `docker/ocr/Dockerfile` inside
Amazon Linux 2023, copies `bootstrap` and the pinned native libraries out of
the image, and calls `scripts/ocr/package_lambda.py`. The ZIP layout is:

    bootstrap
    libonnxruntime.so.1
    libonnxruntime_providers_shared.so
    libpdfium.so
    models/pp-ocrv6_*_det.onnx
    models/pp-ocrv6_*_rec.onnx
    models/ppocrv6_*_dict.txt

`package_lambda.py` prints raw and ZIP sizes and warns when the 50 MiB
direct-Lambda limit is crossed. Medium is not packaged. The Dockerfile strips
`libpdfium.so` (8,093,160 -> 6,891,744 bytes) and the Cargo release profile
handles the `bootstrap` binary.

The CLI image still uses `scripts/ocr/package_artifact.py`; it is not part of
the Lambda artifact.

## Test coverage

| Layer | Tests |
|---|---|
| Unit (`imgopt-ocr-domain`) | magic bytes, limits, Markdown, non-finite confidence, JSON field contract |
| Unit (`imgopt-ocr`) | model names, runtime config (threads, batches, opt level, spinning), confidence weighting, EXIF orientation |
| Unit (`imgopt-ocr-cli`) | page-range parsing, opt-level bounds, worker bounds, benchmark-flag parsing |
| Component (`ocr/tests/pipeline.rs`) | text-only skips OCR, scanned uses OCR in order, mixed order, parallel workers overlap and keep order, renderer/OCR overlap, worker failure page number, progress callback, 21-page rejection, 25 MiB rejection, unsupported type, PNG dimensions, DPI cap, page selection, phase stats |
| Unit (`imgopt-ocr-lambda`) | worker/thread defaults, page-progress updates, retry classification, artifacts |
| Integration (`ocr/tests/liteparse.rs`) | BOE text routing + 300 DPI render, Quixote scanned routing, mixed PDF, text-only pipeline, real tiny-model OCR |
| Performance (`ocr/tests/performance.rs`) | 20-page release envelope, 15-minute budget |
| Harness (`scripts/ocr/tests`) | timing parser, Docker matrix command, GB-s/RSS summary, document CER drift, fixture generation |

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

### Speed matrix (December 2026)

`scripts/ocr/bench_matrix.py` and `scripts/ocr/make_fixtures.py` reproduce the
speed experiments on `boe20.pdf`, `dense20.pdf` and `quixote3.pdf`. The full
evidence, including host variance and failure cases, is in
[`docs/research/ocr-speed-2026-12.md`](research/ocr-speed-2026-12.md).

Headline results on BOE20 (three same-session runs per shape; wall p50; GB-s is
memory x wall and includes model load, excludes S3/DynamoDB overhead):

| Shape | Wall p50 | Wall p95 | GB-s | Peak RSS | Text |
|---|---:|---:|---:|---:|---|
| Same-session baseline: 2 vCPU, 2 threads, opt 1 | 157.5 s | 165.0 s | 463 | 32.5% | reference |
| 5 in-process workers, 4 vCPU / 7,077 MB | 82.4 s | 86.5 s | 569 | 56.8% | identical |
| **5 in-process workers, 5 vCPU / 8,846 MB** | **67.7 s** | **68.2 s** | **584** | **45.1%** | **identical** |
| 4 in-process workers, 4 vCPU / 7,077 MB | 73.0 s | 74.7 s | 504 | 45.3% | identical |
| Historical baseline: 2 vCPU, 2 threads, opt 1 | 183.2 s | - | 538 | - | reference |
| 1 vCPU, 1 thread, opt 1 | 283.7 s | - | 490 | - | identical |
| 4 vCPU, 4 threads, opt 1 | 130.0 s | - | 898 | - | identical |

- The five-worker 5-vCPU shape is 2.33x faster than the same-session baseline.
  Page text and confidence are identical across all 12 runs. It is the only
  measured shape that meets the 70 s gate (67.7 s p50, 68.2 s p95).
- The 7,077 MB tier is 4 vCPU, not 5. Five workers there take 82.4 s p50
  because they oversubscribe the four vCPUs; four workers on the same tier take
  73.0 s. The earlier 68.5 s result used five Docker CPUs at 7,077 MB, which is
  not a real Lambda tier. Production memory is 8,846 MB.
- Pipeline GB-s are 584 vs 463 (+26%); with the ~10 s Lambda overhead they are
  ~671 vs ~492 (+36%). At 200 jobs/month that is ~34% of the free tier, ~39%
  with a 15% contingency. The free tier is not the constraint at this volume.
- OCR is ~97% of wall time; the renderer overlaps recognition. Render and decode
  are no longer additive stages.
- `opt-level=3` plus spin off cuts 20-25% with byte-identical text.
- Region batching (8/16) is slower, reaches ~84% of a 1.769 GB container's
  memory and changes text. At 16 it can OOM.
- Dynamic INT8 was 3.5x slower than the small model on CPU. `tiny` is 3.5-4.3x
  faster but loses 3.1% CER on the dense Quixote scan, so it stays an optional
  fast preset.
- Detector 736 saves ~8% on BOE20 but loses 0.8% CER on Quixote; it is not a
  default change.
- The local host has four physical cores, so page-worker scaling saturates at
  ~2.3x. The AWS gate is still required to confirm the 5-vCPU/8,846 MB result
  under Lambda concurrency and cold starts.

Architecture A is implemented: five single-thread workers at 8,846 MB
(5 vCPU), one `OarOcr` engine per worker and serialized PDFium. A dedicated
renderer thread feeds page PNGs to the workers through a channel, so rendering
overlaps recognition without touching PDFium from two threads. The four-worker
7,077 MB shape is the cost-first fallback, but at 73.0 s p50 / 74.7 s p95 it
misses the 70 s gate; it is not a drop-in replacement for the gate.

## Lambda and API

The OCR feature uses its own queue, Lambda and job table so the image worker
contract cannot drift. It reuses the existing uploads/outputs buckets, S3
notifications, CloudFront signing, Turnstile and rate limiting.

### Keys and tables

| Resource | Value |
|---|---|
| Upload key | `ocr/uploads/{job_id}/original` |
| JSON artifact | `outputs/ocr/{job_id}/document.json` |
| Markdown artifact | `outputs/ocr/{job_id}/document.md` |
| SQS queue | `imgopt-ocr-jobs-local` (visibility 960 s, DLQ after 3 receives) |
| DynamoDB table | `imgopt-ocr-jobs-local` (`PK=OCR_JOB#{id}`, `SK=META`) |

The OCR DynamoDB item is camelCase and is written by the Python API, then
updated with conditional writes by the Rust Lambda. The image `Job` aggregate is
not reused.

### Lambda

`imgopt-ocr-lambda` is a `provided.al2023` custom runtime named `bootstrap`.
It reads the S3 event from SQS, claims `pending_upload` with a conditional
DynamoDB update, downloads the object, runs the same `OcrPipeline` as the CLI,
writes both artifacts, and marks the job `succeeded`.

Environment:

| Variable | Default |
|---|---|
| `OCR_JOBS_TABLE` | `imgopt-ocr-jobs-dev` |
| `UPLOADS_BUCKET` | `imgopt-uploads-dev` |
| `OUTPUTS_BUCKET` | `imgopt-outputs-dev` |
| `OCR_MODELS_DIR` | `$OAR_HOME`, then `/var/task/models` |
| `OCR_MODEL_SIZE` | `small` (`tiny` or `small`) |
| `OCR_WORKERS` | `5` (clamped to 1..=16; 5 workers need the 5-vCPU/8,846 MB tier; 7,077 MB is 4 vCPU and measures 82.4 s) |
| `OCR_THREADS` | `1` when `OCR_WORKERS > 1`, otherwise `2` |
| `OCR_OPT_LEVEL` | `3` |
| `OCR_ALLOW_SPINNING` | `false` |
| `OCR_DPI` | `300` |
| `OCR_DET_LIMIT` | `960` |
| `LD_LIBRARY_PATH` | `/var/task` |
| `PDFIUM_LIB_PATH` | `/var/task` |

The Lambda runs five page workers, each with one `OarOcr` engine and one ORT
thread, inside 8,846 MB. PDF rendering stays serialized on a dedicated thread
while the workers decode and recognize pages from a channel. Page progress is
written to DynamoDB from a separate task while recognition runs. The image
worker keeps 3,008 MB and its existing behavior.

Retries follow SQS: permanent validation/PDF errors fail the job once;
transient I/O, render and model errors release the job and retry up to three
receives, then fail it. The Lambda timeout is 900 s and SQS visibility is 960 s.

### API

| Endpoint | Purpose |
|---|---|
| `POST /api/v1/ocr/uploads` | Validate PDF/PNG/JPEG, verify Turnstile, rate limit, create the job and presigned POST |
| `GET /api/v1/ocr/jobs/{job_id}` | Status, stage, progress, source, artifacts and error |
| `GET /api/v1/ocr/jobs/{job_id}/text` | Extracted Markdown for the copy panel |
| `GET /api/v1/ocr/jobs/{job_id}/download/json` | Signed JSON URL |
| `GET /api/v1/ocr/jobs/{job_id}/download/markdown` | Signed Markdown URL |
| `GET /api/v1/ocr/config` | Public limits and model preset |

Every job read requires the `X-Imgopt-Job-Token` returned at creation;
the upload and `ocr/config` routes do not.

The text route returns `{"text": "..."}`. It returns `403` with
`job_token_invalid` when the `X-Imgopt-Job-Token` header is missing or invalid,
`409` until the job has succeeded, and `410` when the job expired or the
Markdown artifact is missing.
The API reads the artifact with `s3:GetObject` on `outputs/ocr/*`; it never runs
OCR in-process.

The API accepts only `application/pdf`, `image/png` and `image/jpeg`, with the
same 25 MiB limit. The worker enforces 20 pages and 300 DPI. Download filenames
are ASCII-safe and use `.md` / `.json`.

### Build and run locally

```powershell
# Native OCR models are cached in .local/ocr-models (not committed).
.\scripts\local\build-ocr.ps1

# Build everything and provision Floci.
.\scripts\local\up.ps1

# Real end-to-end check (upload -> SQS -> OCR Lambda -> download).
python scripts/local/ocr_e2e.py `
  --file .local/ocr-corpus/prepared/boe20/page-300-010.png
```

`build-ocr.ps1` builds the `lambda` target of `docker/ocr/Dockerfile` and calls
`scripts/ocr/package_lambda.py`. The ZIP contains `bootstrap`, the renamed
`libonnxruntime.so.1`, the provider library, PDFium and one PP-OCRv6 model set.
`LD_LIBRARY_PATH` and `PDFIUM_LIB_PATH` point at `/var/task`.

### Local Floci verification

Run on 2026-12-02 with the OCR Lambda deployed from `build/ocr.zip` into
Floci, through the real edge/API/S3/SQS path:

| Check | Result |
|---|---|
| Lambda invocation through SQS | passed; `imgopt-ocr-worker-local` invoked from `ocr/uploads/` |
| Presigned upload from the API | passed; browser POST reached Floci S3 |
| Real OCR, BOE page 10 (PNG, small) | 7.88 s, confidence 0.993, 1 page |
| Real OCR, Quixote scan (3-page PDF, small) | 31.3 s total, confidence 0.979, 3 OCR pages |
| Text-layer BOE PDF | 29 ms, 1 text page, no model load |
| 21-page PDF | failed with `too_many_pages` |
| Corrupt PDF | failed with `invalid_pdf` |
| Signed JSON/Markdown downloads | passed through the local edge |
| Extracted text endpoint | passed; 5,297 characters, missing job returned 410 |
| Browser (Playwright, `/es/ocr`) | passed; upload, poll, extracted-text panel and both downloads |
| Image regression (`upload.spec`, `signed-url.spec`) | passed |
| Artifact ZIP, small | 87.2 MiB raw / 47.9 MiB ZIP |

Re-run on 2026-12-03 after the size audit: the same BOE PNG returned
confidence 0.9934 and the 3-page Quixote scan 0.9793, matching the pre-audit
values. The artifact shrank from 48.5 to 47.9 MiB (89.6 to 87.2 MiB raw) by
disabling unused AWS SDK features (SSO, `credential_process`, SigV4a) and
stripping `libpdfium.so`.

Re-run on 2026-12-04 with the corrected 8,846 MB / 5-vCPU shape: the full
20-page BOE PDF (15.35 MiB, 0 text pages, 20 OCR pages) succeeded through the
real API/S3/SQS/Lambda path. The Lambda OCR stage took **66.8 s**; job creation
to success was ~72.8 s including upload, queue and polling. Confidence 0.9927,
progress 40% -> 82% -> 100%, and both JSON (193,761 bytes) and Markdown
(62,271 bytes) downloaded. This is the 20-page integration check that the
earlier 3/5-page runs did not cover. The 4-page mixed PDF (1 text page + 3 OCR
pages) succeeded in 23.2 s with confidence 0.9793. The 20-page dense Quixote
PDF (20.3 MiB, 48 MP per double-page scan) succeeded in 81.7 s with confidence
0.9776; it is an extreme case above the 70 s BOE20 target, not the product
reference.

The 47.9 MiB ZIP leaves about 2.1 MiB under the 50 MiB direct-Lambda limit.
Keep the S3 code path (`lambda/ocr.zip`) ready for the production handler and
dependencies.

Floci cold start is about 1 s for a text-layer PDF; the first OCR page adds
about 2.5 s of model load. These are local container numbers, not AWS Lambda
init durations. Concurrency was not measured; the local Floci Lambda is a
single-instance check. After architecture A, the 5-page BOE job took 23.2 s
(4.6 s/page) with five engines and live progress (40% -> 49% -> 67% -> 100%);
confidence 0.9929. The 3-page Quixote job took 23.7-28.5 s across runs and
confidence 0.9793, matching the pre-change output. All runs downloaded the JSON
and Markdown artifacts.

### Deployed to dev (2026-12-05)

`enable_ocr = true` only in dev. The dev stack has the `imgopt-ocr-jobs-dev`
table, queue and DLQ; the `imgopt-ocr-worker-dev` Lambda (x86_64,
`provided.al2023`, 3,008 MB, 900 s, `OCR_WORKERS=2`, `OCR_THREADS=1`, small
model, 300 DPI, opt level 3, no reserved concurrency); its IAM role, event source
mapping, log group and three alarms; the API IAM/env and `ocr/uploads/*` presign
scope; the second S3 notification; and `s3:GetObject` on `outputs/ocr/*` for the
text route. The web copy panel and `GET /api/v1/ocr/jobs/{id}/text` are deployed
too. Prod keeps `enable_ocr = false`.

Deploy run
[`47543660185`](https://github.com/EdwinStrong/imgopt/actions/runs/47543660185)
completed the apply and smoke test. The queue visibility timeout is 5,400 s (6x
the 900 s function timeout) and the DLQ keeps `maxReceiveCount = 3`. The
execution role is `imgopt-worker-ocr-dev`, inside the deploy policy's
`imgopt-worker-*` scope.

The 8,846 MB / 5-worker tier is blocked by the dev account Lambda caps, so the
deployed function uses 3,008 MB / 2 workers. The AWS gate is still pending: no
real OCR job has run against AWS yet, so cold start, concurrency and the 20-page
path are unmeasured there. Production rollout and licensing review are separate
decisions.

## Cost envelope and free-tier guardrails

Estimates from local measurements, not a production bill. Lambda bills
GB-seconds from the first millisecond of each invocation, including init. The
per-job free-tier math, shared-allowance limits and volume thresholds are in
[`docs/research/ocr-free-tier-2026-12.md`](research/ocr-free-tier-2026-12.md).

| Scenario | GB-s per job | Jobs inside 400,000 GB-s |
|---|---:|---:|
| Text-layer PDF, 1 page | ~0.09 | request-bound (~1M) |
| Scanned image or 1 OCR page, small | ~22.7 | ~17,600 |
| 20-page, 5 workers, 5 vCPU, pipeline 67.7 s | ~584 | ~685 |
| 20-page, 5 workers, 5 vCPU, +10 s Lambda overhead | ~671 | ~596 |
| 20-page dense double-page scan (E2E 81.7 s) | ~792 | ~505 |
| 20-page, 5 workers, 4 vCPU, pipeline 82.4 s | ~569 | ~703 |
| 20-page, 5 workers, 4 vCPU, +10 s Lambda overhead | ~638 | ~627 |
| 20-page, 4 workers, 4 vCPU, pipeline 73.0 s | ~504 | ~794 |
| 20-page, 4 workers, 4 vCPU, +10 s Lambda overhead | ~573 | ~698 |
| 20-page, baseline 1 worker, 2 threads, pipeline 157.5 s | ~463 | ~864 |
| 20-page, baseline 1 worker, 2 threads, +10 s overhead | ~492 | ~813 |

The 400,000 GB-s and 1M requests always-free allowance is shared with the
image worker and applies to both x86 and ARM. At 3.008 GB, the scanned-page
cost dominates long before the request count matters.

Guardrails:

- The 20-page cap bounds the BOE20 worst case at roughly 671-676 GB-s per job;
  a 20-page double-page dense scan measured ~792 GB-s (81.7 s E2E). Validate
  size, format and page count before enqueuing OCR so invalid jobs do not
  consume model time.
- Permanent validation/PDF errors fail after the first receive. Transient
  retries stop at three receives; every retry re-runs OCR from scratch.
- Text-layer PDFs never load models and stay at tens of milliseconds.
- Keep `small` and 300 DPI as the default. `tiny` is ~3.5x faster but drops the
  BOE confidence from 0.993 to 0.981 and loses 3.1% CER on the dense Quixote
  scan; 200 DPI saves almost no time and changes text. Neither is a free win.
- `opt-level=3` and `allow-spinning=false` are the Lambda defaults: 20-25%
  faster with identical text. The AWS gate still has to confirm the parallel
  shape end to end.
- Keep the 20-page cap and reserved concurrency; five workers at 8,846 MB are
  ~584 GB-s per job on the local pipeline (~671 with Lambda overhead), so the
  free tier covers ~596 jobs/month with that overhead before the image worker.
  At the 200 jobs/month working assumption the OCR share is ~34-39%.
- Set reserved concurrency on the OCR Lambda in production as a hard cost cap
  and to protect the shared account concurrency.
- Beyond the free tier, x86 duration is $0.0000166667/GB-s and ARM
  $0.0000133334/GB-s, about $0.00038 and $0.00030 per scanned page at 22.7
  GB-s. ARM64 is therefore a cost lever only after free-tier exhaustion; it
  needs an ARM build of ONNX Runtime and PDFium and its own benchmark.
- CloudFront (1 TB + 10M requests), SQS (1M requests) and Lambda requests have
  their own free allowances; S3 storage, DynamoDB on-demand and data transfer
  do not. Keep the 7-day log retention and short artifact TTL described in the
  open items.

## Open items

- Measure AWS Lambda cold start, concurrency and the 20-page path; Floci gives
  ~1 s text-layer init and ~2.5 s model load, but those are local container
  numbers. The phase-1 speed matrix is local Docker, not Lambda.
- Architecture A is implemented (five single-thread workers, atomic page queue,
  one `OarOcr` per worker, serialized PDFium, page progress). It still needs the
  AWS gate: <=70 s, identical text, peak RSS <80%, GB-s within +10% of the
  same-session baseline, 10/10 runs without a PDFium crash. The local host is
  the limiting factor for the in-process number.
- Dev Terraform for the OCR table, queue, role, S3 notification, Lambda and
  `/text` route is applied. Production rollout and the AWS gate are still
  pending; keep reserved concurrency as a cost cap, the artifact TTL and 7-day
  log retention.
- Merge text layer and OCR output on mixed pages; improve OCR reading order.
- Verify PP-OCRv6 weight redistribution terms and add third-party notices for
  PDFium, `liteparse`, ONNX Runtime and the models before shipping.
- Dense index pages still use detector limit 960; tiling is a later optimization.
- Revisit static INT8 only with a calibration set and a confirmed VNNI host;
  dynamic INT8 was slower than the small model on this CPU.
- `liteparse` pulls `image/default-formats` (EXR and other decoders). A minimal
  feature build is the next artifact-size lever after the current 47.9 MiB ZIP.
