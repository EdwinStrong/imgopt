# Loads the repo `.env` into the current PowerShell session without printing it.
# Also maps the shared names to the TF_VAR_* variables Terraform expects.
#
# Usage:  . .\scripts\dev\load-env.ps1

$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$envFile = Join-Path $root ".env"

if (-not (Test-Path $envFile)) {
  throw "No .env found at $envFile. Copy .env.example first."
}

foreach ($line in Get-Content $envFile) {
  $trimmed = $line.Trim()
  if (-not $trimmed -or $trimmed.StartsWith("#")) { continue }
  $idx = $trimmed.IndexOf("=")
  if ($idx -lt 1) { continue }
  $name = $trimmed.Substring(0, $idx).Trim()
  $value = $trimmed.Substring($idx + 1).Trim()
  if ($value.Length -ge 2 -and (($value.StartsWith('"') -and $value.EndsWith('"')) -or ($value.StartsWith("'") -and $value.EndsWith("'")))) {
    $value = $value.Substring(1, $value.Length - 2)
  }
  Set-Item -Path "Env:$name" -Value $value
}

# Terraform reads TF_VAR_* only; keep a single source of truth in `.env` for the
# shared Cloudflare/account values. Domain and environment defaults live in
# infra/envs/*/variables.tf or terraform.tfvars so dev cannot point at prod.
$env:TF_VAR_cloudflare_account_id = $env:CLOUDFLARE_ACCOUNT_ID
$env:TF_VAR_cloudflare_zone_id = $env:CLOUDFLARE_ZONE_ID
$env:TF_VAR_github_owner = $env:GITHUB_OWNER
$env:TF_VAR_github_repo = $env:GITHUB_REPO
$env:TF_VAR_budget_alert_email = $env:BUDGET_ALERT_EMAIL
$env:TF_VAR_alert_email = $env:BUDGET_ALERT_EMAIL
$env:TF_VAR_turnstile_manage = $env:TURNSTILE_MANAGE_IN_TERRAFORM
$env:TF_VAR_rate_limit_enabled = $env:CLOUDFLARE_RATE_LIMIT_ENABLED
$env:TF_VAR_rate_limit_requests = $env:CLOUDFLARE_RATE_LIMIT_REQUESTS
$env:TF_VAR_rate_limit_period_seconds = $env:CLOUDFLARE_RATE_LIMIT_PERIOD_SECONDS
$env:TF_VAR_rate_limit_mitigation_seconds = $env:CLOUDFLARE_RATE_LIMIT_MITIGATION_SECONDS

Write-Host "Loaded $envFile (values hidden)."
