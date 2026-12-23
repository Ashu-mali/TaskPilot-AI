param([ValidateSet('demo','ollama','openai')][string]$Mode='demo',[int]$Port=8011)
$ErrorActionPreference='Stop'
Set-Location $PSScriptRoot
if (-not (Test-Path '.venv\Scripts\python.exe')) {
  python -m venv .venv
  if ($LASTEXITCODE -ne 0) { throw 'Python 3.11 or 3.12 is required.' }
}
& '.\.venv\Scripts\python.exe' -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed.' }
$env:TASKPILOT_PROVIDER=$Mode
if ($Mode -eq 'ollama') {
  $env:LLM_BASE_URL='http://127.0.0.1:11434/v1'
  if (-not $env:LLM_MODEL) { $env:LLM_MODEL='qwen2.5:3b' }
}
if ($Mode -eq 'openai' -and -not $env:LLM_API_KEY) { throw 'Set LLM_API_KEY, LLM_BASE_URL and LLM_MODEL in this terminal first.' }
Write-Host "Open http://127.0.0.1:$Port (Ctrl+C to stop)." -ForegroundColor Green
& '.\.venv\Scripts\python.exe' -m uvicorn app.main:app --host 127.0.0.1 --port $Port
