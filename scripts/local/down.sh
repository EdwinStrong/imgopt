#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$root"

volumes=false
for arg in "$@"; do
  case "$arg" in
    --volumes|-v) volumes=true ;;
    *) echo "Unknown argument: $arg" >&2; exit 2 ;;
  esac
done

if $volumes; then
  read -r -p "This deletes local Floci state. Continue? [y/N] " answer
  case "$answer" in
    y|Y|yes|YES) ;;
    *) echo "Cancelled."; exit 0 ;;
  esac
fi

docker compose down
if $volumes; then
  docker compose down -v
  rm -rf .local/floci .local/state.json
  echo "Removed local Floci state. CloudFront keys were kept."
fi
