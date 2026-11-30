# 0011 — Floci and a Node edge test double for the local stack

- Status: Accepted
- Date: 2026-11-30

## Context

The real stack depends on CloudFront, S3, SQS, DynamoDB, Lambda and SSM. Running
the whole flow on a laptop should not need an AWS account, cloud credentials or
money. The project also needs the **Rust worker** to run as it does in production
and the browser upload to exercise the real presigned POST policy.

We evaluated four options:

- **LocalStack**: broad coverage, but the free plan requires an account and an
  auth token, and CloudFront is only in the paid plan.
- **AWS Emulator**: official, CC0 and improving daily. At the time of writing it
  only executes Python and Node Lambda runtimes; `provided.al2023` (the Rust
  worker) is refused, browser presigned S3 requests carrying `Origin` are
  rejected, and CloudFront Functions are not executed. Those are the three
  pieces this project needs most.
- **Moto / SAM Local**: useful for API tests, but they do not provide the S3 →
  SQS → Lambda data plane.
- **Floci 2.6.0**: MIT, no account or token, and it covers S3 presigned POST,
  S3 notifications, SQS DLQs, DynamoDB, SSM, and Lambda containers with
  `provided.al2023` and SQS event source mappings.

Floci does not execute CloudFront Functions. CloudFront also provides signed
URLs, security headers and the `/files` rewrite, so replacing it with a plain
proxy would drop behaviour that production depends on.

## Decision

Use **Floci 2.6.0** as the AWS emulator and a small **Node edge** as the
CloudFront test double.

- Floci runs in Docker on port `4566`, with persistent local state under
  `.local/floci`, a seeded `floci`/`floci` deployer identity, and SigV4
  validation enabled.
- The edge runs on port `8080`. It serves the Astro build, proxies `/api/*` to
  the FastAPI container, and handles `/files/*` by validating the RSA-SHA1
  CloudFront signed URL against `.local/keys/public.pem`.
- The edge executes the **real** `infra/modules/edge/router.js` and `files.js` in
  a Node `vm`, not copies. A change to the production functions is exercised
  locally.
- The worker is built in Docker for `x86_64-unknown-linux-musl` and registered as
  a `provided.al2023` Lambda with an SQS event source mapping.
- The API keeps running as a container. Lambda Web Adapter parity is a later,
  optional phase.
- A separate local CloudFront key pair is generated in `.local/keys`; the
  production key in `.secrets` is never mounted or read.

## Consequences

- The full browser flow works without AWS: upload, S3 event, SQS, Lambda, image
  pipeline, DynamoDB polling and signed download.
- Floci's Lambda containers need the Docker socket and the `imgopt-local` Docker
  network. Docker Desktop must be running.
- The edge is a test double, not the CloudFront runtime. It runs on full Node and
  is not restricted to the CloudFront Functions sandbox. This is documented as a
  fidelity gap.
- CloudFront caching, OAC, ACM, Cloudflare rate limiting, Turnstile and real
  cold-start timings remain production-only checks.
- The local stack is disposable: `docker compose down -v` and
  `scripts/local/reset.ps1` remove Floci state. The local CloudFront key is kept
  unless `.local` is removed explicitly.
