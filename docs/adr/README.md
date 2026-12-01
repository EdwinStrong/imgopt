# Architecture decision records

Each ADR records one decision that shaped imgopt. Statuses are `Accepted`;
superseded records keep their number and link forward.

| # | Decision |
|---|---|
| [0001](0001-cloudfront-function-url-oac.md) | CloudFront OAC in front of a Lambda Function URL |
| [0002](0002-lambda-web-adapter.md) | Lambda Web Adapter instead of Mangum |
| [0003](0003-pure-rust-imaging.md) | Pure-Rust image pipeline, no libvips |
| [0004](0004-astro-static-one-island.md) | Static Astro with a single React island |
| [0005](0005-presigned-post.md) | Direct S3 upload with a presigned POST |
| [0006](0006-terraform-s3-native-locking.md) | Terraform state in S3 with native locking |
| [0007](0007-cloudflare-rate-limit-turnstile.md) | Cloudflare rate limit and Turnstile |
| [0008](0008-polling-instead-of-websockets.md) | Polling instead of WebSockets |
| [0009](0009-framework-free-application-layer.md) | Framework-free application layer |
| [0010](0010-single-cloudfront-distribution-tradeoffs.md) | One CloudFront distribution and its trade-offs |
| [0011](0011-local-aws-emulator-and-edge-test-double.md) | Floci and a Node edge test double for local development |
| [0012](0012-layered-testing-and-playwright-e2e.md) | Layered test taxonomy and Playwright E2E |
