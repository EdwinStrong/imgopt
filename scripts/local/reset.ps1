#!/usr/bin/env pwsh
param(
    [switch]$Force
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
Set-Location $root

if (-not $Force) {
    $answer = Read-Host "This deletes .local (including the local CloudFront key) and rebuilds. Continue? [y/N]"
    if ($answer -notin @("y", "Y", "yes", "YES")) {
        Write-Host "Cancelled."
        exit 0
    }
}

& "$root/scripts/local/down.ps1" -Volumes -Force
if (Test-Path ".local") {
    Remove-Item -Recurse -Force ".local"
}
& "$root/scripts/local/up.ps1"
