$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$BackendDir = Join-Path $Root "backend"

Push-Location $BackendDir
try {
    .venv\Scripts\python.exe scripts\seed.py
} finally {
    Pop-Location
}
