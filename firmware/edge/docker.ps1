param(
    [ValidateSet("build", "flash", "monitor")]
    [string]$Action = "build",
    [string]$Device = $env:IDF_DEVICE
)

$ErrorActionPreference = "Stop"

if (-not $Device) {
    $Device = "/dev/ttyACM0"
}

if ($Action -eq "build") {
    docker compose run --rm --build idf
    exit $LASTEXITCODE
}

if (($env:OS -eq "Windows_NT") -and $Device.StartsWith("/dev/")) {
    Write-Error "Container flash and monitor must be run from WSL2 after attaching the board with usbipd-win. Use: docker compose --profile hardware run --rm $Action"
    exit 1
}

$env:IDF_DEVICE = $Device
docker compose --profile hardware run --rm --build $Action
exit $LASTEXITCODE
