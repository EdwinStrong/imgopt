#!/usr/bin/env bash
# Loads the repo `.env` into the current shell without printing it.
# Usage: source scripts/dev/load-env.sh
set -a
# shellcheck disable=SC1091
source "$(git rev-parse --show-toplevel)/.env"
set +a

export TF_VAR_domain_name="${DOMAIN_NAME}"
export TF_VAR_zone_name="${ZONE_NAME}"
export TF_VAR_project_name="${PROJECT_NAME}"
export TF_VAR_environment="${ENVIRONMENT}"
export TF_VAR_cloudflare_account_id="${CLOUDFLARE_ACCOUNT_ID}"
export TF_VAR_cloudflare_zone_id="${CLOUDFLARE_ZONE_ID}"
export TF_VAR_github_owner="${GITHUB_OWNER}"
export TF_VAR_github_repo="${GITHUB_REPO}"
export TF_VAR_budget_alert_email="${BUDGET_ALERT_EMAIL}"
export TF_VAR_alert_email="${BUDGET_ALERT_EMAIL}"
