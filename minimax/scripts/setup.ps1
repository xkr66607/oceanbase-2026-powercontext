# M3 one-click setup (idempotent).
# Creates a Python 3.12 venv, installs pinned dependencies, and imports spec v1
# plus the engineering evidence into an isolated embedded SeekDB directory.
# It never starts PowerContext, never starts the context server, and never
# deletes an existing upgraded SeekDB directory.

[CmdletBinding()]
param(
    [string]$Python = "",
    [string]$VenvDir = ".venv",
    [string]$DbPath = ".data/seekdb_m3",
    [switch]$SkipInstall
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

function Write-Step([string]$Message) { Write-Host "==> $Message" -ForegroundColor Cyan }
function Fail([string]$Message) { Write-Host "[SETUP FAIL] $Message" -ForegroundColor Red; exit 1 }

function Resolve-UnderRoot([string]$Path) {
    if ([System.IO.Path]::IsPathRooted($Path)) { return [System.IO.Path]::GetFullPath($Path) }
    return [System.IO.Path]::GetFullPath((Join-Path $Root $Path))
}

if (-not (Get-Command node -ErrorAction SilentlyContinue)) { Fail "Node.js is not on PATH" }
$nodeVersion = (& node --version).Trim()
$nodeMajor = [int](($nodeVersion.TrimStart("v").Split("."))[0])
if ($nodeMajor -lt 20) { Fail "Node.js >= 20 is required; found $nodeVersion" }
Write-Step "Node.js $nodeVersion"

$VenvPath = Resolve-UnderRoot $VenvDir
$VenvPython = Join-Path $VenvPath "Scripts\python.exe"
if (-not (Test-Path -LiteralPath $VenvPython)) {
    $base = $null
    if ($Python) {
        $base = @($Python)
    } else {
        if (Get-Command py -ErrorAction SilentlyContinue) {
            & py -3.12 -c "import sys; assert sys.version_info[:2] == (3, 12)" 2>$null
            if ($LASTEXITCODE -eq 0) { $base = @("py", "-3.12") }
        }
        if (-not $base -and (Get-Command python -ErrorAction SilentlyContinue)) {
            & python -c "import sys; assert sys.version_info[:2] == (3, 12)" 2>$null
            if ($LASTEXITCODE -eq 0) { $base = @("python") }
        }
    }
    if (-not $base) { Fail "Python 3.12 not found; pass -Python <path-to-python3.12>" }
    Write-Step "Creating Python 3.12 venv at $VenvPath"
    if ($base.Count -eq 1) { & $base[0] -m venv $VenvPath } else { & $base[0] $base[1] -m venv $VenvPath }
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $VenvPython)) { Fail "venv creation failed" }
} else {
    Write-Step "Reusing venv at $VenvPath"
}

$version = (& $VenvPython -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')").Trim()
if ($version -ne "3.12") { Fail "venv must use Python 3.12; found $version" }

if (-not $SkipInstall) {
    Write-Step "Installing pinned dependencies from requirements.lock"
    & $VenvPython -m pip install --disable-pip-version-check -r requirements.lock
    if ($LASTEXITCODE -ne 0) { Fail "pip install failed" }
}
& $VenvPython -B -c "import pylibseekdb, pymysql; print('dependencies import ok')"
if ($LASTEXITCODE -ne 0) { Fail "dependency import failed" }
& $VenvPython -m pip check
if ($LASTEXITCODE -ne 0) { Fail "pip check failed" }

Write-Step "Initializing embedded SeekDB + spec v1 + engineering evidence"
& $VenvPython -B scripts\demo_cli.py init --db $DbPath --json-out evidence\m3_setup.json
if ($LASTEXITCODE -ne 0) { Fail "SeekDB initialization failed" }

Write-Host ""
Write-Host "SETUP PASS" -ForegroundColor Green
Write-Host "  venv: $VenvPath"
Write-Host "  SeekDB: $DbPath (embedded; not a service)"
Write-Host "Next: .\scripts\run-demo.ps1"
exit 0