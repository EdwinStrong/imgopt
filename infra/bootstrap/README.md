# Bootstrap

One-time, local-state Terraform. It creates:

- the encrypted, versioned S3 bucket for remote state;
- the GitHub OIDC provider (unless `create_oidc_provider = false`);
- `imgopt-deploy-dev` (branch `main`), `imgopt-deploy-prod`
  (`production` environment) and read-only `imgopt-plan` (`pull_request`)
  roles;
- the 5 USD AWS Budget.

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

The numeric IDs are required for repositories created after 2026-07-15: GitHub
signs OIDC tokens with the immutable subject
`repo:OWNER@OWNER_ID/REPO@REPO_ID:...`, and the trust policies must match it.
Fetch them with `gh api users/<owner> --jq .id` and
`gh api repos/<owner>/<repo> --jq .id`. For older repositories that still use
`repo:OWNER/REPO:...`, leave both variables unset.

Then initialize an environment with its remote backend:

```powershell
cd ../envs/dev
terraform init `
  -backend-config="bucket=imgopt-tfstate-<account-id>" `
  -backend-config="key=envs/dev/terraform.tfstate" `
  -backend-config="region=us-east-1"
```

The state bucket name is an output. Copy the dev/prod role ARNs into the
repository variables `AWS_DEPLOY_ROLE_DEV`, `AWS_DEPLOY_ROLE_PROD` and
`AWS_DEPLOY_ROLE_PLAN` (the read-only PR plan role).
