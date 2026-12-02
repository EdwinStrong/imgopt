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

$buildArgs = @(
    "build",
    "-f", "docker/local/worker-build/Dockerfile",
    "-t", "imgopt-worker-build"
)
if ($NoCache) { $buildArgs += "--no-cache" }
$buildArgs += "."

docker @buildArgs
if ($LASTEXITCODE -ne 0) { throw "worker image build failed" }

docker run --rm -v "${root}\build:/out" imgopt-worker-build
if ($LASTEXITCODE -ne 0) { throw "worker build failed" }

$zip = Get-Item "build/worker.zip"
Write-Host ("Built {0} ({1:N0} bytes)" -f $zip.FullName, $zip.Length)
