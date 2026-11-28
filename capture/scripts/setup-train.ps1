<#
.SYNOPSIS
  Creates the GPU training environment for Spectra: capture/.venv-train with PyTorch + gsplat.

.DESCRIPTION
  RTX 50-series (Blackwell, sm_120) GPUs need a CUDA 12.8+ build of PyTorch. gsplat compiles
  its CUDA kernels the first time it runs, which needs the CUDA toolkit (nvcc) and the MSVC C++
  build tools. This script checks those prerequisites, then:
    1. creates .venv-train with uv (Python 3.12 by default)
    2. installs torch/torchvision built for your CUDA major version
    3. clones gsplat at a pinned tag into third_party/gsplat
    4. installs gsplat and the example trainer's requirements inside the VS build environment
    5. runs a tiny rasterization to trigger (and verify) the CUDA kernel build

.EXAMPLE
  .\scripts\setup-train.ps1 -CheckOnly      # only report what is missing
  .\scripts\setup-train.ps1                 # full install (downloads ~3 GB, compiles ~10-20 min)
  .\scripts\setup-train.ps1 -Cuda cu128     # force the CUDA 12.8 wheels (with CUDA 12.8 toolkit)
#>
[CmdletBinding()]
param(
  [string]$Python = '3.12',
  [string]$Cuda = '',               # cu130 / cu128 ...; default picked from nvcc's version
  [string]$Torch = '2.9.1',
  [string]$TorchVision = '0.24.1',
  [string]$GsplatRef = 'v1.5.3',
  [string]$CudaArch = '12.0',       # RTX 5060 = Blackwell sm_120
  [switch]$CheckOnly,
  [switch]$SkipSmokeTest
)
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Venv = Join-Path $Root '.venv-train'
$Py = Join-Path $Venv 'Scripts\python.exe'
$Gsplat = Join-Path $Root 'third_party\gsplat'

function Write-Step($m) { Write-Host "==> $m" -ForegroundColor Cyan }
function Write-Ok($m) { Write-Host "  ok $m" -ForegroundColor Green }
function Write-Problem($m) { Write-Host "  !! $m" -ForegroundColor Yellow }
function Invoke-Native {
  param([string]$What, [scriptblock]$Block)
  & $Block
  if ($LASTEXITCODE -ne 0) { throw "$What failed (exit $LASTEXITCODE)" }
}

# ------------------------------------------------------------------ prerequisites
Write-Step 'Checking prerequisites'
$problems = New-Object System.Collections.Generic.List[string]

$gpu = Get-CimInstance Win32_VideoController | Where-Object { $_.Name -match 'NVIDIA' } | Select-Object -First 1
$pnp = Get-PnpDevice -Class Display -ErrorAction SilentlyContinue | Where-Object { $_.FriendlyName -match 'NVIDIA' } |
  Select-Object -First 1
if ($gpu) { Write-Ok "GPU: $($gpu.Name) (driver $($gpu.DriverVersion))" }
elseif ($pnp) {
  # Laptops like the ROG Zephyrus G14 can power the dGPU off entirely (Eco / iGPU-only mode).
  $problems.Add("$($pnp.FriendlyName) is installed but switched off (status: $($pnp.Status)). Set the GPU mode " +
    'to Standard or Ultimate in Armoury Crate / G-Helper (Eco mode disables the dGPU), plug in the charger, and re-run.')
}
else { $problems.Add('No NVIDIA GPU found') }

if (Get-Command git -ErrorAction SilentlyContinue) { Write-Ok 'git' } else { $problems.Add('git not found (winget install Git.Git)') }

$nvcc = Get-Command nvcc -ErrorAction SilentlyContinue
if ($nvcc) {
  $m = [regex]::Match((& nvcc --version | Out-String), 'release (\d+)\.(\d+)')
  $major = [int]$m.Groups[1].Value; $minor = [int]$m.Groups[2].Value
  Write-Ok "CUDA toolkit $major.$minor ($($nvcc.Source))"
  if (-not $Cuda) {
    if ($major -ge 13) { $Cuda = 'cu130' }
    elseif ($major -eq 12 -and $minor -ge 8) { $Cuda = 'cu128' }
  }
  if (-not $Cuda) { $problems.Add("CUDA $major.$minor is too old for RTX 50-series; install CUDA 12.8 or newer") }
} else {
  $problems.Add('CUDA toolkit (nvcc) not found - install CUDA 12.8+ from https://developer.nvidia.com/cuda-downloads')
}

$vswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
$vsPath = $null
if (Test-Path $vswhere) {
  $vsPath = & $vswhere -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
}
if ($vsPath) { Write-Ok "MSVC build tools: $vsPath" }
else {
  $problems.Add('MSVC C++ build tools not found. Install "Build Tools for Visual Studio 2022" with the ' +
    '"Desktop development with C++" workload: winget install Microsoft.VisualStudio.2022.BuildTools ' +
    '--override "--wait --passive --add Microsoft.VisualStudio.Workload.VCTools --includeRecommended"')
}

if (Get-Command uv -ErrorAction SilentlyContinue) { Write-Ok 'uv' }
else { $problems.Add('uv not found (winget install --id=astral-sh.uv -e) - it fetches Python 3.12 for the venv') }

if ($problems.Count -gt 0) {
  foreach ($p in $problems) { Write-Problem $p }
  if ($CheckOnly) { Write-Host "$($problems.Count) problem(s) to fix before training." -ForegroundColor Yellow; return }
  throw 'Fix the problems above, then re-run this script.'
}
Write-Ok "will install torch $Torch ($Cuda), gsplat $GsplatRef, arch $CudaArch"
if ($CheckOnly) { Write-Host 'Everything needed is installed.' -ForegroundColor Green; return }

# ------------------------------------------------------------------ build environment
Write-Step 'Loading the Visual Studio x64 build environment'
$vcvars = Join-Path $vsPath 'VC\Auxiliary\Build\vcvars64.bat'
cmd /c "`"$vcvars`" >nul && set" | ForEach-Object {
  if ($_ -match '^([^=]+)=(.*)$') { Set-Item -Path "env:$($matches[1])" -Value $matches[2] }
}
$env:DISTUTILS_USE_SDK = '1'
if (-not $env:TORCH_CUDA_ARCH_LIST) { $env:TORCH_CUDA_ARCH_LIST = $CudaArch }
Write-Ok "cl.exe: $((Get-Command cl).Source)"

# ------------------------------------------------------------------ venv + torch
Write-Step "Creating $Venv (Python $Python)"
if (-not (Test-Path $Py)) { Invoke-Native 'uv venv' { uv venv --python $Python $Venv } }

Write-Step "Installing torch $Torch + torchvision $TorchVision ($Cuda)"
Invoke-Native 'torch install' {
  uv pip install --python $Py "torch==$Torch" "torchvision==$TorchVision" --index-url "https://download.pytorch.org/whl/$Cuda"
}
Invoke-Native 'build deps' { uv pip install --python $Py ninja numpy jaxtyping rich setuptools wheel }

# ------------------------------------------------------------------ gsplat
Write-Step "gsplat $GsplatRef"
if (-not (Test-Path $Gsplat)) {
  Invoke-Native 'git clone' { git clone https://github.com/nerfstudio-project/gsplat.git $Gsplat }
}
Invoke-Native 'git fetch' { git -C $Gsplat fetch --tags --quiet }
Invoke-Native 'git checkout' { git -C $Gsplat checkout --quiet $GsplatRef }
Invoke-Native 'git submodules' { git -C $Gsplat submodule update --init --recursive }

# gsplat itself: JIT build on first use (BUILD_NO_CUDA skips the ahead-of-time build)
$env:BUILD_NO_CUDA = '1'
Invoke-Native 'gsplat install' { uv pip install --python $Py --no-build-isolation -e $Gsplat }
Remove-Item Env:BUILD_NO_CUDA

# example trainer requirements, minus torch pins and Linux/optional extras
$reqFile = Join-Path $Gsplat 'examples\requirements.txt'
$skip = '^(torch|torchvision)\b|nvidia-ncore|ppisp|fused-bilagrid'
$req = Get-Content $reqFile | Where-Object { $_.Trim() -and -not $_.Trim().StartsWith('#') -and $_ -notmatch $skip }
$tmpReq = Join-Path $env:TEMP 'spectra-gsplat-requirements.txt'
$req | Set-Content -Encoding ascii $tmpReq
Write-Step 'Trainer requirements (fused-ssim compiles a CUDA extension, this takes a few minutes)'
Invoke-Native 'trainer requirements' { uv pip install --python $Py --no-build-isolation -r $tmpReq }

# ------------------------------------------------------------------ smoke test
if (-not $SkipSmokeTest) {
  Write-Step 'Compiling gsplat CUDA kernels + test render (first run can take 10-20 minutes)'
  Invoke-Native 'smoke test' { & $Py (Join-Path $PSScriptRoot 'gsplat_smoke.py') }
}
Write-Host 'Training environment ready. Next: spectra-capture train --scene <name>' -ForegroundColor Green
