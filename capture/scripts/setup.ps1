<#
.SYNOPSIS
  Installs Spectra on this computer: the app and processing pipeline (capture/.venv), the
  pipeline's Node tools, the viewer build, and a Spectra shortcut on the desktop and Start menu.

.DESCRIPTION
  Needs Python 3.11+ and Node.js 20+. Optional, for more of the pipeline:
    ffmpeg   only for the "mesh + video" capture type (winget install Gyan.FFmpeg)
    COLMAP   only for the "mesh + video" capture type (see capture/README.md)
    GPU      training the Gaussian splat: run scripts\setup-train.ps1 afterwards (NVIDIA, 8 GB)

.EXAMPLE
  .\setup.ps1                 # from the repository root (it calls this script)
  .\capture\scripts\setup.ps1 -NoShortcut
#>
[CmdletBinding()]
param(
  [string]$Python = "",   # interpreter to build the venv from; default: newest "py -3"
  [switch]$NoShortcut
)
$ErrorActionPreference = 'Stop'
$Capture = Split-Path -Parent $PSScriptRoot
$Repo = Split-Path -Parent $Capture
$Venv = Join-Path $Capture '.venv'

function Write-Step($m) { Write-Host "==> $m" -ForegroundColor Cyan }

Write-Step 'Python environment (app + pipeline)'
if (-not (Test-Path (Join-Path $Venv 'Scripts\python.exe'))) {
  if ($Python) { & $Python -m venv $Venv }
  elseif (Get-Command py -ErrorAction SilentlyContinue) { & py -3 -m venv $Venv }
  else { & python -m venv $Venv }
  if ($LASTEXITCODE -ne 0) { throw 'could not create the venv (Python 3.11+ required)' }
}
$Py = Join-Path $Venv 'Scripts\python.exe'
& $Py -m pip install --quiet --upgrade pip
& $Py -m pip install --quiet -e "$Capture[dev]"
if ($LASTEXITCODE -ne 0) { throw 'pip install failed' }

if (-not (Get-Command npm -ErrorAction SilentlyContinue)) { throw 'npm not found - install Node.js 20+' }
Write-Step 'Pipeline tools (gltfpack, splat-transform)'
Push-Location $Capture
try { & npm install --no-audit --no-fund; if ($LASTEXITCODE -ne 0) { throw 'npm install failed' } }
finally { Pop-Location }

Write-Step 'Viewer (the Spectra window''s interface)'
Push-Location (Join-Path $Repo 'viewer')
try {
  & npm install --no-audit --no-fund; if ($LASTEXITCODE -ne 0) { throw 'npm install failed' }
  & npm run build; if ($LASTEXITCODE -ne 0) { throw 'viewer build failed' }
}
finally { Pop-Location }

Write-Step 'Optional tools'
foreach ($t in 'ffmpeg', 'colmap') {
  $c = Get-Command $t -ErrorAction SilentlyContinue
  if ($c) { Write-Host "  ok $t -> $($c.Source)" -ForegroundColor Green }
  elseif ($t -eq 'colmap' -and $env:SPECTRA_COLMAP) { Write-Host "  ok colmap -> $env:SPECTRA_COLMAP" -ForegroundColor Green }
  else { Write-Host "  -- $t not found (only needed for mesh + video captures)" -ForegroundColor DarkGray }
}
if (Test-Path (Join-Path $Capture '.venv-train\Scripts\python.exe')) {
  Write-Host '  ok splat training environment' -ForegroundColor Green
} else {
  Write-Host '  -- splat training not set up yet: run capture\scripts\setup-train.ps1 (NVIDIA GPU)' -ForegroundColor Yellow
}

if (-not $NoShortcut) {
  Write-Step 'Shortcuts'
  $shell = New-Object -ComObject WScript.Shell
  foreach ($dir in [Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs')) {
    $lnk = $shell.CreateShortcut((Join-Path $dir 'Spectra.lnk'))
    $lnk.TargetPath = Join-Path $Venv 'Scripts\pythonw.exe'
    $lnk.Arguments = '-m spectra_capture.app'
    $lnk.WorkingDirectory = $Repo
    $lnk.IconLocation = Join-Path $Repo 'docs\assets\spectra.ico'
    $lnk.Description = 'Spectra: scan, view and measure'
    $lnk.Save()
    Write-Host "  ok $($lnk.FullName)" -ForegroundColor Green
  }
}

& $Py -m spectra_capture --version
Write-Host 'Done. Open Spectra from the shortcut, or run:' -ForegroundColor Green
Write-Host "  $Venv\Scripts\spectra.exe" -ForegroundColor Green
