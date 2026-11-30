#!/usr/bin/env pwsh
param(
    [switch]$Volumes,
    [switch]$Force
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
Set-Location $root

if ($Volumes -and -not $Force) {
    $answer = Read-Host "This deletes local Floci state. Continue? [y/N]"
    if ($answer -notin @("y", "Y", "yes", "YES")) {
        Write-Host "Cancelled."
        exit 0
    }
}

docker compose down
if ($Volumes) {
    docker compose down -v
    if (Test-Path ".local/floci") {
        Remove-Item -Recurse -Force ".local/floci"
    }
    if (Test-Path ".local/state.json") {
        Remove-Item -Force ".local/state.json"
    }
    Write-Host "Removed local Floci state. CloudFront keys were kept."
}
