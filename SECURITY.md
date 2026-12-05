# Security policy

imgopt is a no-account image optimizer and OCR tool. The access token returned
when a job is created is the only credential for reading it, and files are
deleted within 72 hours.

## Reporting

Do not open a public issue for a vulnerability. Email
`hola@edwinpacheco.me` with a description and, if possible, a minimal
reproduction. You will get an acknowledgement within 72 hours.

## Design rules

- Buckets are private; CloudFront uses OAC. No S3 website hosting.
- Uploads use a closed presigned POST policy and are re-encoded by the worker;
  the original is never served. OCR uploads use the same policy and only expose
  the derived Markdown/JSON.
- The OCR copy panel reads `document.md` through the API; the route validates the
  access token bound to the job and returns `410` for expired or missing
  artifacts. Downloads use the same 10-minute signed URLs.
- Job reads require an HMAC access token bound to the job id and expiry; the UUID
  alone is not a credential. Missing or invalid tokens return `403`
  `job_token_invalid`.
- Turnstile is verified server-side, fails closed, and has a 3 s timeout.
- CloudFront maps only `404` to the static page, so API `problem+json` responses
  (including `403 job_token_invalid`) pass through unchanged. Business errors
  avoid `404` for that reason.
- Signed downloads expire in 10 minutes and are not cached.
- Secrets live in SSM; CloudFront's private key never enters Terraform state.
- Logs contain request id, route template, status and duration only. They never
  contain tokens, IPs, filenames, job ids or bodies.
- Runtime IAM roles are scoped to the project's tables, buckets, queues and SSM
  path. The OCR role reads `ocr/uploads/*`, writes `outputs/ocr/*` and cannot
  read image variants. The GitHub deploy roles are account-level because
  Terraform creates those resources, but their trust is restricted to this
  repository and, for production, the `production` environment.
- IAM roles are deployed with GitHub OIDC; no long-lived AWS keys are stored in
  GitHub.

## Supported versions

Only the `main` branch and the latest tagged release are supported.
