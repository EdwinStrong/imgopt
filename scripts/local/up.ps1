#!/usr/bin/env pwsh
param(
    [switch]$SkipWeb,
    [switch]$SkipWorker,
    [switch]$SkipOcr,
    [switch]$NoOpen
)

# Docker and pnpm write progress to stderr. Windows PowerShell 5.1 treats that
# as a terminating error when ErrorActionPreference is Stop, so keep Continue
# and check $LASTEXITCODE explicitly after each native command.
$ErrorActionPreference = "Continue"
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
Set-Location $root

docker info *> $null
if ($LASTEXITCODE -ne 0) {
    throw "Docker Desktop is not running. Start it and try again."
}

if (-not (Test-Path ".env.local")) {
    Copy-Item ".env.local.example" ".env.local"
    Write-Host "Created .env.local from .env.local.example"
}

if (-not $SkipWeb) {
    if (-not (Test-Path "node_modules")) {
        pnpm install --frozen-lockfile
        if ($LASTEXITCODE -ne 0) { throw "pnpm install failed" }
    }
    pnpm --filter "@imgopt/web" build
    if ($LASTEXITCODE -ne 0) { throw "web build failed" }
}

if (-not $SkipWorker) {
    & "$root/scripts/local/build-worker.ps1"
    if (-not $?) { throw "worker build failed" }
}

if (-not $SkipOcr) {
    & "$root/scripts/local/build-ocr.ps1"
    if (-not $?) { throw "OCR build failed" }
}

docker compose up -d --build floci api edge
if ($LASTEXITCODE -ne 0) { throw "docker compose up failed" }

Write-Host "Provisioning local AWS resources..."
docker compose --profile tools run --rm --build provision
if ($LASTEXITCODE -ne 0) { throw "provisioning failed" }

$deadline = (Get-Date).AddMinutes(2)
do {
    try {
        $health = Invoke-RestMethod -Uri "http://localhost:8080/healthz" -TimeoutSec 3
        if ($health.status -eq "ok") { break }
    } catch {
        Start-Sleep -Seconds 2
    }
} while ((Get-Date) -lt $deadline)

Write-Host ""
Write-Host "imgopt local is ready: http://localhost:8080"
Write-Host "Logs: docker compose logs -f edge api floci"
Write-Host "Stop: .\scripts\local\down.ps1"
if (-not $NoOpen) {
    Start-Process "http://localhost:8080"
}
