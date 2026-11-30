# 0002 — Lambda Web Adapter instead of Mangum

- Status: Accepted
- Date: 2026-11-29

## Context

The API is a normal FastAPI application. Mangum translates API Gateway events,
but this project uses a Function URL and CloudFront OAC. Lambda Web Adapter runs
the same `uvicorn` process locally and on Lambda and supports streaming.

## Decision

Package FastAPI as a Linux/arm64 zip with the official Lambda Web Adapter layer
v30. `run.sh` starts `uvicorn` with the app factory on `$PORT`, sets
`AWS_LWA_READINESS_CHECK_PATH=/healthz`, and uses `AWS_LAMBDA_EXEC_WRAPPER`.

## Consequences

- Local development uses the same ASGI app and route code.
- The artifact must preserve the executable bit on `run.sh`; it is built on
  Linux in CI, never zipped from Windows.
- The adapter layer is an external dependency pinned by ARN and region.
- Cold starts include uvicorn and dependency imports; the spike measures them.
