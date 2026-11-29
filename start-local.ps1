# One-Command Local Startup Script for DataPilot AI (Windows PowerShell)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path

Write-Host "==> 1. Starting PostgreSQL 16 Warehouse Container (datapilot-postgres on port 5455)..." -ForegroundColor Cyan
docker start datapilot-postgres 2>$null
if ($LASTEXITCODE -ne 0) {
    docker run -d --name datapilot-postgres `
      -e POSTGRES_USER=datapilot_admin `
      -e POSTGRES_PASSWORD=datapilot_admin_pass `
      -e POSTGRES_DB=datapilot_dw `
      -p 5455:5432 `
      postgres:16-alpine
    Start-Sleep -Seconds 4
}

Write-Host "==> 2. Running Alembic Migrations & Seeding Synthetic Data Warehouse (Seed 42)..." -ForegroundColor Cyan
Set-Location "$root\backend"
& "$root\backend\.venv\Scripts\alembic.exe" upgrade head
& "$root\backend\.venv\Scripts\python.exe" -m app.db.seed

Write-Host "==> 3. Starting DataPilot AI FastAPI Backend on http://localhost:8055 ..." -ForegroundColor Green
Start-Process -NoNewWindow -FilePath "$root\backend\.venv\Scripts\uvicorn.exe" -ArgumentList "app.main:app --host 0.0.0.0 --port 8055"

Write-Host "==> 4. Starting DataPilot AI React Frontend on http://localhost:5155 ..." -ForegroundColor Green
Set-Location "$root\frontend"
npm run dev
