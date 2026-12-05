$ErrorActionPreference = 'Stop'
$travelRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $travelRoot
& (Join-Path $travelRoot '.venv\Scripts\python.exe') -m scripts.share_preview
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
