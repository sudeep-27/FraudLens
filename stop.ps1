$ErrorActionPreference = "SilentlyContinue"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$PidDir = Join-Path $Root ".pids"

foreach ($name in @("backend.pid", "frontend.pid")) {
    $pFile = Join-Path $PidDir $name
    if (Test-Path $pFile) {
        $targetPid = (Get-Content $pFile -Raw).Trim()
        if ($targetPid) {
            Write-Host "Stopping $name (PID $targetPid)..."
            & taskkill /PID $targetPid /T /F | Out-Null
        }
        Remove-Item $pFile -Force
    }
}
Write-Host "FraudLens processes stopped." -ForegroundColor Yellow
