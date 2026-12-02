#!/usr/bin/env bash
# Builds the Linux/arm64 Lambda artifact for the FastAPI API.
# Runs on Linux CI; on Windows use Docker or the GitHub workflow.
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
api="$root/apps/api"
out="$root/build"

cd "$api"
uv export --frozen --no-dev --no-emit-project --format requirements-txt -o requirements.txt
rm -rf "$out/api"
mkdir -p "$out/api"
uv pip install --target "$out/api/python" \
  --python-platform aarch64-unknown-linux-gnu \
  --python-version 3.14 \
  --only-binary :all: \
  -r requirements.txt

cp run.sh main.py "$out/api/"
cp -R src "$out/api/src"
chmod +x "$out/api/run.sh"

rm -f "$out/api.zip"
# Reproducible archive: a stable hash keeps Terraform from replacing the
# Lambda on deploys that did not touch the API sources.
python3 "$root/scripts/build/zip_tree.py" "$out/api" "$out/api.zip"
rm -rf "$out/api"
echo "Built $out/api.zip"
