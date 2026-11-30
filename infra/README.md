# Infrastructure

Terraform 1.10+ with an S3 backend and native locking. Everything is in
`infra/`; the only manual steps are account bootstrap and the CloudFront private
key.

## Apply order

1. **Bootstrap (once, local state)**

   ```powershell
   cd infra/bootstrap
   terraform init
   terraform apply `
     -var="github_owner=edwinpacheco" `
     -var="github_repo=imgopt" `
     -var="budget_alert_email=you@example.com"
   ```

   Copy `state_bucket`, `deploy_role_dev` and `deploy_role_prod` into GitHub
   repository variables (`TF_STATE_BUCKET`, `AWS_DEPLOY_ROLE_DEV`,
   `AWS_DEPLOY_ROLE_PROD`).

2. **Generate the CloudFront signing key**

   ```powershell
   uv run --project apps/api python scripts/bootstrap/cloudfront-key.py
   ```

   The public pem is committed; the private key is written to `.secrets/`.
   Upload it once:

   ```powershell
   . .\scripts\dev\load-env.ps1
   .\scripts\bootstrap\upload-secrets.ps1 -Environment dev
   ```

3. **Build artifacts**

   ```bash
   bash scripts/build/api.sh
   bash scripts/build/worker.sh
   ```

   Both are built on Linux in CI. The API zip must contain `run.sh` with the
   executable bit; the worker zip contains the arm64 `bootstrap` binary.

4. **Apply an environment**

   ```powershell
   cd infra/envs/dev
   terraform init `
     -backend-config="bucket=$env:TF_STATE_BUCKET" `
     -backend-config="key=envs/dev/terraform.tfstate" `
     -backend-config="region=us-east-1"
   terraform apply
   ```

   Required environment variables: `CLOUDFLARE_API_TOKEN`,
   `TF_VAR_cloudflare_account_id`, `TF_VAR_cloudflare_zone_id` and optionally
   `TF_VAR_alert_email`.

## Cloudflare token

Create a scoped token with:

- Zone > Zone > Read
- Zone > DNS > Edit
- Zone > Zone Rulesets > Edit
- Account > Turnstile > Edit

The rate-limit rule requires the Zone Rulesets permission. The token should be
scoped to the `edwinpacheco.me` zone except Turnstile, which is account-level.
The Free plan permits one rate-limit rule per zone; remove an existing rule
before applying if the zone already has one.

## State and secrets

- State: `imgopt-tfstate-<account>`; versioned, SSE-S3, public access blocked.
- Turnstile secret: created by Terraform and stored as a SecureString. It is also
  in the encrypted state; this is a documented trade-off.
- CloudFront private key: **never** in Terraform. The public pem is committed and
  the private key lives in SSM `/imgopt/<env>/cloudfront/private_key`.
- The API reads both parameters at runtime with a role scoped to
  `/imgopt/<env>/*`.

## Environments

| Env | Domain | State key | Notes |
|---|---|---|---|
| dev | `dev.img.edwinpacheco.me` | `envs/dev/terraform.tfstate` | `turnstile_manage = true`, 24 h TTL |
| prod | `img.edwinpacheco.me` | `envs/prod/terraform.tfstate` | deletion protection on DynamoDB, production approval |

`manage_zone_settings` defaults to `false` because the Cloudflare zone is shared
with the portfolio. The individual SSL/TLS settings can be opted in per zone.

## What is intentionally absent

No API Gateway, WAF, NAT Gateway, VPC, RDS, ECR, Secrets Manager or provisioned
concurrency. CloudFront has no WAF; Cloudflare is the edge filter. CloudWatch is
used for alarms and logs but is not drawn in the request-flow diagram.
