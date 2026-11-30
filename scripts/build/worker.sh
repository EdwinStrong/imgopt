#!/usr/bin/env bash
# Builds the arm64 Rust Lambda artifact. Requires cargo-lambda and Zig.
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
worker="$root/services/worker"
out="$root/build"
mkdir -p "$out"

cd "$worker"
cargo lambda build --release --arm64 --package imgopt-lambda --output-format zip

zip_path="$(find target/lambda -name 'bootstrap.zip' -type f | head -n 1)"
if [[ -z "${zip_path}" ]]; then
  echo "cargo lambda did not produce bootstrap.zip" >&2
  exit 1
fi

cp "$zip_path" "$out/worker.zip"
echo "Built $out/worker.zip from $zip_path"
