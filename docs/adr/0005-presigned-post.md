# 0005 — Direct S3 upload with a presigned POST

- Status: Accepted
- Date: 2026-11-29

## Context

Uploading through the API Lambda would consume Lambda time and memory for the
whole file, and the 25 MB limit would be bound by the API timeout. S3 accepts
the file directly and emits an event when it lands.

## Decision

`POST /api/v1/uploads` creates a `pending_upload` job and returns a presigned
POST policy with an exact key, exact `Content-Type`, `success_action_status=204`
and a `content-length-range`. The browser uploads with XHR so it can show real
progress and abort. The object key is `uploads/{jobId}/original`.

## Consequences

- The API stays small and fast; the file never crosses the Lambda.
- A malformed or unexpected object still triggers the worker, which validates
  magic bytes, size and dimensions; the upload ticket is not a security boundary.
- S3 CORS must allow the production origin and localhost.
- Keys have no extension, so the worker's `Content-Type` is authoritative.
