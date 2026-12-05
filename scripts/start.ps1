param(
    [ValidateRange(1, 65535)][int]$Port = 8000,
    [switch]$Restart = $true
)
$ErrorActionPreference = "Stop"
$travelRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $travelRoot
$travelPython = Join-Path $travelRoot ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $travelPython)) { throw "Missing .venv. Install the project dependencies first." }

# Install the pinned read-only rail adapter once; no separate port or API key.
if (-not (Get-Command node -ErrorAction SilentlyContinue)) { throw "Node.js is required for 12306-mcp." }
$travelRailRoot=Join-Path $travelRoot "services\rail"
if (-not (Test-Path -LiteralPath (Join-Path $travelRailRoot "node_modules\12306-mcp\build\index.js"))) {
    Push-Location -LiteralPath $travelRailRoot
    try { & npm.cmd ci --ignore-scripts; if ($LASTEXITCODE -ne 0) { throw "12306-mcp dependency installation failed." } }
    finally { Pop-Location }
}

# Pinned official FlyAI CLI, used only when the user enables their own key.
$travelFlyRoot=Join-Path $travelRoot "services\flyai"
if (-not (Test-Path -LiteralPath (Join-Path $travelFlyRoot "node_modules\@fly-ai\flyai-cli\dist\flyai-bundle.cjs"))) {
    Push-Location -LiteralPath $travelFlyRoot
    try { & npm.cmd ci --ignore-scripts; if ($LASTEXITCODE -ne 0) { throw "FlyAI dependency installation failed." } }
    finally { Pop-Location }
}

# Identify this checkout by its virtualenv, including Windows' Python child process.
function Get-TravelPortOwner {
    $listeners = @(Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue | Where-Object { $_.LocalAddress -in @('127.0.0.1', '0.0.0.0', '::', '::1') })
    foreach ($ownerId in @($listeners.OwningProcess | Select-Object -Unique)) {
        $owner = Get-CimInstance Win32_Process -Filter "ProcessId=$ownerId" -ErrorAction Stop
        if (-not $owner) { continue }
        $parent = Get-CimInstance Win32_Process -Filter "ProcessId=$($owner.ParentProcessId)" -ErrorAction SilentlyContinue
        $ownerIsTravel = ($owner.ExecutablePath -ieq $travelPython) -and ($owner.CommandLine -match '\s-m\s+uvicorn\s+backend\.app\.main:app(?:\s|$)')
        $parentIsTravel = $parent -and ($parent.ExecutablePath -ieq $travelPython) -and ($parent.CommandLine -match '\s-m\s+uvicorn\s+backend\.app\.main:app(?:\s|$)') -and ($owner.CommandLine -match '\s-m\s+uvicorn\s+backend\.app\.main:app(?:\s|$)')
        [pscustomobject]@{ Process = $owner; Parent = $parent; IsTravel = ($ownerIsTravel -or $parentIsTravel); StopParent = $parentIsTravel }
    }
}
$travelOwners = @(Get-TravelPortOwner)
foreach ($travelOwner in $travelOwners) {
    if (-not $travelOwner.IsTravel) {
        throw "Port $Port is occupied by $($travelOwner.Process.Name) (PID $($travelOwner.Process.ProcessId)). It was not stopped. Choose another port: .\scripts\start.ps1 -Port 8010"
    }
}
if ($travelOwners.Count -gt 0 -and -not $Restart) {
    Write-Host "Travel Agent is already running: http://127.0.0.1:$Port"
    Write-Host "Listener PID: $($travelOwners.Process.ProcessId -join ', ')"
    Write-Host "To reload project changes: .\scripts\start.ps1 -Port $Port"
    return
}

$travelIndex = Join-Path $travelRoot "frontend\dist\index.html"
$travelInputs = @(Get-ChildItem -LiteralPath (Join-Path $travelRoot "frontend\src") -Recurse -File)
$travelInputs += Get-Item -LiteralPath (Join-Path $travelRoot "frontend\index.html"),(Join-Path $travelRoot "frontend\vite.config.ts"),(Join-Path $travelRoot "frontend\package.json")
$travelNeedsBuild = -not (Test-Path -LiteralPath $travelIndex)
if (-not $travelNeedsBuild) {
    $travelBuiltAt = (Get-Item -LiteralPath $travelIndex).LastWriteTimeUtc
    $travelNeedsBuild = @($travelInputs | Where-Object { $_.LastWriteTimeUtc -gt $travelBuiltAt }).Count -gt 0
}
if ($travelNeedsBuild) {
    Write-Host "Building updated frontend..."
    & npm.cmd --prefix (Join-Path $travelRoot "frontend") run build
    if ($LASTEXITCODE -ne 0) { throw "Frontend build failed. The running service has not been stopped." }
}

if ($Restart -and $travelOwners.Count -gt 0) {
    Write-Host "Restarting existing Travel Agent on port $Port..."
    # Recheck the owner after the build so an unrelated process is never stopped.
    foreach ($travelOwner in @(Get-TravelPortOwner)) {
        if (-not $travelOwner.IsTravel) { throw "Port $Port changed owners. Restart was cancelled." }
        if ($travelOwner.StopParent) {
            Stop-Process -Id $travelOwner.Parent.ProcessId -ErrorAction SilentlyContinue
        }
        Stop-Process -Id $travelOwner.Process.ProcessId -ErrorAction SilentlyContinue
    }
    $travelDeadline = (Get-Date).AddSeconds(5)
    while (@(Get-TravelPortOwner).Count -gt 0 -and (Get-Date) -lt $travelDeadline) { Start-Sleep -Milliseconds 200 }
    if (@(Get-TravelPortOwner).Count -gt 0) { throw "Port $Port has not been released. Try again shortly." }
}
Write-Host "Travel Agent: http://127.0.0.1:$Port"
Write-Host "Keep this process running; press Ctrl+C to stop."
& $travelPython -m uvicorn backend.app.main:app --host 127.0.0.1 --port $Port --no-access-log
if ($LASTEXITCODE -ne 0) { throw "Server failed to start; check whether the port is already in use." }