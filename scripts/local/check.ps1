#!/usr/bin/env pwsh
param()

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
Set-Location $root

Write-Host "Docker:"
docker info --format '  server {{.ServerVersion}} ({{.OSType}})' 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "  engine not running"
    exit 1
}

Write-Host "Compose:"
docker compose ps

Write-Host "Floci:"
try {
    $health = Invoke-RestMethod -Uri "http://localhost:4566/_floci/health" -TimeoutSec 3
    Write-Host ("  {0} {1}" -f $health.status, $health.version)
} catch {
    Write-Host "  unreachable"
}

Write-Host "Edge:"
try {
    $edge = Invoke-RestMethod -Uri "http://localhost:8080/healthz" -TimeoutSec 3
    Write-Host ("  {0}" -f $edge.status)
} catch {
    Write-Host "  unreachable"
}

Write-Host "Terraform:"
$terraform = Get-Command terraform -ErrorAction SilentlyContinue
if ($terraform) {
    Write-Host ("  " + (terraform version | Select-Object -First 1))
} else {
    Write-Host "  not installed (optional; see docs/local-cloud.md)"
}

Write-Host "Resources:"
docker compose --profile tools run --rm --build provision --check
exit $LASTEXITCODE
