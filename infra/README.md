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
   `AWS_DEPLOY_ROLE_PROD`). Store the alert address as the `ALERT_EMAIL`
   Actions secret, not a variable.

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
   bash scripts/local/build-ocr.sh
   ```

   All three are built on Linux in CI. The API zip must contain `run.sh` with the
   executable bit; the worker zip contains the arm64 `bootstrap` binary; the OCR
   zip contains the x86_64 `bootstrap`, PDFium, ONNX Runtime and the PP-OCRv6
   model set.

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

## GitHub production environment

Create a `production` environment. Allow the `main` branch and `v*` tags in its
deployment branch and tag policy: release workflows run on the tag ref, so a
main-only policy blocks production releases. Both `release.yml` jobs that can
assume the production role ask for approval.

Required reviewers are only available on public repositories for the Free, Pro
and Team plans; add them once the repository is public. Do not enable
`prevent_self_review` unless a second reviewer is available.

Keep Cloudflare production credentials in the environment scope. Dev uses the
repository-level secrets; environment secrets with the same names override them
for production.

## Cloudflare token

Create a scoped token with:

- Zone > Zone > Read
- Zone > DNS > Edit
- Zone > Zone WAF > Edit
- Zone > Transform Rules > Edit
- Account > Rulesets > Read
- Account > Turnstile > Edit

The rate-limit rule requires the Zone WAF permission. The origin-auth rule
requires Zone Transform Rules > Edit; the provider also reads the account
rulesets, hence Account > Rulesets > Read. The token should be scoped to the
`edwinpacheco.me` zone except Turnstile and account rulesets, which are
account-level. The Free plan permits one rate-limit rule per zone; remove an
existing rule before applying if the zone already has one.

Before the first apply that creates the origin-auth rule, check whether the
zone already has a request-header transform entrypoint:

```powershell
curl.exe -sS -H "Authorization: Bearer $env:CLOUDFLARE_API_TOKEN" `
  "https://api.cloudflare.com/client/v4/zones/$env:CLOUDFLARE_ZONE_ID/rulesets/phases/http_request_late_transform/entrypoint"
```

A `200` means the ruleset exists. Import it into
`module.dns.cloudflare_ruleset.origin_auth` and merge its existing rules into
the Terraform `rules` list before applying; otherwise Terraform would replace
them.

## Origin authentication

Cloudflare is the only edge that knows the origin secret:

1. The Cloudflare Transform Rule adds `X-Imgopt-Origin-Auth` to `/api/*` on the
   imgopt hostname. The rule is scoped to that hostname, so the shared portfolio
   zone is untouched.
2. The CloudFront Function `origin_auth` validates the header and returns
   `403 application/problem+json` before invoking Lambda when it is missing or
   wrong. Direct CloudFront access has no secret.
3. The API middleware validates the same header again. It is the trust boundary
   if the function association or rule is ever removed by mistake.

The API trusts only the Cloudflare-controlled `CF-Connecting-IP` header for the
client address and fails closed with `400 invalid_client_ip` when it is missing
or malformed. `X-Forwarded-For` and `CloudFront-Viewer-Address` are not trusted.

The secret is generated by Terraform (`random_password`, 64 alphanumeric
characters), stored as SSM SecureString `/imgopt/<env>/origin/secret`, and
reused in the Cloudflare rule and the CloudFront Function. It therefore appears
in the encrypted Terraform state and in the deployed function code; this is the
same trade-off as the Turnstile secret.

To rotate it:

```powershell
cd infra/envs/dev
terraform apply -replace="module.dns.random_password.origin_secret"
```

Terraform updates SSM, the Cloudflare rule and the CloudFront Function, but the
API caches SSM values per execution environment. Force a cold start afterwards
or old instances will keep rejecting the new header until they are recycled:

```powershell
aws lambda update-function-configuration `
  --function-name imgopt-api-dev `
  --region us-east-1 `
  --description "origin secret rotation 2026-12-05"
