# 0012 — Layered test taxonomy and Playwright E2E

- Status: Accepted
- Date: 2026-12-01

## Context

The local stack now spans Astro, a FastAPI API, CloudFront Functions, a Rust
Lambda, S3, SQS and DynamoDB. Testing everything through the browser would be
slow and flaky; testing only units would miss the presigned POST → SQS → Lambda
→ signed URL path that is the product. The API also mixes pure domain logic,
in-memory component wiring and emulated AWS, and pytest had no way to select
those scopes.

## Decision

Use a layered taxonomy and keep each layer near its code:

- Rust unit tests in each crate; integration tests in `crates/*/tests`.
- pytest markers `unit`, `component`, `integration` and `contract` inside
  `apps/api`, selected with `-m`.
- Vitest for pure web logic; `astro check` and the build as static checks.
- `node:test` for the real CloudFront Function sources.
- Playwright in `tests/e2e` for the only cross-service journey.
- SSIMULACRA2 plus a size envelope for image quality, not golden bytes.
- Criterion for pipeline performance.

E2E runs manually and nightly first. It becomes a blocking PR job only after the
Docker build time and runner reliability are measured.

## Consequences

- The fast loop stays fast: unit and component suites run in seconds and do not
  need Docker.
- The expensive topology test exists exactly once.
- Markers make failures attributable: a broken moto adapter cannot hide behind
  a green component run.
- Playwright needs a provisioned stack and a current `worker.zip`; the runbook
  is in `docs/testing.md`.
- The quality suite is deterministic but synthetic. A real-photo corpus remains
  future work.
- Test count is not a goal. The gates are the invariants, the contract drift
  checks and the E2E journey.
