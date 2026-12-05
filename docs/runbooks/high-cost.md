# High cost

The guardrails are a 5 USD AWS Budget, the account Lambda concurrency limit and
a 1–2 day S3 lifecycle. If an alert fires:

1. Open Cost Explorer for the current month and group by service.
2. Check the usual suspects:
   - Lambda GB-seconds: worker memory 3008 MB and long AVIF encodes;
   - CloudFront data transfer: downloads and cache misses;
   - S3: forgotten multipart uploads or lifecycle not applied;
   - DynamoDB: unexpected scans (the API only uses GetItem/PutItem/UpdateItem).
3. Confirm neither function reserves concurrency (the default):

   ```bash
   aws lambda get-function-concurrency --function-name imgopt-api-prod
   aws lambda get-function-concurrency --function-name imgopt-worker-prod
   ```

4. If the spike is abuse, lower `rate_limit_per_hour`, tighten the Cloudflare
   rule, or disable uploads with `rate_limit_enabled = false` (Cloudflare) plus an
   app-level `RATE_LIMIT_PER_HOUR=0` deploy.

Never remove the budget or lifecycle as a quick fix. Record the cause in the
incident note and adjust the guardrail in Terraform.
