$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Write-Host "=== FraudLens Local Setup ===" -ForegroundColor Cyan

# Check Node & npm
if (-not (Get-Command node -ErrorAction SilentlyContinue)) {
    throw "Node.js is required (v20+). Please install Node.js and retry."
}
if (-not (Get-Command npm -ErrorAction SilentlyContinue)) {
    throw "npm is required. Please install Node.js/npm and retry."
}
Write-Host "Node: $(node --version) | npm: $(npm --version)"

# Create .env from .env.example if missing
$EnvFile = Join-Path $Root ".env"
$EnvExample = Join-Path $Root ".env.example"
if (-not (Test-Path $EnvFile)) {
    Copy-Item $EnvExample $EnvFile
    Write-Host "Created .env from .env.example"
}

# Backend virtual environment & dependencies
$BackendDir = Join-Path $Root "backend"
Push-Location $BackendDir
try {
    if (Get-Command uv -ErrorAction SilentlyContinue) {
        Write-Host "Using uv to configure Python 3.13 virtual environment..."
        uv venv .venv --python 3.13 --allow-existing
        uv pip install -r requirements.txt
    } elseif (Get-Command python -ErrorAction SilentlyContinue) {
        Write-Host "Using python to configure virtual environment..."
        if (-not (Test-Path ".venv")) { python -m venv .venv }
        .venv\Scripts\python.exe -m pip install --upgrade pip
        .venv\Scripts\python.exe -m pip install -r requirements.txt
    } else {
        throw "Neither uv nor python found in PATH. Install Python 3.12/3.13 or uv."
    }

    Write-Host "Running Alembic database migrations..."
    .venv\Scripts\alembic.exe upgrade head

    Write-Host "Seeding synthetic data and development accounts..."
    .venv\Scripts\python.exe scripts\seed.py
} finally {
    Pop-Location
}

# Frontend dependencies
$FrontendDir = Join-Path $Root "frontend"
Push-Location $FrontendDir
try {
    Write-Host "Installing frontend Node dependencies..."
    npm install
} finally {
    Pop-Location
}

Write-Host "`nSetup complete! Run .\start.ps1 to launch FraudLens on localhost." -ForegroundColor Green
