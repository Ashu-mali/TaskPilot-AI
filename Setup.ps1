$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { throw 'Install Docker Desktop, or use Run-Local.ps1.' }
docker info --format '{{.ServerVersion}}'
if ($LASTEXITCODE -ne 0) { throw 'Start Docker Desktop and wait until the engine is running, then retry.' }
if (-not (Test-Path '.env')) { Copy-Item '.env.example' '.env' }
docker compose build taskpilot
if ($LASTEXITCODE -ne 0) { throw 'Docker build failed.' }
docker compose up -d --wait taskpilot
if ($LASTEXITCODE -ne 0) { throw 'Startup failed. Run docker compose logs --tail=100 taskpilot. If the port is busy, edit TASKPILOT_PORT in .env.' }
$port = '8011'
$line = Get-Content '.env' | Where-Object { $_ -match '^TASKPILOT_PORT=' } | Select-Object -First 1
if ($line) { $port = ($line -split '=',2)[1].Trim() }
Write-Host "TaskPilot is ready at http://localhost:$port" -ForegroundColor Green
Start-Process "http://localhost:$port"
