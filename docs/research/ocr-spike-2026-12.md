# OCR spike: local Spanish documents (phase 0)

Status: **complete, engine viable**. No product integration yet.
Date: 2026-12-02

## Goal

Prove that imgopt can turn real Spanish PDFs and degraded scans into text with
local open-source models only, at a quality and speed that justify the product
work. No OpenRouter, Google, Azure, Gemini, or fallback provider. No model
training.

The spike deliberately stops before the API, queue, UI, and limits. Phase 1
starts only if the engine itself is good enough.

## Stack

| Piece | Choice |
|---|---|
| OCR orchestration | `oar-ocr` 0.11.2 (Apache-2.0) |
| Models | PP-OCRv6 tiny / small / medium (detection + recognition + dictionary) |
| Inference | ONNX Runtime 1.28.0, CPU, dynamic library from the manylinux_2_28 PyPI wheel |
| Build | Rust 1.100, Debian bookworm container, Linux x86_64 |
| PDF rendering (spike) | poppler `pdftoppm` at 300 DPI, JPEG q90 |
| Reference text | `pdftotext -layout`, split per page |
| Metrics | CER/WER/accent recall with `rapidfuzz` |

`oar-ocr` was chosen because it already implements PP-OCRv6 detection and
recognition in Rust. The spike writes only orchestration and measurement.

## Corpus

Everything lives in `.local/` (gitignored); no real document is committed.

| Asset | Details |
|---|---|
| BOE Constitution | `151_Constitucion_Espanola.pdf`, 1,301,172 B, 191 pages, SHA-256 `5eacc5ba…3fb59` |
| BOE prose pages | pages 9-12 rendered at 200 and 300 DPI; pages 9-28 for the 20-page run |
| Quixote 1882 | three scans (`p100`-`p102`), 1,029,212 B each, public domain, SHA-256 `6bd1bb02…674497`. Catalan edition, used for degraded-scan robustness, not Spanish CER |
| Quixote reference | `djvu.txt`, 1,050,722 B, book-level OCR (not page-aligned) |
| Rotated photo | first Quixote scan rotated 1.8°, resized to 1600×2200, JPEG q82 |

The Spanish quality numbers come from the BOE prose pages. The Quixote scans are
Catalan and only exercise degraded scans and rotation; they are not part of the
Spanish CER.

The BOE pages 3-6 are cover/index pages with dot leaders and a blank page. They
are useful for stress tests, not for CER. Pages 9-12 are prose and give a clean
reference.

## Quality

300 DPI, 2 threads, four BOE prose pages, default detection limit (960 px):

| Model | CER | CER (flat) | WER | Accents | Mean confidence | Build |
|---|---:|---:|---:|---:|---:|---:|
| tiny | 1.01% | 0.166% | 1.12% | 100% | 0.975 | 370 ms |
| small | 0.97% | 0.151% | 0.89% | 100% | 0.993 | 496 ms |
| medium | 0.98% | 0.161% | 0.94% | 100% | 0.995 | 3,631 ms |

`CER (flat)` removes whitespace and is the fairest signal for text content;
standard CER still includes line breaks and layout. All models keep Spanish
accents and `ñ` correctly. Medium adds no meaningful gain over small on this
corpus.

### Scanned pages and rotation

| Model | Quixote confidence | Quixote latency | Notes |
|---|---:|---:|---|
| tiny | 0.937-0.959 | 1.7-2.2 s/page | Body text good; headers visibly weaker (`boN QUrxor…`) |
| small | 0.970-0.984 | 7.5-7.6 s/page | Most balanced; headers mostly correct |
| medium | 0.975-0.988 | 34.8-37.4 s/page | Slightly better headers, 5× slower than small |

The 1.8° rotated photo is readable by all three models without an explicit
orientation classifier. Tiny loses more header characters; body text remains
coherent.

## Speed and memory

Single page, 300 DPI, 2 threads, ONNX Runtime RSS from `/usr/bin/time`:

| Model | ms/page | RSS | 20-page OCR | ZIP artifact |
|---|---:|---:|---:|---:|
| tiny | 1,463 | ~547 MiB | 31.8 s | 17.8 MiB |
| small | 5,128 | ~552 MiB | 118.3 s | 37.2 MiB |
| medium | 23,659 | ~990 MiB | not run | 107.7 MiB |

The 20-page totals exclude PDF rendering. Raw artifact sizes are 40.5, 64.2,
and 166.8 MiB respectively; the ZIPs use the binary, the 24.3 MiB ONNX Runtime
`.so`, and one model set.

### End to end, 20 pages

| Render | Render time | OCR tiny | OCR small | End-to-end tiny | End-to-end small |
|---|---:|---:|---:|---:|---:|
| PNG 300 DPI | 36.3 s | 31.8 s | 118.3 s | 68.0 s | 154.6 s |
| JPEG q90 300 DPI | 12.3 s | 31.8 s | 118.3 s | 44.1 s | 130.6 s |

JPEG q90 is the better default: the 4-page render drops from ~7.2 s to 2.6 s,
and CER stays effectively unchanged (tiny 0.166%, small 0.163%). Both totals fit
the 15-minute Lambda limit, with small at about 2.2 minutes for the 20-page cap.

