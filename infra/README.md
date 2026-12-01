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
     -var="github_owner=EdwinStrong" `
     -var="github_repo=imgopt" `
     -var="github_owner_id=133976942" `
     -var="github_repo_id=1479515269" `
     -var="budget_alert_email=you@example.com"
   ```

   Repositories created after 2026-07-15 must pass `github_owner_id` and
   `github_repo_id`: GitHub then emits OIDC subjects in the immutable
   `repo:OWNER@OWNER_ID/REPO@REPO_ID:...` form. Read both IDs with
   `gh api users/<owner> --jq .id` and `gh api repos/<owner>/<repo> --jq .id`;
   omit the variables only for older repositories that still use
   `repo:OWNER/REPO:...`.

   Copy `state_bucket`, `deploy_role_dev` and `deploy_role_prod` into GitHub
   repository variables (`TF_STATE_BUCKET`, `AWS_DEPLOY_ROLE_DEV`,
   `AWS_DEPLOY_ROLE_PROD`).

2. **Generate the CloudFront signing key**

   ```powershell
   uv run --project apps/api python scripts/deploy/bootstrap/cloudfront-key.py
   ```

   The public pem is committed; the private key is written to `.secrets/`.
   Upload it once:

   ```powershell
   . .\scripts\dev\load-env.ps1
   .\scripts\deploy\bootstrap\upload-secrets.ps1 -Environment dev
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
- Zone > Zone WAF > Edit
- Account > Turnstile > Edit

The rate-limit rule requires the Zone WAF permission. The token should be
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
| dev | `imgopt-dev.edwinpacheco.me` | `envs/dev/terraform.tfstate` | `turnstile_manage = true`, 24 h TTL |
| prod | `img.edwinpacheco.me` | `envs/prod/terraform.tfstate` | deletion protection on DynamoDB, production approval |

`manage_zone_settings` defaults to `false` because the Cloudflare zone is shared
with the portfolio. The individual SSL/TLS settings can be opted in per zone.

## Local Terraform (Floci)

`infra/local` applies the `jobs`, `keys` and `worker` modules against Floci on
`http://localhost:4566`. It uses the AWS provider `~> 5.100` on purpose: provider
6.23+ reads S3 bucket tags through S3 Control, which Floci cannot address because
the SDK adds the account ID as a host label.

Terraform 1.10+ must be on `PATH` (`winget install --id Hashicorp.Terraform -e`
on Windows, `brew install terraform` on macOS). Floci must be running, and
`build/worker.zip` and `.local/keys/public.pem` must exist. `up.ps1` creates both,
or on a clean state:

```powershell
docker compose up -d floci
.\scripts\local\build-worker.ps1
docker compose --profile tools run --rm --build provision --keys-only
```

`--keys-only` writes only `.local/keys/`; it does not create AWS resources. Then:

```powershell
terraform -chdir=infra/local init
terraform -chdir=infra/local apply -auto-approve
terraform -chdir=infra/local plan -detailed-exitcode   # 0 means no changes
terraform -chdir=infra/local destroy -auto-approve
```

The local module sets `force_destroy = true` on the uploads and outputs buckets,
so `destroy` removes their objects. Production environments keep the default
`false`.

The local stack is separate from `envs/dev` and `envs/prod`: no remote state, no
Cloudflare provider, no ACM and no DNS. The request flow and resource inventory
are in [`docs/architecture/local-stack.md`](../docs/architecture/local-stack.md).

For a smoke test that does not collide with the resources created by
`scripts/local/provision.py`, pass a different environment name:

```powershell
terraform -chdir=infra/local apply -auto-approve -var environment=tf
terraform -chdir=infra/local plan -detailed-exitcode -var environment=tf
terraform -chdir=infra/local destroy -auto-approve -var environment=tf
```

## What is intentionally absent

No API Gateway, WAF, NAT Gateway, VPC, RDS, ECR, Secrets Manager or provisioned
concurrency. CloudFront has no WAF; Cloudflare is the edge filter. CloudWatch is
used for alarms and logs but is not drawn in the request-flow diagram.
