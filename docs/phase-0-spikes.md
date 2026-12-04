# Phase 0 spikes

Status: **not deployed**. The code and infrastructure are implemented, but the
six AWS/Cloudflare spikes need real credentials and must be run before the first
production release. The results belong in the linked ADRs.

| Spike | Status | How to run | Fallback |
|---|---|---|---|
| CloudFront OAC + `POST` body hash | Pending | Deploy dev, open the island, watch `POST /api/v1/uploads` and the Function URL logs. Without `x-amz-content-sha256`, CloudFront OAC should return 403. | Function URL `AuthType=NONE` + a secret origin header checked by a CloudFront Function. Document as a downgrade. |
| Lambda Web Adapter + FastAPI arm64 | Pending | `curl https://<dev-domain>/api/v1/healthz`, then measure cold start from the Lambda duration metric. | Mangum or a container image. |
| `cargo lambda` arm64 build | Pending | Run the `deploy-dev` workflow; it installs cargo-lambda and builds on Ubuntu. | Build in the GitHub runner only; do not zip from Windows. |
| 12 MP image benchmark | Partial | `cargo run --release -p imgopt-cli -- process --input photo.jpg --out /tmp/out` on a 12 MP JPEG; later repeat on Lambda arm64 at 3008 MB. | Lower max pixels or AVIF quality/speed. |
| Cloudflare → CloudFront → Lambda | Pending | `curl -i -X POST https://<dev-domain>/api/v1/uploads` 11 times from one IP; the 11th should be 429 at the edge. Then submit the browser form and confirm Turnstile. | DNS-only + app rate limit (already implemented). |
| Lossy WebP | Skipped | `image-webp` only encodes VP8L (lossless) in this build. | Ship a JPEG thumbnail for opaque images and lossless WebP for alpha; revisit with `libwebp` only if an arm64 spike passes. |

## OCR engine spike (local)

The local OCR engine spike is complete; see
[`research/ocr-spike-2026-12.md`](research/ocr-spike-2026-12.md). It proves
PP-OCRv6 quality and the AL2023 ZIP artifact locally, but it is not a deployed
Lambda, API, or UI test. Phase 1 turns the result into the Rust core and CLI
documented in [`ocr.md`](ocr.md).

## Why the spikes matter

The main risk is not the code; it is the edge contract. OAC changes how CloudFront
signs a Function URL request, and a browser `POST` needs a body hash. If that
fails, the upload flow fails before any Lambda code runs. The second risk is the
AVIF encoder's CPU time on a 12 MP image; the Lambda timeout is 120 s and the
pipeline budget is 90 s.

## Local Docker coverage recorded on 2026-11-30

The Docker stack in [`local-cloud.md`](local-cloud.md) runs the real API, the real
Rust worker as a Floci Lambda, S3 → SQS delivery, the DynamoDB state machine, the
real `router.js`/`files.js` and RSA-SHA1 signed URL validation. It does **not**
replace the spikes above: it cannot validate OAC, the CloudFront Functions
runtime, Cloudflare, arm64 cold starts or real AWS limits.

## Local Docker benchmark recorded on 2026-11-30

Warm Rust worker as a Floci `provided.al2023` Lambda, Linux `x86_64` musl,
2048 MB, in Docker Desktop on Windows:

| Input | Optimized JPEG/PNG | AVIF | 480 px thumbnail | Processing |
|---|---|---|---|---|
| 1200×800 JPEG, 41,416 B | 31,025 B | 6,723 B | 8,402 B | ~0.8 s (CLI) |
| 4000×3000 JPEG, 532,154 B | 448,746 B | 110,885 B | 29,705 B | ~12.0 s |

The 12 MP job took 14.1 s end to end including the presigned upload (0.49 s) and
one-second polling. Decoding and validation took 11.8 s; encoding, S3 writes and
the DynamoDB update took 0.2 s. This is a local x86_64 approximation, not the
arm64 Lambda benchmark. The phase 0 spike is still required.

## Recording results

Add a short section to the relevant ADR with:

- date and account/region;
- command or browser flow;
- observed time/status;
- final decision and fallback, if any.

Do not mark a spike as passed because a local Windows build worked. Lambda
arm64 and CloudFront are different runtimes.
