# 0003 — Pure-Rust image pipeline, no libvips

- Status: Accepted
- Date: 2026-11-29

## Context

Image encoding is CPU-bound and must fit in Lambda's 120 s timeout at 3008 MB.
The AL2023 runtime does not package libvips, and community `libvips-lambda`
builds are unmaintained. The worker also needs deterministic behavior across
architectures.

## Decision

Build the worker in Rust with `image`, `fast_image_resize`, `jpeg-encoder`,
`oxipng`, `ravif` and `image-webp`. AVIF input is decoded with `avif-decode`,
which uses `rav1d` (a Rust port of dav1d), so no C image library is linked.

v1 produces `optimized` (same format), `avif` and a 480 px thumbnail. The
thumbnail is JPEG for opaque images and lossless WebP when the source has alpha.
Lossy WebP is excluded until the optional spike passes.

## Consequences

- One static arm64 binary, no shared library or LD_LIBRARY_PATH issues.
- JPEG quality is below what mozjpeg would produce; AVIF and thumbnail savings
  compensate for the portfolio demo.
- AVIF encoding is the slowest step. It runs at speed 7 with quality 75 for the
  AVIF variant and quality 78 when an AVIF input is re-encoded, using ravif's
  10-bit output. The measured quality/size envelope is documented in
  `docs/architecture/image-quality.md`.
- The benchmark spike must confirm the 12 MP budget before production.
