<###
.SYNOPSIS
    Uploads a randomly selected ImageWoof validation image.

.PARAMETER Port
    Serial port for the edge board's image-upload CDC interface.
#>
param(
    [string]$Port = "COM8"
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$validationRoot = Join-Path $PSScriptRoot "..\data\imagewoof2-320\val"
$image = Get-ChildItem -Path $validationRoot -Recurse -File |
    Where-Object { $_.Extension -in ".jpg", ".jpeg", ".png", ".bmp" } |
    Get-Random

if ($null -eq $image) {
    throw "No validation images found under $validationRoot"
}

Write-Host "Uploading $($image.FullName) via $Port..." -ForegroundColor Cyan
python tools\upload_dataset_image.py $image.FullName --port $Port