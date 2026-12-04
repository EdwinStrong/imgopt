# Bootstrap

One-time, local-state Terraform. It creates:

- the encrypted, versioned S3 bucket for remote state;
- the GitHub OIDC provider (unless `create_oidc_provider = false`);
- `imgopt-deploy-dev` (branch `main`), `imgopt-deploy-prod`
  (`production` environment) and `imgopt-plan` (manual plan from `main`)
  roles;
- the `imgopt-deploy-boundary` permissions boundary attached to the API and
  worker execution roles;
- the 5 USD AWS Budget.

The plan role trusts `ref:refs/heads/main` only, not pull requests. The
Terraform plan workflow runs from `main` and plans `main`; it never checks out
a pull request head. The role reads Terraform metadata, state and SSM, so it
must only run trusted code. Pull request CI validates Terraform without cloud
credentials. The role deliberately has no S3 object reads on uploads/outputs
and no DynamoDB item operations. The old `plan` environment is no longer used
and can be deleted.

Apply this bootstrap before merging a change that attaches the permissions
boundary to the environment roles. The environment apply will fail if the
boundary policy does not exist yet.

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
`AWS_DEPLOY_ROLE_PLAN` (the manual main plan role).

## Manual plan

Dispatch the plan from `main`:

```powershell
gh workflow run terraform-plan.yml `
  --repo EdwinStrong/imgopt `
  --ref main
```

The workflow prints the plan to the step summary. It never plans a pull
request head: the role reads Terraform state and SSM, so running untrusted
Terraform with it would expose secrets. Pull request CI checks `terraform fmt`
and `terraform validate` without cloud credentials.
