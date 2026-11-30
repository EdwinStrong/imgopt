# 0001 — CloudFront OAC in front of a Lambda Function URL

- Status: Accepted
- Date: 2026-11-29

## Context

API Gateway has no free tier for this project's traffic pattern. CloudFront must
front the API so the frontend can use a same-origin `/api/*` path and so the
distribution can share TLS, caching and response headers.

## Decision

Use a Lambda Function URL with `authorization_type = "AWS_IAM"` and a CloudFront
origin access control of type `lambda`. CloudFront signs origin requests; the
Function URL is not public.

Browsers send `x-amz-content-sha256` on the JSON `POST /api/v1/uploads`. The
frontend computes it with `crypto.subtle.digest` before the request. The header
is part of the OAC contract, not a business field.

## Consequences

- No API Gateway cost and one fewer hop than API Gateway + Lambda.
- The frontend must hash the request body; non-secure contexts fail with a clear
  error instead of silently omitting the header.
- A Phase 0 spike must confirm the exact OAC + POST behaviour in the account.
  If it fails, the fallback is a Function URL with `AuthType=NONE` protected by a
  secret origin header checked at CloudFront, documented as a downgrade.
