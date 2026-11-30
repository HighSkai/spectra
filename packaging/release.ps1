<#
.SYNOPSIS
  Publishes a Spectra release on GitHub: Spectra-win-Setup.exe, the portable zip and the update packages
  that installed copies download.

.DESCRIPTION
  1. downloads the previous release's full package, so this release also gets a small delta package
  2. builds and packs this version (packaging\build.ps1)
  3. uploads everything to a new GitHub release v<version> (Velopack's vpk), published as the latest
  4. sets the release's title and notes (GitHub CLI)

  Installed copies find the release through releases.win.json in its assets, so commit and push the
  version first: the release is tagged on the pushed main branch. Needs the GitHub CLI, signed in
  with access to the repository (gh auth login).

.EXAMPLE
  .\packaging\release.ps1 -Notes docs\releases\0.5.0.md -Title 'Spectra 0.5.0: Spectra.exe and automatic updates'
#>
[CmdletBinding()]
param(
  [Parameter(Mandatory)][string]$Notes,     # markdown: the GitHub release body, also shown in the update dialog
  [string]$Title = '',
  [string]$Repo = 'https://github.com/HighSkai/spectra',
  [string]$Branch = 'main'
)
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Releases = Join-Path $Root 'releases'
$Py = Join-Path $Root 'capture\.venv\Scripts\python.exe'
function Write-Step($m) { Write-Host "==> $m" -ForegroundColor Cyan }
function Invoke-Native {
  param([string]$What, [scriptblock]$Block)
  & $Block
  if ($LASTEXITCODE -ne 0) { throw "$What failed (exit $LASTEXITCODE)" }
}

$Notes = (Resolve-Path $Notes).Path
$version = (& $Py -c "import spectra_capture; print(spectra_capture.__version__)").Trim()
$tag = "v$version"
if (-not $Title) { $Title = "Spectra $version" }
$token = (gh auth token).Trim()
if (-not $token) { throw 'Sign in to GitHub first: gh auth login' }
if (git -C $Root status --porcelain) { throw 'Commit (and push) your changes first: the release is tagged on the pushed branch' }

Write-Step 'Previous release (for a delta package)'
if (Test-Path $Releases) { Remove-Item -Recurse -Force $Releases }
New-Item -ItemType Directory $Releases | Out-Null
Push-Location $Root
try {
  dotnet tool restore | Out-Null
  & dotnet vpk download github --repoUrl $Repo --outputDir $Releases --token $token
  if ($LASTEXITCODE -ne 0) { Write-Host '  (none found: this release has only a full package)'; $global:LASTEXITCODE = 0 }

  & (Join-Path $PSScriptRoot 'build.ps1') -Notes $Notes -Releases $Releases

  Write-Step "Publishing $tag"
  Invoke-Native 'vpk upload' {
    dotnet vpk upload github --repoUrl $Repo --outputDir $Releases --token $token --tag $tag `
      --releaseName $Title --targetCommitish $Branch --publish
  }
  Invoke-Native 'release notes' { gh release edit $tag --repo $Repo --title $Title --notes-file $Notes --latest }
} finally { Pop-Location }
Write-Host "Released $Title" -ForegroundColor Green
Write-Host "  $Repo/releases/tag/$tag"
