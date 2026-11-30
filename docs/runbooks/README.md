# Runbooks

Operational procedures for the imgopt dev and prod environments. Commands assume
`AWS_PROFILE` is set and the repository is checked out.

| Runbook | When |
|---|---|
| [dlq-replay](dlq-replay.md) | A message reached the DLQ |
| [stuck-job](stuck-job.md) | The UI polls forever |
| [high-cost](high-cost.md) | Budget or cost anomaly |
| [turnstile-down](turnstile-down.md) | Turnstile/siteverify failures |
| [cloudfront-5xx](cloudfront-5xx.md) | CloudFront or Function URL errors |
| [rotate-cloudfront-key](rotate-cloudfront-key.md) | Signed URL key rotation |
