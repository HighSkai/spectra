<#
.SYNOPSIS
  Sets up the Spectra capture tools: a Python venv (capture/.venv) and the Node CLI tools.
.EXAMPLE
  .\scripts\setup.ps1
#>
[CmdletBinding()]
param(
  [string]$Python = ""   # interpreter to build the venv from; default: newest "py -3"
)
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Venv = Join-Path $Root '.venv'

function Write-Step($m) { Write-Host "==> $m" -ForegroundColor Cyan }

Write-Step 'Python environment'
if (-not (Test-Path (Join-Path $Venv 'Scripts\python.exe'))) {
  if ($Python) { & $Python -m venv $Venv }
  elseif (Get-Command py -ErrorAction SilentlyContinue) { & py -3 -m venv $Venv }
  else { & python -m venv $Venv }
  if ($LASTEXITCODE -ne 0) { throw 'could not create the venv (Python 3.11+ required)' }
}
$Py = Join-Path $Venv 'Scripts\python.exe'
& $Py -m pip install --quiet --upgrade pip
& $Py -m pip install --quiet -e "$Root[dev]"
if ($LASTEXITCODE -ne 0) { throw 'pip install failed' }

Write-Step 'Node tools (gltfpack, splat-transform)'
if (-not (Get-Command npm -ErrorAction SilentlyContinue)) { throw 'npm not found - install Node.js 20+' }
Push-Location $Root
try { & npm install --no-audit --no-fund; if ($LASTEXITCODE -ne 0) { throw 'npm install failed' } }
finally { Pop-Location }

Write-Step 'External tools'
foreach ($t in 'ffmpeg', 'colmap') {
  $c = Get-Command $t -ErrorAction SilentlyContinue
  if ($c) { Write-Host "  ok $t -> $($c.Source)" -ForegroundColor Green }
  elseif ($t -eq 'colmap' -and $env:SPECTRA_COLMAP) { Write-Host "  ok colmap -> $env:SPECTRA_COLMAP" -ForegroundColor Green }
  else { Write-Host "  !! $t not found (see capture/README.md)" -ForegroundColor Yellow }
}
& (Join-Path $Venv 'Scripts\spectra-capture.exe') --version
Write-Host "Done. Activate with: $Venv\Scripts\Activate.ps1" -ForegroundColor Green
