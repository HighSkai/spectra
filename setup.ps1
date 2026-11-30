<#
.SYNOPSIS
  Installs Spectra (see capture/scripts/setup.ps1). Run from this folder: .\setup.ps1
#>
[CmdletBinding()]
param([string]$Python = "", [switch]$NoShortcut)
& (Join-Path $PSScriptRoot "capture\scripts\setup.ps1") -Python $Python -NoShortcut:$NoShortcut
