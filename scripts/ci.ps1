#!/usr/bin/env pwsh
<#
.SYNOPSIS
Local CI gate for shiheng (same steps as .github/workflows/ci.yml).

.DESCRIPTION
Runs ruff, mypy, the default pytest suite, in-process E2E tests and the
frontend tests/build. With -WithE2E it also rebuilds the docker compose stack,
waits for /healthz, runs the live E2E suite against http://localhost:5174 and
runs the Playwright browser-level UI E2E (reusing local Edge via msedge channel).

.PARAMETER WithE2E
Also start docker compose and run the live E2E suite (tests/e2e/test_e2e_live.py).

.PARAMETER SkipFrontend
Skip the frontend (npm test / npm run build) steps.

.EXAMPLE
pwsh scripts/ci.ps1
pwsh scripts/ci.ps1 -WithE2E
#>
param(
  [switch]$WithE2E,
  [switch]$SkipFrontend
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$python = Join-Path $root ".venv\Scripts\python.exe"
$ruff = Join-Path $root ".venv\Scripts\ruff.exe"
$mypy = Join-Path $root ".venv\Scripts\mypy.exe"

function Invoke-CiStep {
  param([string]$Name, [scriptblock]$Action)
  Write-Host "==> $Name" -ForegroundColor Cyan
  & $Action
  if ($LASTEXITCODE -ne 0) {
    Write-Host "CI FAILED: $Name (exit $LASTEXITCODE)" -ForegroundColor Red
    exit $LASTEXITCODE
  }
}

Invoke-CiStep "ruff check ." { & $ruff check . }
Invoke-CiStep "mypy src" { & $mypy src }
Invoke-CiStep "pytest (default suite)" { & $python -m pytest -q }
Invoke-CiStep "pytest (in-process e2e)" {
  & $python -m pytest -q -m e2e tests/e2e/test_e2e_faults.py
}

if (-not $SkipFrontend) {
  Push-Location (Join-Path $root "web")
  try {
    Invoke-CiStep "web: npm test" { npm test }
    Invoke-CiStep "web: npm run build" { npm run build }
  }
  finally {
    Pop-Location
  }
}

if ($WithE2E) {
  Invoke-CiStep "docker compose up -d --build" { docker compose up -d --build }
  $healthy = $false
  for ($i = 0; $i -lt 90; $i++) {
    try {
      $response = Invoke-WebRequest -Uri "http://localhost:5174/healthz" -UseBasicParsing -TimeoutSec 3
      if ($response.StatusCode -eq 200) { $healthy = $true; break }
    }
    catch {
      Start-Sleep -Seconds 2
    }
  }
  if (-not $healthy) {
    Write-Host "stack did not become healthy" -ForegroundColor Red
    docker compose ps
    docker compose logs --tail=80
    exit 1
  }
  $env:SHIHENG_E2E_BASE_URL = "http://localhost:5174"
  $env:SHIHENG_E2E_REQUIRE = "1"
  Invoke-CiStep "pytest (live e2e)" {
    & $python -m pytest -q -m e2e tests/e2e/test_e2e_live.py
  }

  # Browser-level UI E2E (Playwright). Locally we reuse the installed Edge via
  # channel=msedge; set PLAYWRIGHT_CHANNEL=chromium after `npx playwright install chromium`.
  $edge = "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
  if (-not $env:PLAYWRIGHT_CHANNEL -and (Test-Path $edge)) {
    $env:PLAYWRIGHT_CHANNEL = "msedge"
  }
  $env:SHIHENG_UI_BASE_URL = "http://localhost:5174"
  Push-Location (Join-Path $root "web")
  try {
    Invoke-CiStep "web: npm run test:ui (Playwright)" { npm run test:ui }
  }
  finally {
    Pop-Location
  }
}

Write-Host "CI OK" -ForegroundColor Green