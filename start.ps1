# =============================================================================
# DEAC Platform - Start All Services (Windows PowerShell)
# Run this from: e:\Users\swaroop.naik\RIL_BOT\DEAC_Platform\
# Usage:  .\start.ps1
# =============================================================================

$ErrorActionPreference = "Stop"
$ROOT = Split-Path -Parent $MyInvocation.MyCommand.Path

Write-Host ""
Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "   DEAC Platform - Starting All Services" -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan
Write-Host ""

# Ensure logs directory exists
if (!(Test-Path -Path "$ROOT\logs")) {
    New-Item -ItemType Directory -Path "$ROOT\logs" | Out-Null
}

# -- 1. Mock API (port 8001) ---------------------------------------------------
Write-Host ">  Starting Mock API (port 8001)..." -ForegroundColor Yellow
Start-Process powershell -ArgumentList @(
    "-NoExit",
    "-Command",
    "Set-Location '$ROOT'; Write-Host 'Mock API starting...' -ForegroundColor Green; .venv\Scripts\python.exe -m uvicorn mock-api.main:app --host 0.0.0.0 --port 8001 2>&1 | Tee-Object -FilePath logs\mock-api.log -Append"
) -WindowStyle Normal

Start-Sleep -Seconds 2

# -- 2. Backend (port 8005) ----------------------------------------------------
Write-Host ">  Starting Backend (port 8005)..." -ForegroundColor Yellow
Start-Process powershell -ArgumentList @(
    "-NoExit",
    "-Command",
    "Set-Location '$ROOT'; Write-Host 'Backend starting...' -ForegroundColor Green; .venv\Scripts\python.exe -m uvicorn backend.main:app --host 0.0.0.0 --port 8005 2>&1 | Tee-Object -FilePath logs\backend.log -Append"
) -WindowStyle Normal

Start-Sleep -Seconds 3

# -- 3. Frontend (port 3001) ---------------------------------------------------
Write-Host ">  Starting Frontend (port 3001)..." -ForegroundColor Yellow
Start-Process powershell -ArgumentList @(
    "-NoExit",
    "-Command",
    "Set-Location '$ROOT\frontend'; Write-Host 'Frontend starting...' -ForegroundColor Green; npm start"
) -WindowStyle Normal

Start-Sleep -Seconds 2

Write-Host ""
Write-Host "============================================================" -ForegroundColor Green
Write-Host "   DEAC Platform is starting up!" -ForegroundColor Green
Write-Host ""
Write-Host "   Frontend  : http://localhost:3001" -ForegroundColor White
Write-Host "   Backend   : http://localhost:8005" -ForegroundColor White
Write-Host "   Mock API  : http://localhost:8001" -ForegroundColor White
Write-Host "   API Docs  : http://localhost:8005/docs" -ForegroundColor White
Write-Host ""
Write-Host "   Wait ~5 seconds then open: http://localhost:3001" -ForegroundColor White
Write-Host "============================================================" -ForegroundColor Green
Write-Host ""
Write-Host "Three new terminal windows have opened (Mock API + Backend + Frontend)." -ForegroundColor Gray
Write-Host "Close those windows to stop the services." -ForegroundColor Gray
Write-Host ""
