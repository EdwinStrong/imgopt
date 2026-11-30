# 0009 — Framework-free application layer

- Status: Accepted
- Date: 2026-11-29

## Context

The API has three use cases now, but the portfolio value is in showing a
dependency rule that is enforced, not just written in a README. Coupling
handlers to `Depends` or boto3 makes the domain impossible to test without a web
framework or AWS.

## Decision

Layers are `adapters → application → domain`. `domain` and `application` may not
import FastAPI, Starlette, boto3, botocore, httpx or Powertools. Use cases receive
ports by constructor; `bootstrap.py` is the only composition root. `import-linter`
runs in CI and fails the build if the direction is broken.

## Consequences

- Domain and application tests run in milliseconds with fakes.
- The worker is a separate Rust implementation of the same contracts, not a
  Python import.
- Adding a framework or an AWS SDK to the core fails CI immediately.
- There is a small amount of mapping code between Pydantic schemas and domain
  objects; that boundary is intentional.
