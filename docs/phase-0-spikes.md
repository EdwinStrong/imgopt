# Phase 0 spikes

Status: **not deployed**. The code and infrastructure are implemented, but the
five AWS/Cloudflare spikes need real credentials and must be run before the first
production release. The results belong in the linked ADRs.

| Spike | Status | How to run | Fallback |
|---|---|---|---|
| CloudFront OAC + `POST` body hash | Pending | Deploy dev, open the island, watch `POST /api/v1/uploads` and the Function URL logs. Without `x-amz-content-sha256`, CloudFront OAC should return 403. | Function URL `AuthType=NONE` + a secret origin header checked by a CloudFront Function. Document as a downgrade. |
| Lambda Web Adapter + FastAPI arm64 | Pending | `curl https://<dev-domain>/api/v1/healthz`, then measure cold start from the Lambda duration metric. | Mangum or a container image. |
| `cargo lambda` arm64 build | Pending | Run the `deploy-dev` workflow; it installs cargo-lambda and builds on Ubuntu. | Build in the GitHub runner only; do not zip from Windows. |
| 12 MP image benchmark | Partial | `cargo run --release -p imgopt-cli -- process --input photo.jpg --out /tmp/out` on a 12 MP JPEG; later repeat on Lambda arm64 at 3008 MB. | Lower max pixels or AVIF quality/speed. |
| Cloudflare → CloudFront → Lambda | Pending | `curl -i -X POST https://<dev-domain>/api/v1/uploads` 11 times from one IP; the 11th should be 429 at the edge. Then submit the browser form and confirm Turnstile. | DNS-only + app rate limit (already implemented). |
| Lossy WebP | Skipped | `image-webp` only encodes VP8L (lossless) in this build. | Ship a JPEG thumbnail for opaque images and lossless WebP for alpha; revisit with `libwebp` only if an arm64 spike passes. |

## Why the spikes matter

The main risk is not the code; it is the edge contract. OAC changes how CloudFront
signs a Function URL request, and a browser `POST` needs a body hash. If that
fails, the upload flow fails before any Lambda code runs. The second risk is the
AVIF encoder's CPU time on a 12 MP image; the Lambda timeout is 120 s and the
pipeline budget is 90 s.

## Local benchmark recorded on 2026-11-30

Windows x86_64 release build, not Lambda arm64: 1200×800 JPEG (41,416 B) →
optimized JPEG 31,025 B, AVIF 6,723 B, 480 px JPEG thumbnail 8,402 B. The CLI run
took ~0.8 s. This is only a smoke test; the arm64 Lambda measurement is still
required.

## Recording results

Add a short section to the relevant ADR with:

- date and account/region;
- command or browser flow;
- observed time/status;
- final decision and fallback, if any.

Do not mark a spike as passed because a local Windows build worked. Lambda
arm64 and CloudFront are different runtimes.
