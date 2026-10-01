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

$repoRoot = Split-Path $PSScriptRoot -Parent
$venvCandidates = @(
    (Join-Path $PSScriptRoot ".venv\Scripts\python.exe"),
    (Join-Path $repoRoot ".venv\Scripts\python.exe"),
    (Join-Path $PSScriptRoot "venv\Scripts\python.exe"),
    (Join-Path $repoRoot "venv\Scripts\python.exe"),
    (Join-Path $PSScriptRoot ".venv\bin\python"),
    (Join-Path $repoRoot ".venv\bin\python")
)

$pythonExe = $venvCandidates | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
if ($pythonExe) {
    Write-Host "Using project virtual environment Python from $pythonExe" -ForegroundColor Cyan
} else {
    Write-Host "No .venv found; falling back to system Python." -ForegroundColor Yellow
    $pythonExe = (Get-Command python -ErrorAction Stop).Source
}

$env:DB_HOST = "localhost"
$env:DB_PORT = "5432"
$env:DB_NAME = "edge_db"
$env:DB_USER = "edge_user"
$env:DB_PASSWORD = "edge_password"

$postgresUp = $false
try {
    $tcp = [System.Net.Sockets.TcpClient]::new()
    $tcp.Connect("localhost", 5432)
    $tcp.Close()
    $postgresUp = $true
} catch {
    $postgresUp = $false
}

if (-not $postgresUp) {
    if (Get-Command docker -ErrorAction SilentlyContinue) {
        Write-Host "PostgreSQL not running on localhost:5432; starting Docker database container..." -ForegroundColor Cyan
        docker compose up -d postgres

        $deadline = (Get-Date).AddSeconds(60)
        do {
            $status = docker inspect --format "{{.State.Health.Status}}" cloud-postgres 2>$null
            if ($status -eq "healthy") {
                $postgresUp = $true
                break
            }
            Start-Sleep -Seconds 2
        } while ((Get-Date) -lt $deadline)
    }
}

if (-not $postgresUp) {
    throw "PostgreSQL is not running on localhost:5432. Start it with 'docker compose up -d postgres' or run .\start-windows.ps1."
}

$validationRoot = Join-Path $repoRoot "data\imagewoof2-320\val"
$image = Get-ChildItem -Path $validationRoot -Recurse -File |
    Where-Object { $_.Extension -in ".jpg", ".jpeg", ".png", ".bmp" } |
    Get-Random

if ($null -eq $image) {
    throw "No validation images found under $validationRoot"
}

Write-Host "Uploading $($image.FullName) via $Port..." -ForegroundColor Cyan
& $pythonExe "tools\upload_dataset_image.py" $image.FullName --port $Port