### DPI

200 DPI does not help: the pipeline normalizes the detection input, so latency is
nearly identical and quality gets worse.

| Model | 200 DPI CER (flat) | 200 DPI ms/page | 300 DPI CER (flat) | 300 DPI ms/page |
|---|---:|---:|---:|---:|
| tiny | 0.207% | 1,395 | 0.166% | 1,463 |
| small | 0.199% | 5,272 | 0.151% | 5,128 |

Use 300 DPI.

Those numbers are single A4 prose pages. On a double-page Quixote scan
(5756 x 8347 at 300 DPI), 200 DPI is measurably cheaper: three pages took
29.1-29.3 s versus 33.8-36.8 s at 300 DPI on the same 2-vCPU container (~15%).
The text is not identical (page 1 similarity 0.972, pages 2-3 above 0.99), so
200 DPI is a speed lever only for double-page scans and needs an adaptive
render cap; the default stays at 300 DPI.

### Threads

300 DPI, four pages:

| Model | 1 thread | 2 threads | 4 threads |
|---|---:|---:|---:|
| tiny | 2,369 ms/page | 1,463 ms/page | 1,185 ms/page |
| small | 9,129 ms/page | 5,128 ms/page | 4,013 ms/page |

Two threads is the right match for 2 vCPU. One thread is the safe choice at
1,769 MB (1 vCPU); four threads only help if the function has 4 vCPU.

### Dense index pages

The detector defaults to `limit_side_len = 960`. Raising it helps dense pages
but costs memory fast. One index page, small model, 4 threads:

| Detector limit | CER (flat) | Word recall | Inference | RSS |
|---:|---:|---:|---:|---:|
| 960 | 4.4% | 92.4% | 4.3 s | ~418 MiB |
| 1,600 | 4.2% | 93.8% | 5.3 s | ~677 MiB |
| 2,400 | 3.6% | 95.2% | 6.8 s | ~981 MiB |
| 3,508 | 3.2% | 96.6% | 9.4 s | ~1.74 GiB |

Default 960 is a reasonable v1 trade-off. Dense pages are still ~92% word
recall; tiling or a per-page limit can be a phase 4 optimization. Do not raise
the limit globally without a memory budget.

## Deployment findings: Lambda AL2023

This was the risky part of the spike, and it produced three concrete findings.

### 1. `ort-sys` prebuilt binaries do not link on AL2023

Both `oar-ocr` 0.11.1 (ONNX Runtime 1.31) and 0.10.3 (1.28) failed with the
prebuilt binaries downloaded by `ort-sys`:

```text
undefined symbol: __isoc23_strtol
undefined symbol: std::__cxx11::basic_string…::_M_replace_cold
```

Those binaries require glibc 2.38 / GCC 13; bookworm has glibc 2.36 and AL2023
has 2.34. Building on bookworm does not fix it.

Workaround: use the ONNX Runtime 1.28.0 shared library from the manylinux_2_28
PyPI wheel. It requires only glibc 2.27 and GLIBCXX 3.4.21, so it loads on
AL2023. The build uses:

```text
ORT_LIB_LOCATION=/opt/onnxruntime/lib
ORT_PREFER_DYNAMIC_LINK=1
```

`oar-ocr` must be built with `default-features = false` and only
`["auto-download", "simd"]`; otherwise `download-binaries` pulls the broken
prebuilt. The wheel is pinned by URL and SHA-256
(`a166b78e…98bb5`). The production build uses `oar-ocr` 0.11.2 with that same
1.28 wheel, so the prebuilt-binary failure does not apply.

### 2. `oar-ocr-core` forces `ort/copy-dylibs`

`ort-sys` tries to symlink the `.so` into `target/release/examples` and panics
when that directory does not exist. The spike Dockerfile creates
`target/release/examples` and `target/release/build/{examples,deps}` before
`cargo build`. This is a spike workaround; phase 1 should vendor or patch the
dependency instead of relying on the target layout.

### 3. Rust's `hypot` needs GLIBC_2.35

The binary built on bookworm itself required `GLIBC_2.35` for `hypot` and
`hypotf`, even after the ONNX Runtime fix. AL2023 has 2.34, so the loader
failed. The spike defines local `hypot`/`hypotf` functions (stable scaling
formula) in `spike/ocr-bench/src/main.rs`. After that the binary's highest
requirement is `GLIBC_2.34`, which AL2023 provides.

This is a compatibility shim, not product code. Phase 1 should remove it by
building against a glibc ≤ 2.34 sysroot (for example `cargo-zigbuild`, a
dedicated AL2023 builder, or a vendored older toolchain) and keep the shim only
as a documented fallback. Changing `hypot`'s implementation is not acceptable
for a shipping numerical path without tests.

### Verified artifact

The exact tiny ZIP was extracted to `/var/task`, run on
`public.ecr.aws/lambda/provided:al2023` with
`LD_LIBRARY_PATH=/var/task` and `OAR_HOME=/var/task`, and produced **byte-identical
text** to the bookworm run (3,007 characters on page 10). Small is expected to
behave the same; it uses the same binary and `.so`.

