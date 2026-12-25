<#
.SYNOPSIS
    Rerunnable verification of the shared LoRa profile: host tests plus ESP-IDF builds of every firmware variant.

.DESCRIPTION
    Each firmware variant is built into its own directory under -BuildRoot (default firmware\build\verify).
    The variant's sdkconfig is written inside that directory and regenerated from the sdkconfig.defaults
    files on every run, so results do not depend on tracked sdkconfig files, earlier preset builds or
    menuconfig changes. Build logs are written next to each build directory.

    Host tests are compiled with a native GCC. The experiment config tests read the sdkconfig.h generated
    by the SF7/SF12 builds, so they run after those builds.

.PARAMETER Target
    Firmware variants to build (comma-separated). Defaults to all of them: infer_only, bridge_v1, hello_edge,
    hello_receiver, lora_experiment_sf7, lora_experiment_sf12, bridge_v2_sf7, bridge_v2_sf12, usb_infer.
    usb_infer embeds ImageWoofTraining\gen\imagewoof_model.tflite (git-ignored, must exist locally).

.PARAMETER Clean
    Delete the selected build directories before building (full rebuild).

.PARAMETER SkipFirmware
    Only run host tests (experiment config tests are skipped).

.PARAMETER SkipHostTests
    Only build firmware.

.PARAMETER IdfPath
    ESP-IDF checkout used when ESP-IDF is not already active in the shell.

.PARAMETER HostCC
    Native C compiler for host tests.

.EXAMPLE
    .\firmware\tools\verify-firmware.ps1

.EXAMPLE
    .\firmware\tools\verify-firmware.ps1 -Target lora_experiment_sf7,bridge_v2_sf7 -Clean
#>
param(
    [string[]]$Target,
    [switch]$Clean,
    [switch]$SkipFirmware,
    [switch]$SkipHostTests,
    [string]$IdfPath = $(if ($env:IDF_PATH) { $env:IDF_PATH } else { Join-Path $HOME 'esp\esp-idf\v6.1-rc1\esp-idf' }),
    [string]$BuildRoot,
    [string]$HostCC = 'gcc'
)

$ErrorActionPreference = 'Stop'
$firmwareRoot = Split-Path -Parent $PSScriptRoot
if (-not $BuildRoot) { $BuildRoot = Join-Path $firmwareRoot 'build\verify' }
$BuildRoot = [System.IO.Path]::GetFullPath($BuildRoot)

function Get-FirmwarePath([string]$RelativePath) { Join-Path $firmwareRoot $RelativePath }

$variants = @(
    @{ Name = 'infer_only'; Project = 'edge'; Defaults = @('sdkconfig.defaults'); App = 'infer_only' }
    @{ Name = 'bridge_v1'; Project = 'receiver'; Defaults = @('sdkconfig.defaults'); App = 'bridge_v1' }
    @{ Name = 'hello_edge'; Project = 'hello_edge'; Defaults = @('sdkconfig.defaults') }
    @{ Name = 'hello_receiver'; Project = 'hello_receiver'; Defaults = @('sdkconfig.defaults') }
    @{ Name = 'lora_experiment_sf7'; Project = 'edge\apps\lora_experiment'; Defaults = @('sdkconfig.defaults', 'sdkconfig.defaults.sf7'); Sf = 7
        ConfigInclude = 'edge\apps\lora_experiment\components\lora_exp_config\include' }
    @{ Name = 'lora_experiment_sf12'; Project = 'edge\apps\lora_experiment'; Defaults = @('sdkconfig.defaults', 'sdkconfig.defaults.sf12'); Sf = 12
        ConfigInclude = 'edge\apps\lora_experiment\components\lora_exp_config\include' }
    @{ Name = 'bridge_v2_sf7'; Project = 'receiver\apps\bridge_v2'; Defaults = @('sdkconfig.defaults', 'sdkconfig.defaults.sf7'); Sf = 7
        ConfigInclude = 'receiver\apps\bridge_v2\components\bridge_v2_config\include' }
    @{ Name = 'bridge_v2_sf12'; Project = 'receiver\apps\bridge_v2'; Defaults = @('sdkconfig.defaults', 'sdkconfig.defaults.sf12'); Sf = 12
        ConfigInclude = 'receiver\apps\bridge_v2\components\bridge_v2_config\include' }
    @{ Name = 'usb_infer'; Project = 'edge\apps\usb_infer'; Defaults = @('sdkconfig.defaults') }
)
if ($Target) {
    # powershell -File passes "a,b" as a single string.
    $Target = @($Target | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim() } | Where-Object { $_ })
    $unknown = @($Target | Where-Object { $variants.Name -notcontains $_ })
    if ($unknown) { throw "Unknown target(s): $($unknown -join ', '). Valid: $($variants.Name -join ', ')" }
    $variants = @($variants | Where-Object { $Target -contains $_.Name })
}

