# Security policy

imgopt is a no-account image optimizer and OCR tool. The access token returned
when a job is created is the only credential for reading it, and files are
deleted within 72 hours at most.

## Reporting

Do not open a public issue for a vulnerability. Email
`edwinpacheco888@gmail.com` with a description and, if possible, a minimal
reproduction. You will get an acknowledgement within 72 hours.

## Supported versions

Only the `main` branch and the latest tagged release are supported.

## Security model

Private buckets with OAC, closed presigned uploads, HMAC job tokens, 10-minute
signed URLs, fail-closed Turnstile, and no PII in logs. The full controls, IAM
scoping and residual risks are in
[`ARCHITECTURE.md` section 8](ARCHITECTURE.md#8-security-and-trust-boundaries) and
[`infra/README.md`](infra/README.md).

OCR artifacts are private too: the copy panel reads them through the API with
the job access token, and downloads use signed URLs.
