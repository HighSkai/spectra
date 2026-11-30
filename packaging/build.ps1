<#
.SYNOPSIS
  Builds the installed app: Spectra.exe with PyInstaller, then Spectra-win-Setup.exe and the update
  packages with Velopack.

.DESCRIPTION
  Needs a source setup first (setup.ps1: capture\.venv, capture\node_modules, viewer\node_modules) and
  the .NET SDK (for Velopack's vpk tool, pinned in dotnet-tools.json). Steps:
    1. builds the viewer (viewer\dist)
    2. freezes the app with PyInstaller (packaging\spectra.spec) into build\dist\Spectra
    3. adds the viewer, Node.js with the two Node tools the pipeline uses, uv and the training scripts
    4. checks the result runs (spectra-capture.exe --version, both Node tools)
    5. packs it with vpk into releases\: Spectra-win-Setup.exe, the full (and delta) update packages
       and releases.win.json, the feed the installed app checks for updates

  packaging\release.ps1 runs this and publishes the result as a GitHub release.

.EXAMPLE
  .\packaging\build.ps1                                   # version from spectra_capture/__init__.py
  .\packaging\build.ps1 -SkipViewer -SkipFreeze           # re-pack the last build
  .\packaging\build.ps1 -Version 0.5.1 -Releases D:\feed  # a test feed (SPECTRA_UPDATE_URL=D:\feed)
#>
[CmdletBinding()]
param(
  [string]$Version = '',
  [string]$Releases = '',
  [string]$Notes = '',                         # markdown release notes shown in the app's update dialog
  [string]$Shortcuts = 'Desktop,StartMenuRoot',
  [switch]$SkipViewer,
  [switch]$SkipFreeze,
  [switch]$SkipPack
)
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Py = Join-Path $Root 'capture\.venv\Scripts\python.exe'
$Dist = Join-Path $Root 'build\dist\Spectra'
$Internal = Join-Path $Dist '_internal'
if (-not $Releases) { $Releases = Join-Path $Root 'releases' }

function Write-Step($m) { Write-Host "==> $m" -ForegroundColor Cyan }
function Invoke-Native {
  param([string]$What, [scriptblock]$Block)
  & $Block
  if ($LASTEXITCODE -ne 0) { throw "$What failed (exit $LASTEXITCODE)" }
}
function Copy-Tree($From, $To, [string[]]$ExcludeDirs = @(), [string[]]$ExcludeFiles = @()) {
  $rc = @($From, $To, '/E', '/NFL', '/NDL', '/NJH', '/NJS', '/NP', '/R:1', '/W:1')
  if ($ExcludeDirs.Count) { $rc += '/XD'; $rc += $ExcludeDirs }
  if ($ExcludeFiles.Count) { $rc += '/XF'; $rc += $ExcludeFiles }
  & robocopy @rc | Out-Null
  if ($LASTEXITCODE -ge 8) { throw "copying $From failed (robocopy $LASTEXITCODE)" }
  $global:LASTEXITCODE = 0
}

if (-not (Test-Path $Py)) { throw 'Run setup.ps1 first (it creates capture\.venv)' }
$pkgVersion = (& $Py -c "import spectra_capture; print(spectra_capture.__version__)").Trim()
if (-not $Version) { $Version = $pkgVersion }
Write-Host "Spectra $Version" -ForegroundColor Green

# ------------------------------------------------------------------ 1. viewer
if (-not $SkipViewer) {
  Write-Step 'Building the viewer'
  Push-Location (Join-Path $Root 'viewer')
  try {
    if (-not (Test-Path 'node_modules')) { Invoke-Native 'npm install' { npm install --no-audit --no-fund } }
    Invoke-Native 'viewer build' { npm run build }
  } finally { Pop-Location }
}

# ------------------------------------------------------------------ 2. freeze
if (-not $SkipFreeze) {
  Write-Step 'Freezing the app (PyInstaller)'
  Invoke-Native 'PyInstaller install' { & $Py -m pip install --quiet --disable-pip-version-check 'pyinstaller==6.22.3' }
  Invoke-Native 'PyInstaller' {
    & $Py -m PyInstaller --noconfirm --clean --log-level WARN `
      --distpath (Join-Path $Root 'build\dist') --workpath (Join-Path $Root 'build\pyinstaller') `
      (Join-Path $PSScriptRoot 'spectra.spec')
  }

  # ---------------------------------------------------------------- 3. the app's other files
  Write-Step 'Adding the viewer, Node.js, uv and the training scripts'
  Copy-Tree (Join-Path $Root 'viewer\dist') (Join-Path $Internal 'viewer')

  $node = (Get-Command node -ErrorAction SilentlyContinue).Source
  if (-not $node) { throw 'Node.js not found (winget install OpenJS.NodeJS.LTS)' }
  $nodeDir = Join-Path $Internal 'node'
  New-Item -ItemType Directory -Force $nodeDir | Out-Null
  Copy-Item $node $nodeDir
  $nodeLicense = Join-Path (Split-Path $node) 'LICENSE'
  if (Test-Path $nodeLicense) { Copy-Item $nodeLicense (Join-Path $nodeDir 'LICENSE') }
  # capture\node_modules, without what Windows x64 never loads: other platforms' WebGPU builds,
  # playcanvas's debug/profiler builds, source maps and type definitions (about 260 -> 90 MB)
  Copy-Tree (Join-Path $Root 'capture\node_modules') (Join-Path $nodeDir 'node_modules') `
    -ExcludeDirs @('linux-arm64', 'linux-x64', 'darwin-universal', 'win32-arm64', 'playcanvas.dbg', 'playcanvas.prf', '.bin', '@types') `
    -ExcludeFiles @('*.map', '*.d.ts', 'playcanvas.dbg.*', 'playcanvas.prf.*', 'playcanvas.min.*', 'playcanvas.mjs')

  $uv = Join-Path $Root 'capture\.venv\Scripts\uv.exe'
  if (-not (Test-Path $uv)) { Invoke-Native 'uv install' { & $Py -m pip install --quiet uv } }
  New-Item -ItemType Directory -Force (Join-Path $Internal 'tools') | Out-Null
  Copy-Item $uv (Join-Path $Internal 'tools\uv.exe')

  # ---------------------------------------------------------------- 4. does it run?
  Write-Step 'Checking the build'
  $cli = Join-Path $Dist 'spectra-capture.exe'
  $out = (& $cli --version | Out-String).Trim()
  if ($LASTEXITCODE -ne 0 -or $out -notmatch [regex]::Escape($pkgVersion)) { throw "spectra-capture.exe --version: $out" }
  Write-Host "  ok $out"
  # through cmd: Windows PowerShell turns a native program's stderr into errors
  $nodeExe = Join-Path $nodeDir 'node.exe'
  $gp = cmd /c "`"$nodeExe`" `"$(Join-Path $nodeDir 'node_modules\gltfpack\cli.js')`" -h 2>&1" | Out-String
  if ($gp -notmatch 'gltfpack \d') { throw "gltfpack doesn't run: $gp" }
  $st = cmd /c "`"$nodeExe`" `"$(Join-Path $nodeDir 'node_modules\@playcanvas\splat-transform\bin\cli.mjs')`" --version 2>&1" | Out-String
  if ($LASTEXITCODE -ne 0 -or $st -notmatch 'splat-transform v') { throw "splat-transform doesn't run: $st" }
  $global:LASTEXITCODE = 0
  Write-Host "  ok $(($gp -split "`n")[0].Trim()), $($st.Trim())"
  $mb = [math]::Round(((Get-ChildItem $Dist -Recurse -File | Measure-Object Length -Sum).Sum / 1MB))
  Write-Host "  ok build\dist\Spectra ($mb MB)"
}

# ------------------------------------------------------------------ 5. installer + update packages
if (-not $SkipPack) {
  Write-Step "Packing $Version with Velopack"
  Push-Location $Root
  try {
    Invoke-Native 'dotnet tool restore' { dotnet tool restore | Out-Null }
    $pack = @('vpk', 'pack', '--packId', 'Spectra', '--packVersion', $Version, '--packDir', $Dist, '--runtime', 'win-x64',
      '--mainExe', 'Spectra.exe', '--packTitle', 'Spectra', '--packAuthors', 'HighSkai',
      '--icon', (Join-Path $Root 'docs\assets\spectra.ico'), '--outputDir', $Releases,
      '--splashImage', (Join-Path $PSScriptRoot 'splash.png'))
    if ($Shortcuts) { $pack += @('--shortcuts', $Shortcuts) } else { $pack += @('--shortcuts', 'None') }
    if ($Notes) { $pack += @('--releaseNotes', $Notes) }
    Invoke-Native 'vpk pack' { dotnet @pack }
  } finally { Pop-Location }
  Get-ChildItem $Releases -File | Where-Object { $_.Name -match [regex]::Escape($Version) -or $_.Name -like 'releases.*' -or $_.Name -like '*Setup*' } |
    ForEach-Object { Write-Host ("  {0,-44} {1,8:N1} MB" -f $_.Name, ($_.Length / 1MB)) }
}
Write-Host 'Done.' -ForegroundColor Green
