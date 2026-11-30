# Uploads the CloudFront private key to SSM. Terraform references the parameter
# by name but never reads its value, so the key stays out of state.
#
# Usage:
#   . .\scripts\dev\load-env.ps1
#   .\scripts\deploy\bootstrap\upload-secrets.ps1 -Environment dev

param(
  [ValidateSet("dev", "prod")]
  [string]$Environment = "dev",
  [string]$Region = "us-east-1"
)

$ErrorActionPreference = "Stop"
$root = (Resolve-Path (Join-Path $PSScriptRoot "../../..")).Path
$key = Join-Path $root ".secrets\cloudfront_private_key.pem"
$name = "/imgopt/$Environment/cloudfront/private_key"

if (-not (Test-Path $key)) {
  throw "Missing $key. Run: uv run --project apps/api python scripts/deploy/bootstrap/cloudfront-key.py"
}

aws ssm put-parameter `
  --region $Region `
  --name $name `
  --type SecureString `
  --value file://$key `
  --overwrite | Out-Null

Write-Host "Stored $name in SSM ($Region)."
