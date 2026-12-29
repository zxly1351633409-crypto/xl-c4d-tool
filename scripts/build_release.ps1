param([string]$Version = "3.5.154")
$ErrorActionPreference = "Stop"
if ($Version -ne "3.5.154") {
    throw "Use the tag corresponding to the requested version."
}
python -B (Join-Path $PSScriptRoot "build_release.py")
if ($LASTEXITCODE -ne 0) { throw "Package verification failed" }
