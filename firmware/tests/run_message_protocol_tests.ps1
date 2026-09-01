$ErrorActionPreference = 'Stop'

$root = Split-Path -Parent $PSScriptRoot
$src = Join-Path $root 'tests\message_protocol_tests.c'
$proto = Join-Path $root 'common\message_protocol\message_protocol.c'
$cjson = Join-Path $root 'edge\components\cjson\cJSON.c'
$includeRoot = Join-Path $root 'common\message_protocol\include'
$commonRoot = Join-Path $root 'common\message_protocol'
$cjsonInclude = Join-Path $root 'edge\components\cjson\include'
$out = Join-Path $root 'tests\message_protocol_tests.exe'

$compilerCandidates = @(
    'C:\MinGW\bin\gcc.exe',
    'gcc',
    'clang'
)

$compiler = $null
foreach ($candidate in $compilerCandidates) {
    $resolved = $candidate
    if ($candidate -match '\\|/') {
        if (Test-Path $candidate) { $compiler = $candidate; break }
    }
    else {
        $which = Get-Command $candidate -ErrorAction SilentlyContinue
        if ($which) { $compiler = $candidate; break }
    }
}

if (-not $compiler) {
    Write-Error 'No C compiler found. Install MinGW GCC, GCC, or Clang and try again.'
    exit 1
}

$command = @(
    $compiler,
    '-std=c11',
    '-Wall',
    '-Wextra',
    "-I$includeRoot",
    "-I$commonRoot",
    "-I$cjsonInclude",
    $src,
    $proto,
    $cjson,
    '-o',
    $out
)

Write-Host "Running: $($command -join ' ')"
& $compiler -std=c11 -Wall -Wextra "-I$includeRoot" "-I$commonRoot" "-I$cjsonInclude" $src $proto $cjson -o $out
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}

Write-Host "Executing protocol verification suite..."
& $out
exit $LASTEXITCODE
