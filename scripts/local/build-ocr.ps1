#!/usr/bin/env pwsh
param(
    [switch]$NoCache
)

# Docker writes build progress to stderr. Windows PowerShell 5.1 treats that as
# a terminating error when ErrorActionPreference is Stop, so keep Continue and
# check $LASTEXITCODE explicitly after each native command.
$ErrorActionPreference = "Continue"
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
Set-Location $root

docker info *> $null
if ($LASTEXITCODE -ne 0) {
    throw "Docker Desktop is not running. Start it and try again."
}

New-Item -ItemType Directory -Force build | Out-Null

if (-not (Test-Path ".local/ocr-models/pp-ocrv6_small_det.onnx") -or
    -not (Test-Path ".local/ocr-models/pp-ocrv6_small_rec.onnx") -or
    -not (Test-Path ".local/ocr-models/ppocrv6_dict.txt")) {
    Write-Host "Downloading PP-OCRv6 models (one-time)..."
    python scripts/ocr/fetch_models.py
    if ($LASTEXITCODE -ne 0) { throw "OCR model download failed" }
}

$buildArgs = @(
    "build",
    "--target", "lambda",
    "-f", "docker/ocr/Dockerfile",
    "-t", "imgopt-ocr-lambda-build"
)
if ($NoCache) { $buildArgs += "--no-cache" }
$buildArgs += "."

docker @buildArgs
if ($LASTEXITCODE -ne 0) { throw "OCR Lambda image build failed" }

docker rm -f imgopt-ocr-lambda-artifact *> $null
docker create --name imgopt-ocr-lambda-artifact imgopt-ocr-lambda-build | Out-Null
if ($LASTEXITCODE -ne 0) { throw "could not create OCR artifact container" }

Remove-Item -Recurse -Force .local\ocr-out\lambda -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force .local\ocr-out\lambda | Out-Null
docker cp imgopt-ocr-lambda-artifact:/lambda/. .local/ocr-out/lambda/
docker rm imgopt-ocr-lambda-artifact | Out-Null

python scripts/ocr/package_lambda.py `
    --binary .local/ocr-out/lambda/bootstrap `
    --libs .local/ocr-out/lambda `
    --models .local/ocr-models `
    --size small `
    --out build/ocr.zip
if ($LASTEXITCODE -ne 0) { throw "OCR Lambda packaging failed" }

$zip = Get-Item "build/ocr.zip"
Write-Host ("Built {0} ({1:N0} bytes)" -f $zip.FullName, $zip.Length)
