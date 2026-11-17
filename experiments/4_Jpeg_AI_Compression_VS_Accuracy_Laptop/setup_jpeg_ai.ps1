<#
.SYNOPSIS
  One-off setup for the JPEG AI arm: clones the reference software, fetches its model weights and pulls the Docker image.

.DESCRIPTION
  Needs git, git-lfs and a running Docker Desktop. Downloads about 1 GB of model weights and a 15 GB image.
  The entropy-coding libraries are built inside the container on first use (JpegAiCodec.prepare).
#>
param(
    [string]$Commit = "4ca364871e341daacc27485896aff720831fccce",
    [string]$Image = "diveraak/jpeg_ai:latest"
)
$ErrorActionPreference = "Stop"
$target = Join-Path $PSScriptRoot "third_party/jpeg-ai-reference-software"

if (-not (Test-Path (Join-Path $target ".git"))) {
    New-Item -ItemType Directory -Force (Split-Path $target) | Out-Null
    $env:GIT_LFS_SKIP_SMUDGE = "1"
    git clone https://gitlab.com/wg1/jpeg-ai/jpeg-ai-reference-software.git $target
    if ($LASTEXITCODE -ne 0) { throw "git clone failed" }
    Remove-Item Env:GIT_LFS_SKIP_SMUDGE
}
git -C $target checkout $Commit
if ($LASTEXITCODE -ne 0) { throw "git checkout $Commit failed" }
git -C $target lfs pull --include="models/**"
if ($LASTEXITCODE -ne 0) { throw "git lfs pull failed" }

docker pull $Image
if ($LASTEXITCODE -ne 0) { throw "docker pull failed; is Docker Desktop running?" }
Write-Host "JPEG AI is ready. Run: python run_comparison.py"
