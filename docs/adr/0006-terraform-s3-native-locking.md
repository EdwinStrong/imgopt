# 0006 — Terraform state in S3 with native locking

- Status: Accepted
- Date: 2026-11-29

## Decision

Use an S3 backend with `use_lockfile = true` (Terraform 1.10+). The state bucket
is created once by `infra/bootstrap` with versioning, SSE-S3, public access
blocked and a TLS-only policy. No DynamoDB lock table.

## Consequences

- One fewer resource and one fewer failure mode.
- Locking depends on S3 conditional writes; the bucket must not use an
  eventually consistent store.
- The state bucket name is account-specific, so the backend is configured with
  `-backend-config` rather than hard-coded in the repository.
- The bootstrap stack intentionally keeps local state; it creates the bucket
  that every later stack uses.
