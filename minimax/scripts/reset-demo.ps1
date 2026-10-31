# Safe M3 demo reset. Only deletes explicitly named demo data under .data/.
# It never deletes evidence, source, spec, tests, or the M2 data directory.

[CmdletBinding()]
param(
    [string]$DbPath = ".data/seekdb_m3",
    [string]$StateFile = ".data/m3_powercontext.json",
    [switch]$Force
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
$DataRoot = [System.IO.Path]::GetFullPath((Join-Path $Root ".data"))

function Resolve-UnderRoot([string]$Path) {
    if ([System.IO.Path]::IsPathRooted($Path)) { return [System.IO.Path]::GetFullPath($Path) }
    return [System.IO.Path]::GetFullPath((Join-Path $Root $Path))
}

function Assert-DemoDataPath([string]$Path) {
    $full = Resolve-UnderRoot $Path
    $prefix = $DataRoot + [System.IO.Path]::DirectorySeparatorChar
    if ($full -eq $DataRoot -or -not $full.StartsWith($prefix, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "refusing to remove outside .data/: $full"
    }
    $relative = $full.Substring($DataRoot.Length).TrimStart("\", "/")
    $allowed = @("seekdb_m3", "m3_powercontext.json", "m3_powercontext")
    if (-not ($allowed -contains $relative)) {
        throw "refusing to remove unapproved demo path: $relative"
    }
    return $full
}

$targets = @()
foreach ($candidate in @($DbPath, $StateFile)) {
    $full = Assert-DemoDataPath $candidate
    if (Test-Path -LiteralPath $full) { $targets += $full }
}
if (-not $targets) {
    Write-Host "RESET PASS (nothing to remove)" -ForegroundColor Green
    exit 0
}

Write-Host "About to remove demo data only:"
$targets | ForEach-Object { Write-Host "  $_" }
if (-not $Force) {
    $answer = Read-Host "Continue? [y/N]"
    if ($answer -notin @("y", "Y", "yes", "YES")) {
        Write-Host "RESET CANCELLED" -ForegroundColor Yellow
        exit 0
    }
}
foreach ($target in $targets) {
    Remove-Item -LiteralPath $target -Recurse -Force
}
Write-Host "RESET PASS" -ForegroundColor Green
exit 0