$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path

Write-Host "=== Running Backend Pytest Suite ===" -ForegroundColor Cyan
Push-Location (Join-Path $Root "backend")
try {
    .venv\Scripts\pytest.exe -v
} finally {
    Pop-Location
}

Write-Host "`n=== Running Frontend Vitest Suite ===" -ForegroundColor Cyan
Push-Location (Join-Path $Root "frontend")
try {
    npm test
} finally {
    Pop-Location
}
