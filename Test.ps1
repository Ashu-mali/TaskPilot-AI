$ErrorActionPreference='Stop'
Set-Location $PSScriptRoot
docker compose --profile test run --build --rm test
if ($LASTEXITCODE -ne 0) { throw 'Test suite failed.' }
