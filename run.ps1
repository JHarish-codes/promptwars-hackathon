param(
    [switch]$DevFrontend
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    Write-Host "Creating Python virtual environment..." -ForegroundColor Cyan
    python -m venv .venv
    .\.venv\Scripts\pip.exe install -r requirements.txt
}

if (-not (Test-Path ".env") -and (Test-Path ".env.example")) {
    Copy-Item ".env.example" ".env"
}

$env:PYTHONPATH = Join-Path $Root "backend"

if ($DevFrontend) {
    Write-Host "Starting FastAPI backend on http://127.0.0.1:8000 and Vite dev server on http://127.0.0.1:5173..." -ForegroundColor Green
    Start-Process -NoNewWindow -FilePath ".\.venv\Scripts\uvicorn.exe" -ArgumentList "app.main:app", "--app-dir", "backend", "--host", "127.0.0.1", "--port", "8000"
    Set-Location (Join-Path $Root "frontend")
    .\node_modules\.bin\vite.cmd --host 127.0.0.1 --port 5173
} else {
    Write-Host "Starting MEETPU AI server at http://127.0.0.1:8000 ..." -ForegroundColor Green
    .\.venv\Scripts\uvicorn.exe app.main:app --app-dir backend --host 127.0.0.1 --port 8000
}