| Artifact | ZIP | Deploy path |
|---|---:|---|
| tiny | 17.8 MiB | direct ZIP |
| small | 37.2 MiB | direct ZIP today; add liteparse and re-check the 50 MiB limit |
| medium | 107.7 MiB | S3 artifact; rejected on speed anyway |

Start the OCR Lambda on **x86_64/glibc**. The existing image worker stays
arm64/musl and is untouched.

## Recommendation

1. **Proceed to phase 1** with `liteparse` for PDF routing/text layer and
   `oar-ocr` + PP-OCRv6 for OCR.
2. **Default to the small model.** It is the best quality on both clean prose and
   old scans, and 20 pages take about 2.2 minutes including rendering. Keep tiny
   as a fast preset; it is 3.5× faster and its artifact is half the size, but its
   headers on degraded scans are visibly weaker.
3. **Reject medium for v1.** No measurable CER gain over small, 4.6× slower, and
   a 107.7 MiB artifact.
4. **Render at 300 DPI as JPEG q90.** 200 DPI does not save time on single A4
   pages and hurts CER; on double-page scans it is ~15% faster but changes the
   text. Keep 300 DPI as the default.
5. **Use 2 threads at 3,008 MB (2 vCPU).** 1,769 MB/1 thread is the cheaper
   fallback; 4 threads only for 4 vCPU.
6. **Keep the detector limit at 960 for v1.** Dense index pages still reach ~92%
   word recall; tiling is a later optimization.
7. **Plan for the S3 artifact path now.** Small is 37.2 MiB before `liteparse`;
   the 50 MiB direct-ZIP limit is close.

## What this does not prove

- `liteparse` is not integrated or benchmarked. PDF text-layer detection,
  rendering quality, and routing are phase 1 work.
- The 25 MiB upload limit, 20-page enforcement, 300 DPI cap, and PDF/PNG/JPEG
  validation are not implemented.
- Markdown is a demo conversion (`scripts/ocr/to_markdown.py`), not the product
  schema. Reading order, headings, columns, tables, and images are not solved.
- No real Lambda cold start, concurrency, or arm64 comparison. The AL2023 test
  uses the official base image locally, not a deployed function.
- Model redistribution terms must be verified before shipping. The code is
  Apache-2.0; the PP-OCRv6 weights come from the `oar-ocr` release and are not in
  the repo. The BOE corpus is local-only and marked CC BY-NC-ND 4.0; do not
  commit it.
- No UI, API, queue, DynamoDB, Turnstile, or Playwright E2E.

## Phase 1 outline

1. New Rust crate for OCR domain + core: PDF routing via `liteparse`, page
   limits, image preparation, `oar-ocr` calls, Markdown/JSON output.
2. CLI first: `imgopt-ocr --input doc.pdf --out result.json --markdown result.md`.
3. Unit tests for limits, page splitting, output schema; integration tests on
   the local BOE/Quixote corpus; performance test for the 20-page envelope.
4. Replace the spike build workarounds with a reproducible build; remove the
   `hypot` shim if possible.
5. Only then wire the API/worker/UI in phases 2 and 3.

## Reproduction

```powershell
# build the spike image (downloads and SHA-checks the ONNX Runtime wheel)
docker build -f spike/Dockerfile -t imgopt-ocr-spike .

# fetch the public corpus and models into .local/ (gitignored)
python scripts/ocr/fetch_corpus.py
python scripts/ocr/fetch_models.py

# prepare pages 9-12 at 200/300 DPI and the Quixote fixtures
docker run --rm --mount "type=bind,source=$PWD/.local/ocr-corpus,target=/corpus" `
  --entrypoint python3 imgopt-ocr-spike /src/spike/prepare_corpus.py

# run the benchmark (writes .local/ocr-out/*.json and *.metrics.json)
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/ocr/spike.ps1 `
  -Size small -Threads 2 -Dpi 300

# AL2023 smoke test with the tiny ZIP artifact
docker build -f spike/Dockerfile.al2023 -t imgopt-ocr-al2023 .
```

The spike files are intentionally uncommitted on `feat/ocr-local` until the
phase 0 result is reviewed.

## Files

- `spike/ocr-bench/src/main.rs`: OCR runner, `--det-limit`, `hypot` shim.
- `spike/ocr-bench/Cargo.toml`: pins `oar-ocr = 0.11.2` (zip 9.9.0), disables
  prebuilt ORT.
- `spike/Dockerfile`: bookworm builder, wheel `.so`, dynamic linking.
- `spike/Dockerfile.al2023`: copies `/out` onto the official AL2023 base image.
- `spike/prepare_corpus.py`: renders BOE prose pages and Quixote fixtures.
- `scripts/ocr/fetch_corpus.py`, `scripts/ocr/fetch_models.py`: downloads into
  `.local/` with SHA-256 recorded in a manifest.
- `scripts/ocr/spike.ps1`: benchmark orchestration.
- `scripts/ocr/bench.py`: CER/WER/accent metrics.
- `scripts/ocr/to_markdown.py`: demo Markdown rendering.
