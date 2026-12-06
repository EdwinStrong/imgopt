#!/usr/bin/env bash
# Build the OCR Lambda ZIP (bootstrap + native libraries + PP-OCRv6 small).
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$root"

mkdir -p build .local/ocr-out/lambda

if [[ ! -f .local/ocr-models/pp-ocrv6_small_det.onnx ||
      ! -f .local/ocr-models/pp-ocrv6_small_rec.onnx ||
      ! -f .local/ocr-models/ppocrv6_dict.txt ]]; then
  echo "Downloading PP-OCRv6 models (one-time)..."
  python scripts/ocr/fetch_models.py
fi

docker build --target lambda -f docker/ocr/Dockerfile -t imgopt-ocr-lambda-build .
docker rm -f imgopt-ocr-lambda-artifact >/dev/null 2>&1 || true
docker create --name imgopt-ocr-lambda-artifact imgopt-ocr-lambda-build >/dev/null
rm -rf .local/ocr-out/lambda/*
docker cp imgopt-ocr-lambda-artifact:/lambda/. .local/ocr-out/lambda/
docker rm imgopt-ocr-lambda-artifact >/dev/null

python scripts/ocr/package_lambda.py \
  --binary .local/ocr-out/lambda/bootstrap \
  --libs .local/ocr-out/lambda \
  --models .local/ocr-models \
  --size small \
  --out build/ocr.zip

ls -lh build/ocr.zip