```

## State and secrets

- State: `imgopt-tfstate-<account>`; versioned, SSE-S3, public access blocked.
- Turnstile secret: created by Terraform and stored as a SecureString. It is also
  in the encrypted state; this is a documented trade-off.
- Origin secret: created by Terraform and stored as SSM SecureString
  `/imgopt/<env>/origin/secret`. It is also in the state and the CloudFront
  Function code; rotate it with the procedure above.
- Job access token secret: created by Terraform as `random_password.job_token`,
  stored as SSM SecureString `/imgopt/<env>/job-token/secret`, and present in the
  encrypted state. Rotating it invalidates every live job token: run
  `terraform apply -replace="module.api.random_password.job_token"` from
  `infra/envs/dev`, then force a cold start with the command above.
- CloudFront private key: **never** in Terraform. The public pem is committed and
  the private key lives in SSM `/imgopt/<env>/cloudfront/private_key`.
- The API reads these parameters at runtime with a role scoped to
  `/imgopt/<env>/*`.

## Residual risks

These findings are accepted, not fixed, in the current hardening plan:

| Risk | Decision | Reason | Review when |
|---|---|---|---|
| State on SSE-S3, not a CMK | Accepted | The bucket is private and versioned; a CMK adds a state-lockout path | Managed-key encryption is required or state leaves the dedicated bucket |
| Deploy role can manage all CloudFront and ACM resources in the account | Accepted for now | CloudFront create/list and ACM request APIs do not support resource-level permissions | imgopt moves to a dedicated AWS account |
| Cloudflare token covers the shared `edwinpacheco.me` zone | Accepted for now | imgopt lives on a subdomain of the portfolio zone | imgopt moves to a dedicated zone or domain |
| No AWS WAF on CloudFront | Accepted | Fixed cost and managed rules; Cloudflare already filters normal traffic | Abuse incidents occur or the budget allows it |
| Full CSP in `<meta>`, not a header | Accepted | Hashes are generated at build; a static CloudFront header drifts | Astro can emit per-build headers or the site moves to a server |
| OCR role access to `ocr/uploads/*` and `outputs/ocr/*` | Accepted | The worker needs per-job read/write; IAM cannot filter by dynamic prefix | An STS session with a per-job policy becomes possible |
| API and OCR without reserved concurrency | Accepted | The account limit is 10; reserving would leave the unreserved pool below the minimum | The concurrency quota is increased |
| `x-amzn-*` and `via: cloudfront` visible | Accepted | Added by the platform; hiding them is not a real barrier | The edge is migrated |

## Environments

| Env | Domain | State key | Notes |
|---|---|---|---|
| dev | `imgopt-dev.edwinpacheco.me` | `envs/dev/terraform.tfstate` | `turnstile_manage = true`, OCR enabled, 24 h job TTL |
| prod | `img.edwinpacheco.me` | `envs/prod/terraform.tfstate` | deletion protection on DynamoDB, production approval, `enable_ocr = false` |

Dev creates the separate OCR table, queue, DLQ and Lambda. The deployed OCR
Lambda uses the account's 3,008 MB cap and two page workers; the 8,846 MB /
five-worker profile is the measured production target. Prod keeps OCR off until
the AWS gate and licensing review are complete.

`manage_zone_settings` defaults to `false` because the Cloudflare zone is shared
with the portfolio. The individual SSL/TLS settings can be opted in per zone.

## Local Terraform (Floci)

`infra/local` applies the `jobs`, `keys` and `worker` modules against Floci on
`http://localhost:4566`. The OCR table, queues and Lambda are provisioned by
`scripts/local/provision.py`, not by this local root. It uses the AWS provider
`~> 5.100` on purpose: provider 6.23+ reads S3 bucket tags through S3 Control,
which Floci cannot address because the SDK adds the account ID as a host label.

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
