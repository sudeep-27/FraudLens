$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$PidDir = Join-Path $Root ".pids"
$LogDir = Join-Path $Root "logs"
New-Item -ItemType Directory -Force -Path $PidDir, $LogDir | Out-Null

$BackendDir = Join-Path $Root "backend"
$FrontendDir = Join-Path $Root "frontend"

$BackendExe = Join-Path $BackendDir ".venv\Scripts\uvicorn.exe"
if (-not (Test-Path $BackendExe)) {
    throw "Backend virtual environment not found. Run .\setup.ps1 first."
}

Write-Host "Starting FraudLens Backend (http://127.0.0.1:8005)..." -ForegroundColor Cyan
$BackendProc = Start-Process -FilePath $BackendExe `
    -ArgumentList "app.main:app", "--host", "127.0.0.1", "--port", "8005" `
    -WorkingDirectory $BackendDir `
    -RedirectStandardOutput (Join-Path $LogDir "backend.out.log") `
    -RedirectStandardError (Join-Path $LogDir "backend.err.log") `
    -PassThru -WindowStyle Hidden
$BackendProc.Id | Out-File (Join-Path $PidDir "backend.pid") -Encoding ascii

Write-Host "Starting FraudLens Frontend (http://127.0.0.1:5174)..." -ForegroundColor Cyan
$FrontendProc = Start-Process -FilePath "cmd.exe" `
    -ArgumentList "/c", "npm run dev" `
    -WorkingDirectory $FrontendDir `
    -RedirectStandardOutput (Join-Path $LogDir "frontend.out.log") `
    -RedirectStandardError (Join-Path $LogDir "frontend.err.log") `
    -PassThru -WindowStyle Hidden
$FrontendProc.Id | Out-File (Join-Path $PidDir "frontend.pid") -Encoding ascii

Write-Host "`nFraudLens is running!" -ForegroundColor Green
Write-Host "  Frontend: http://127.0.0.1:5174"
Write-Host "  Backend:  http://127.0.0.1:8005"
Write-Host "  Swagger:  http://127.0.0.1:8005/docs"
Write-Host "  Stop:     .\stop.ps1"
