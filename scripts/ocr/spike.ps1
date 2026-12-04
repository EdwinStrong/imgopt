#!/usr/bin/env pwsh
# Run the OCR spike against the local corpus.
#
# Examples:
#   ./scripts/ocr/spike.ps1 -Prepare -Size small
#   ./scripts/ocr/spike.ps1 -Size tiny -Threads 1
#   ./scripts/ocr/spike.ps1 -Size small -Threads 2 -Repeat 2

param(
    [ValidateSet("tiny", "small", "medium")]
    [string]$Size = "small",
    [int]$Threads = 2,
    [int]$Repeat = 1,
    [ValidateSet(200, 300)]
    [int]$Dpi = 300,
    [int]$DetLimit = 0,
    [switch]$Prepare
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$corpus = Join-Path $root ".local/ocr-corpus"
$models = Join-Path $root ".local/ocr-models"
$out = Join-Path $root ".local/ocr-out"
$image = "imgopt-ocr-spike"

New-Item -ItemType Directory -Force -Path $out | Out-Null

function Invoke-Spike {
    param(
        [string]$Name,
        [string[]]$Inputs
    )

    $arguments = @(
        "--size", $Size,
        "--threads", "$Threads",
        "--repeat", "$Repeat",
        "--out", "/results/$Name.json",
        "--text-dir", "/results/$Name-text"
    )
    if ($DetLimit -gt 0) {
        $arguments += @("--det-limit", "$DetLimit")
    }
    foreach ($input in $Inputs) {
        $arguments += @("--input", $input)
    }

    Write-Host "==> $Name ($Size, threads=$Threads)" -ForegroundColor Cyan
    docker run --rm `
        --mount "type=bind,source=$corpus,target=/corpus" `
        --mount "type=bind,source=$models,target=/models" `
        --mount "type=bind,source=$out,target=/results" `
        $image @arguments
}

if ($Prepare) {
    Write-Host "==> preparing corpus" -ForegroundColor Cyan
    docker run --rm `
        --mount "type=bind,source=$corpus,target=/corpus" `
        --entrypoint python3 `
        $image /src/spike/prepare_corpus.py
}

$boe = Get-ChildItem (Join-Path $corpus "prepared/boe") -Filter "page-$Dpi-*.png" |
    Sort-Object Name |
    ForEach-Object { "/corpus/prepared/boe/$($_.Name)" }
if ($boe.Count -gt 0) {
    $label = "boe-$Size-${Dpi}dpi-t$Threads"
    Invoke-Spike -Name $label -Inputs $boe
    python scripts/ocr/bench.py `
        --results (Join-Path $out "$label.json") `
        --reference (Join-Path $corpus "prepared/boe/reference.txt") `
        --out (Join-Path $out "$label.metrics.json") `
        --label $label
}

$quixote = Get-ChildItem (Join-Path $corpus "prepared/quixote") -Filter "p*.jpg" |
    Sort-Object Name |
    ForEach-Object { "/corpus/prepared/quixote/$($_.Name)" }
if ($quixote.Count -gt 0) {
    Invoke-Spike -Name "quixote-$Size-${Dpi}dpi" -Inputs $quixote
}

$photo = Join-Path $corpus "prepared/quixote/quixote-photo.jpg"
if (Test-Path $photo) {
    Invoke-Spike -Name "photo-$Size-${Dpi}dpi" -Inputs @("/corpus/prepared/quixote/quixote-photo.jpg")
}

Write-Host "results in $out" -ForegroundColor Green
