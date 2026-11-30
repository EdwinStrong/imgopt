# Security policy

imgopt is a no-account image optimizer. The job UUID is the only credential for a
job, and files are deleted within 24 hours.

## Reporting

Do not open a public issue for a vulnerability. Email
`hola@edwinpacheco.me` with a description and, if possible, a minimal
reproduction. You will get an acknowledgement within 72 hours.

## Design rules

- Buckets are private; CloudFront uses OAC. No S3 website hosting.
- Uploads use a closed presigned POST policy and are re-encoded by the worker;
  the original is never served.
- Turnstile is verified server-side, fails closed, and has a 3 s timeout.
- The API never returns a 403/404 for a business error (CloudFront maps 403 to
  the static 404 page).
- Signed downloads expire in 10 minutes and are not cached.
- Secrets live in SSM; CloudFront's private key never enters Terraform state.
- Logs contain request id, route, status, duration and job id only. They never
  contain tokens, IPs, filenames or bodies.
- Runtime IAM roles are scoped to the project's table, buckets, queue and SSM
  path. The GitHub deploy roles are account-level because Terraform creates
  those resources, but their trust is restricted to this repository and, for
  production, the `production` environment.
- IAM roles are deployed with GitHub OIDC; no long-lived AWS keys are stored in
  GitHub.

## Supported versions

Only the `main` branch and the latest tagged release are supported.