$results = New-Object System.Collections.Generic.List[object]
function Add-Result([string]$Step, [bool]$Passed, [string]$Detail = '') {
    $status = if ($Passed) { 'PASS' } else { 'FAIL' }
    $results.Add([pscustomobject]@{ Step = $Step; Result = $status; Detail = $Detail })
    Write-Host ("[{0}] {1} {2}" -f $status, $Step, $Detail) -ForegroundColor $(if ($Passed) { 'Green' } else { 'Red' })
}

# Runs a native command with stdout/stderr captured to $LogFile; returns the exit code.
function Invoke-Logged([string]$LogFile, [string]$Exe, [string[]]$Arguments) {
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        & $Exe @Arguments 2>&1 | ForEach-Object { "$_" } | Out-File -FilePath $LogFile -Encoding utf8
        return $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $previous
    }
}

$hostTmp = Join-Path ([System.IO.Path]::GetTempPath()) ("verify-firmware-" + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $hostTmp | Out-Null

# Compiles and runs a host test. -ExpectCompileFailure checks that a #error guard fires instead.
function Test-Host([string]$Name, [string[]]$CompileArgs, [switch]$ExpectCompileFailure) {
    $exe = Join-Path $hostTmp "$Name.exe"
    $log = Join-Path $hostTmp "$Name.log"
    $code = Invoke-Logged $log $HostCC ($CompileArgs + @('-o', $exe))
    if ($ExpectCompileFailure) {
        Add-Result "host:$Name" ($code -ne 0) 'expected compile error'
        return
    }
    if ($code -ne 0) {
        Add-Result "host:$Name" $false 'compile failed'
        Get-Content $log | Write-Host
        return
    }
    $code = Invoke-Logged $log $exe @()
    Add-Result "host:$Name" ($code -eq 0)
    if ($code -ne 0) { Get-Content $log | Write-Host }
}

$strict = @('-std=c11', '-Wall', '-Wextra', '-Werror', '-pedantic')

try {
    if (-not $SkipHostTests) {
        if (-not (Get-Command $HostCC -ErrorAction SilentlyContinue)) {
            throw "Host compiler '$HostCC' not found. Install GCC (e.g. MinGW) or pass -HostCC / -SkipHostTests."
        }
        Write-Host "== Host tests ($HostCC)" -ForegroundColor Cyan
        $profileArgs = $strict + @('-I', (Get-FirmwarePath 'common\lora_profile\include'), '-I', (Get-FirmwarePath 'common\lora_experiment\include'),
            (Get-FirmwarePath 'common\lora_profile\tests\test_lora_profile.c'), (Get-FirmwarePath 'common\lora_experiment\lora_airtime.c'))
        Test-Host 'lora_profile_default' $profileArgs
        foreach ($sf in 7..12) { Test-Host "lora_profile_sf$sf" ($profileArgs + "-DLORA_PROFILE_EXPERIMENT_SF=$sf") }
        foreach ($sf in 6, 13) { Test-Host "lora_profile_reject_sf$sf" ($profileArgs + "-DLORA_PROFILE_EXPERIMENT_SF=$sf") -ExpectCompileFailure }

        Test-Host 'lora_duty_budget' ($strict + @('-I', (Get-FirmwarePath 'common\lora_profile\include'),
            (Get-FirmwarePath 'common\lora_profile\tests\test_lora_duty_budget.c')))
        Test-Host 'lora_airtime' ($strict + @('-I', (Get-FirmwarePath 'common\lora_profile\include'), '-I', (Get-FirmwarePath 'common\lora_experiment\include'),
            (Get-FirmwarePath 'common\lora_experiment\tests\test_lora_airtime.c'), (Get-FirmwarePath 'common\lora_experiment\lora_airtime.c')))
        Test-Host 'lora_handler' ($strict + @('-I', (Get-FirmwarePath 'common\lora\tests\host_stubs'), '-I', (Get-FirmwarePath 'common\lora\include'),
            '-I', (Get-FirmwarePath 'common\lora_profile\include'),
            (Get-FirmwarePath 'common\lora\tests\test_lora_handler.c'), (Get-FirmwarePath 'common\lora\lora_handler.c')))
        # message_protocol.c uses strnlen, which needs GNU extensions.
        Test-Host 'experiment_protocol' (@('-std=gnu11', '-Wall', '-Wextra', '-Werror', '-I', (Get-FirmwarePath 'common\message_experiment\include'),
            (Get-FirmwarePath 'common\message_experiment\tests\test_experiment_protocol.c'), (Get-FirmwarePath 'common\message_experiment\message_protocol.c')))
        Test-Host 'legacy_message_protocol' (@('-std=gnu11', '-Wall', '-Wextra', '-Werror', '-I',
            (Get-FirmwarePath 'common\message\include'),
            (Get-FirmwarePath 'common\message\tests\test_legacy_protocol.c'),
            (Get-FirmwarePath 'common\message\message_protocol.c')))

        $usbInferProtocol = Get-FirmwarePath 'edge\apps\usb_infer\components\usb_infer_protocol'
        Test-Host 'usb_infer_protocol' ($strict + @('-I', (Join-Path $usbInferProtocol 'include'),
            (Join-Path $usbInferProtocol 'tests\test_usb_infer_protocol.c'), (Join-Path $usbInferProtocol 'usb_infer_protocol.c')))
        $usbInferModel = Get-FirmwarePath 'edge\apps\usb_infer\components\usb_infer_model'
        Test-Host 'usb_infer_output_postprocess' ($strict + @('-I', (Join-Path $usbInferProtocol 'include'),
            '-I', (Join-Path $usbInferModel 'include'), (Join-Path $usbInferModel 'tests\test_output_postprocess.c'),
            (Join-Path $usbInferModel 'output_postprocess.c'), '-lm'))

        $uploadProtocol = Get-FirmwarePath 'edge\apps\lora_experiment\components\lora_exp_upload'
        Test-Host 'lora_upload_protocol' ($strict + @('-I', (Join-Path $uploadProtocol 'include'),
            (Join-Path $uploadProtocol 'tests\test_upload_protocol.c'), (Join-Path $uploadProtocol 'upload_protocol.c')))

        $experimentCamera = Get-FirmwarePath 'edge\apps\lora_experiment\components\lora_exp_camera'
        $experimentInference = Get-FirmwarePath 'edge\apps\lora_experiment\components\lora_exp_inference'
        Test-Host 'lora_image_pipeline' ($strict + @('-I', (Join-Path $experimentCamera 'include'),
            '-I', (Get-FirmwarePath 'edge\components\camera\include'),
            '-I', (Join-Path $experimentInference 'include'),
            '-I', (Get-FirmwarePath 'common\message_experiment\include'),
            (Join-Path $experimentInference 'tests\test_image_pipeline.c'),
            (Join-Path $experimentCamera 'image_resize.c'), (Join-Path $experimentInference 'image_preprocess.c'), '-lm'))
    }

    if (-not $SkipFirmware -and $variants.Count -gt 0) {
        if (-not ($env:IDF_PATH -and (Get-Command idf.py -ErrorAction SilentlyContinue))) {
            $export = Join-Path $IdfPath 'export.ps1'
            if (-not (Test-Path $export)) { throw "ESP-IDF export script not found at '$export'. Pass -IdfPath." }
            Write-Host "== Activating ESP-IDF from $IdfPath" -ForegroundColor Cyan
            # export.ps1 prints progress on stderr, which PowerShell 5.1 treats as an error under 'Stop'.
            $ErrorActionPreference = 'Continue'
            . $export 2>$null 6>$null | Out-Null
            $ErrorActionPreference = 'Stop'
            if (-not $env:IDF_PATH) { throw "Activating ESP-IDF from '$IdfPath' failed; run '$export' manually to see why." }
        }
        $env:PYTHONUTF8 = '1'
        # Managed components (esp32-camera, esp_tinyusb, ...) must be resolved by the component manager.
        Remove-Item Env:\IDF_COMPONENT_MANAGER -ErrorAction SilentlyContinue
        $python = if ($env:IDF_PYTHON_ENV_PATH) { Join-Path $env:IDF_PYTHON_ENV_PATH 'Scripts\python.exe' } else { 'python' }
        $idfPy = Join-Path $env:IDF_PATH 'tools\idf.py'

        foreach ($v in $variants) {
            $projectDir = Get-FirmwarePath $v.Project
            $buildDir = Join-Path $BuildRoot $v.Name
            $log = Join-Path $BuildRoot "$($v.Name).log"
            if ($Clean -and (Test-Path $buildDir)) { Remove-Item -Recurse -Force $buildDir }
            New-Item -ItemType Directory -Force -Path $buildDir | Out-Null
            # Always regenerate the build's sdkconfig from the checked-in defaults.
            Remove-Item -Force (Join-Path $buildDir 'sdkconfig') -ErrorAction SilentlyContinue

            $defaults = ($v.Defaults | ForEach-Object { (Join-Path $projectDir $_) -replace '\\', '/' }) -join ';'
            $idfArgs = @($idfPy, '-C', $projectDir, '-B', $buildDir,
                "-DSDKCONFIG=$((Join-Path $buildDir 'sdkconfig') -replace '\\', '/')",
                "-DSDKCONFIG_DEFAULTS=$defaults")
            if ($v.App) { $idfArgs += "-DFIRMWARE_APP=$($v.App)" }
            $idfArgs += 'build'

            Write-Host "== Building $($v.Name) (log: $log)" -ForegroundColor Cyan
            $timer = [System.Diagnostics.Stopwatch]::StartNew()
            $code = Invoke-Logged $log $python $idfArgs
            if ($code -ne 0 -and (Select-String -Path $log -Pattern 'internal compiler error' -Quiet)) {
                # Toolchain crashes are host flakiness, not source errors; ninja resumes from where it stopped.
                Write-Host "   internal compiler error, retrying once" -ForegroundColor Yellow
                Copy-Item $log "$log.ice" -Force
                $code = Invoke-Logged $log $python $idfArgs
            }
            Add-Result "build:$($v.Name)" ($code -eq 0) ('{0:n0}s' -f $timer.Elapsed.TotalSeconds)
            if ($code -ne 0) {
                Get-Content $log -Tail 40 | Write-Host
                continue
            }

            if ($v.Sf -and -not $SkipHostTests) {
                Test-Host "config_$($v.Name)" ($strict + @("-DEXPECTED_SF=$($v.Sf)",
                    '-I', (Get-FirmwarePath $v.ConfigInclude), '-I', (Join-Path $buildDir 'config'), '-I', (Get-FirmwarePath 'common\lora_profile\include'),
                    (Get-FirmwarePath 'common\lora_profile\tests\test_experiment_config.c')))
            }
        }
    }
} finally {
    Remove-Item -Recurse -Force $hostTmp -ErrorAction SilentlyContinue
}

Write-Host ''
$results | Format-Table -AutoSize | Out-String | Write-Host
$failed = @($results | Where-Object Result -eq 'FAIL').Count
if ($failed -gt 0) {
    Write-Host "$failed of $($results.Count) checks failed." -ForegroundColor Red
    exit 1
}
Write-Host "All $($results.Count) checks passed." -ForegroundColor Green
exit 0
