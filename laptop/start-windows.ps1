<#
.SYNOPSIS
    Starts the laptop "cloud" pipeline on Windows: Postgres in Docker, receiver natively (for UART/COM access).

.PARAMETER SerialPort
    Windows COM port the ESP32S3 receiver is attached to (e.g. COM3).

.PARAMETER SerialBaud
    UART baud rate. Defaults to 115200.

.PARAMETER SkipDocker
    Skip starting the Postgres container (use if it's already running).

.PARAMETER LogLevel
    Python logging level for the receiver (DEBUG shows discarded/resync byte activity). Defaults to INFO.

.PARAMETER LogFile
    Optional path to also write all receiver output to (via Tee-Object), for reliable searching later
    (e.g. Select-String -Path <file> -Pattern 'Stored result').

.PARAMETER StartExperiment
    Trigger one capture and all 15 RAW/JPEG variants, then exit after completion and database storage.

.PARAMETER ExperimentTimeout
    Maximum experiment duration in seconds. Defaults to 43200 for SF12 with duty-cycle pacing.

.EXAMPLE
    .\start-windows.ps1 -SerialPort COM3 -LogLevel DEBUG -LogFile run.log
#>
param(
    [string]$SerialPort = "COM6",
    [int]$SerialBaud = 115200,
    [switch]$SkipDocker,
    [string]$LogLevel = "INFO",
    [string]$LogFile = "",
    [switch]$StartExperiment,
    [ValidateRange(1, 86400)]
    [int]$ExperimentTimeout = 43200
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not $SkipDocker) {
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
        Write-Error "Docker not found on PATH. Install Docker Desktop or pass -SkipDocker if Postgres runs elsewhere."
    }

    Write-Host "Starting Postgres container..." -ForegroundColor Cyan
    docker compose up -d postgres

    Write-Host "Waiting for Postgres to become healthy..." -ForegroundColor Cyan
    $deadline = (Get-Date).AddSeconds(60)
    do {
        $status = docker inspect --format "{{.State.Health.Status}}" cloud-postgres 2>$null
        if ($status -eq "healthy") { break }
        Start-Sleep -Seconds 2
    } while ((Get-Date) -lt $deadline)

    if ($status -ne "healthy") {
        Write-Error "Postgres did not become healthy within 60s. Check 'docker compose logs postgres'."
    }
    Write-Host "Postgres is healthy." -ForegroundColor Green
}

if (Test-Path ".venv\Scripts\Activate.ps1") {
    Write-Host "Activating virtual environment..." -ForegroundColor Cyan
    . .\.venv\Scripts\Activate.ps1
} else {
    Write-Host "No .venv found; using system Python." -ForegroundColor Yellow
}

# The receiver reads a Windows COM port directly; Docker device passthrough isn't available on native Windows.
$env:SERIAL_PORT = $SerialPort
$env:SERIAL_BAUD = "$SerialBaud"
$env:DB_HOST = "localhost"
$env:DB_PORT = "5432"
$env:DB_NAME = "edge_db"
$env:DB_USER = "edge_user"
$env:DB_PASSWORD = "edge_password"
$env:LOG_LEVEL = $LogLevel

Write-Host "Starting UART receiver on $SerialPort at $SerialBaud baud (log level $LogLevel)..." -ForegroundColor Cyan
$receiverArgs = @("-u", "-m", "src.receiver")
if ($StartExperiment) {
    $receiverArgs += @("--start", "--experiment-timeout", "$ExperimentTimeout")
}
if ($LogFile) {
    Write-Host "Also logging to $LogFile" -ForegroundColor Cyan
    # Python's logging module writes to stderr; with 2>&1 merged, PowerShell treats each line as an
    # ErrorRecord, which $ErrorActionPreference = "Stop" would turn fatal after the first line.
    $ErrorActionPreference = "Continue"
    python @receiverArgs 2>&1 | Tee-Object -FilePath $LogFile
    $ErrorActionPreference = "Stop"
} else {
    python @receiverArgs
}
exit $LASTEXITCODE
