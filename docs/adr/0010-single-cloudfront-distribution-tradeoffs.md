# 0010 — One CloudFront distribution and its trade-offs

- Status: Accepted
- Date: 2026-11-29

## Context

The site, API and outputs could use separate distributions. One distribution
gives same-origin URLs, one certificate, one set of response headers and one
invalidation command. Lambda Function URLs cannot be used as a custom origin
without OAC or a public auth type.

## Decision

Use one distribution with three origins and three behaviours: `/*` to S3 site,
`/api/*` to the Function URL with OAC, `/files/*` to the private outputs bucket
with OAC and a trusted key group. A CloudFront Function redirects `/` by
`Accept-Language` and rewrites directory paths; a second function strips
`/files` before S3.

## Consequences

- Same-origin frontend: no CORS in production, no separate DNS record.
- Distribution-level custom error handling maps **only** 404 responses to
  `/404.html` with status 404. A 403 mapping would also replace the API's
  `job_token_invalid` problem+json, so 403 stays unmapped. The S3 bucket policies
  grant `s3:ListBucket` to CloudFront, which makes missing objects return 404
  and still reach the branded page; unmatched API paths also receive that page.
  An expired or invalid signed download is rejected by CloudFront itself and
  returns its plain 403 response instead of HTML. The API re-signs on each click
  and URLs live 10 minutes; the behavior is documented rather than hidden.
- `/files/*` uses a zero-TTL cache policy. Downloads carry no extra query
  parameters; the worker stores `Content-Disposition: attachment; filename=...`
  as S3 object metadata, so CloudFront never has to forward a signed override
  query. Caching signed downloads is deliberately disabled.
- CloudFront Functions are versioned in Terraform and can be tested in a
  Phase 0 spike with the real distribution.
