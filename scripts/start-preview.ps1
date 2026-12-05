param(
    [Parameter(Mandatory)][ValidatePattern('^[a-zA-Z0-9-]+(\.[a-zA-Z0-9-]+)+$')][string]$PublicHost,
    [Parameter(Mandatory)][ValidatePattern('^[a-zA-Z0-9][a-zA-Z0-9_-]{0,39}$')][string]$Tester,
    [ValidateRange(1024,65535)][int]$Port = 8010,
    [switch]$LinkOnly
)
$ErrorActionPreference = 'Stop'
if ($Port -eq 8000) { throw 'Use a different port for the test instance.' }
if (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue) {
    throw "Port $Port already has a listener. Use a free port."
}
$travelRoot = Split-Path -Parent $PSScriptRoot
$previousHost = $env:TRAVEL_PREVIEW_HOST
$previousDb = $env:TRAVEL_PREVIEW_DB
$previousInvite = $env:TRAVEL_PREVIEW_INVITE
try {
    $env:TRAVEL_PREVIEW_HOST = $PublicHost.ToLowerInvariant()
    $env:TRAVEL_PREVIEW_DB = Join-Path $travelRoot "data\preview\$Tester.db"
    if ($LinkOnly) {
        $travelInviteBytes = New-Object byte[] 32
        $travelPreviewRng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
        try { $travelPreviewRng.GetBytes($travelInviteBytes) } finally { $travelPreviewRng.Dispose() }
        $env:TRAVEL_PREVIEW_INVITE = [BitConverter]::ToString($travelInviteBytes).Replace('-', '').ToLowerInvariant()
        Write-Host "Private invitation link: https://$PublicHost/invite/$env:TRAVEL_PREVIEW_INVITE"
    } else {
        $env:TRAVEL_PREVIEW_INVITE = $null
    }
    & (Join-Path $PSScriptRoot 'start.ps1') -Port $Port -Restart:$false
} finally {
    $env:TRAVEL_PREVIEW_HOST = $previousHost
    $env:TRAVEL_PREVIEW_DB = $previousDb
    $env:TRAVEL_PREVIEW_INVITE = $previousInvite
}
