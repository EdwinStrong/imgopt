#!/usr/bin/env bash
# Loads the repo `.env` into the current shell without printing it.
# Usage: source scripts/dev/load-env.sh
set -a
# shellcheck disable=SC1091
source "$(git rev-parse --show-toplevel)/.env"
set +a

# Shared Cloudflare/account values only. Domain and environment defaults live in
# infra/envs/*/variables.tf or terraform.tfvars so dev cannot point at prod.
export TF_VAR_cloudflare_account_id="${CLOUDFLARE_ACCOUNT_ID}"
export TF_VAR_cloudflare_zone_id="${CLOUDFLARE_ZONE_ID}"
export TF_VAR_github_owner="${GITHUB_OWNER}"
export TF_VAR_github_repo="${GITHUB_REPO}"
export TF_VAR_budget_alert_email="${BUDGET_ALERT_EMAIL}"
export TF_VAR_alert_email="${BUDGET_ALERT_EMAIL}"
export TF_VAR_turnstile_manage="${TURNSTILE_MANAGE_IN_TERRAFORM}"
export TF_VAR_rate_limit_enabled="${CLOUDFLARE_RATE_LIMIT_ENABLED}"
export TF_VAR_rate_limit_requests="${CLOUDFLARE_RATE_LIMIT_REQUESTS}"
export TF_VAR_rate_limit_period_seconds="${CLOUDFLARE_RATE_LIMIT_PERIOD_SECONDS}"
export TF_VAR_rate_limit_mitigation_seconds="${CLOUDFLARE_RATE_LIMIT_MITIGATION_SECONDS}"
