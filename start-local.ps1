$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$EnvFile = Join-Path $RepoRoot ".env"
$EnvExample = Join-Path $RepoRoot ".env.example"
$BackendDir = Join-Path $RepoRoot "backend"
$FrontendDir = Join-Path $RepoRoot "frontend"
$UvicornExe = Join-Path $BackendDir ".venv\Scripts\uvicorn.exe"

if (-not (Test-Path $EnvFile)) {
    Copy-Item $EnvExample $EnvFile
    Write-Host "[Vector-Brain] Created .env from .env.example. Add your cloud DATABASE_URL (Neon) and GROQ_API_KEY in .env." -ForegroundColor Yellow
}

$EnvLines = Get-Content $EnvFile
$DbLine = ($EnvLines | Where-Object { $_ -match "^DATABASE_URL=" } | Select-Object -First 1)
if ($DbLine -match "localhost:5433") {
    Write-Host "[Vector-Brain] Tip: DATABASE_URL still points to localhost:5433 (Docker)." -ForegroundColor Yellow
    Write-Host "               To run with zero Docker load, paste your free Neon pgvector URL into .env." -ForegroundColor Yellow
}

if (-not (Test-Path $UvicornExe)) {
    throw "Backend virtualenv not found at $UvicornExe. Run 'uv venv .venv' and 'uv pip install -r requirements.txt' inside backend/."
}

Write-Host "[Vector-Brain] Starting FastAPI backend on http://127.0.0.1:8000 ..." -ForegroundColor Cyan
$BackendProc = Start-Process -FilePath $UvicornExe `
    -ArgumentList "app.main:app", "--host", "127.0.0.1", "--port", "8000" `
    -WorkingDirectory $BackendDir `
    -NoNewWindow `
    -PassThru

try {
    Write-Host "[Vector-Brain] Starting Vue.js 3 frontend on http://localhost:5173 ..." -ForegroundColor Cyan
    Write-Host "[Vector-Brain] Press Ctrl+C to stop both servers." -ForegroundColor Green
    Set-Location $FrontendDir
    npm run dev -- --port 5173
}
finally {
    if ($BackendProc -and -not $BackendProc.HasExited) {
        Write-Host "`n[Vector-Brain] Stopping backend server..." -ForegroundColor Yellow
        Stop-Process -Id $BackendProc.Id -Force -ErrorAction SilentlyContinue
    }
}
