param(
    [switch]$RunFullSchedule,
    [ValidateSet("2.0", "4.0")]
    [string]$Temperature = "2.0"
)

$ErrorActionPreference = "Stop"

$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$repositoryRoot = Split-Path -Parent $projectRoot
$temperatureCode = if ($Temperature -eq "2.0") { "2" } else { "4" }
$runName = "distill02_temperature_$temperatureCode"
if ($RunFullSchedule) {
    $runName += "_full120"
}
$outputRelative = "gen/experiments/$runName"
$outputDirectory = Join-Path $projectRoot $outputRelative

if (Test-Path $outputDirectory) {
    throw "Experiment output already exists at '$outputDirectory'. Move it aside before starting a fresh run."
}

New-Item -ItemType Directory -Path $outputDirectory -Force | Out-Null
Push-Location $projectRoot
try {
    $env:IMAGEWOOF_DATASET_ROOT = "../data/imagewoof2-320"
    $env:IMAGEWOOF_INPUT_WIDTH = "224"
    $env:IMAGEWOOF_INPUT_HEIGHT = "224"
    $env:IMAGEWOOF_BATCH_SIZE = "4"
    $env:IMAGEWOOF_EPOCHS = "120"
    $env:IMAGEWOOF_VALIDATION_SPLIT = "0.1"
    $env:IMAGEWOOF_PARALLEL_CALLS = "1"
    $env:IMAGEWOOF_INITIAL_LR = "0.0008"
    $env:IMAGEWOOF_WEIGHT_DECAY = "0.00001"
    $env:IMAGEWOOF_LABEL_SMOOTHING = "0.02"
    $env:IMAGEWOOF_CLASS_WEIGHT = "off"
    $env:IMAGEWOOF_DISTILLATION_WEIGHT = "0.2"
    $env:IMAGEWOOF_DISTILLATION_TEMPERATURE = $Temperature
    $env:IMAGEWOOF_EARLY_STOPPING = if ($RunFullSchedule) { "false" } else { "true" }
    $env:IMAGEWOOF_TEACHER_BATCH_SIZE = "32"
    $env:IMAGEWOOF_OUTPUT_DIR = $outputRelative
    $env:IMAGEWOOF_TEACHER_CACHE = "gen/teacher_targets.npz"
    $env:IMAGEWOOF_FIRMWARE_DIR = "gen/candidate_firmware"
    $env:IMAGEWOOF_EVALUATE_RESERVED = "false"

    $python = Join-Path $repositoryRoot ".venv\Scripts\python.exe"
    if (-not (Test-Path $python)) {
        throw "Expected project interpreter not found: '$python'."
    }

    & $python main.py
    if ($LASTEXITCODE -ne 0) {
        throw "Training failed with exit code $LASTEXITCODE."
    }
}
finally {
    Pop-Location
}
