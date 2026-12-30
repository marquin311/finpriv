# FinPriv - Local Development Script (Windows PowerShell)
$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
$BackendDir = Join-Path $Root "backend"
$FrontendDir = Join-Path $Root "frontend"
$VenvPython = Join-Path $BackendDir ".venv\Scripts\python.exe"
$EnvFile = Join-Path $Root ".env"
$EnvExample = Join-Path $Root ".env.example"

if (-not (Test-Path $EnvFile)) {
    Copy-Item $EnvExample $EnvFile
    Write-Host "Arquivo .env criado a partir de .env.example." -ForegroundColor Yellow
}

$env:Path = [System.Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [System.Environment]::GetEnvironmentVariable("Path", "User")

Write-Host "Iniciando Backend FastAPI em http://localhost:8000 ..." -ForegroundColor Green
$backendProc = Start-Process -FilePath $VenvPython -ArgumentList "-m uvicorn app.main:app --reload --port 8000" -WorkingDirectory $BackendDir -PassThru

Write-Host "Iniciando Frontend Vite PWA em http://localhost:5173 ..." -ForegroundColor Cyan
$frontendProc = Start-Process -FilePath "npm.cmd" -ArgumentList "run dev" -WorkingDirectory $FrontendDir -PassThru

Write-Host ""
Write-Host "FinPriv em execucao!" -ForegroundColor Green
Write-Host "  App (PWA): http://localhost:5173"
Write-Host "  API Docs : http://localhost:8000/docs"
Write-Host "  Login Demo: admin@finpriv.local / FinPriv@2026!"
Write-Host "Pressione Ctrl+C para encerrar..." -ForegroundColor DarkGray

try {
    Wait-Process -Id $backendProc.Id, $frontendProc.Id
} finally {
    if (-not $backendProc.HasExited) { Stop-Process -Id $backendProc.Id -Force }
    if (-not $frontendProc.HasExited) { Stop-Process -Id $frontendProc.Id -Force }
}
