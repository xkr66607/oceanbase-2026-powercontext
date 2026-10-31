# M3 one-click verification. Exit codes: 0 PASS, 2 PARTIAL, 1 FAIL.
# PowerContext is external: without POWERCONTEXT_BASE_URL/ACCESS_TOKEN the
# live-reuse item is honestly reported as NOT VERIFIED (exit 2).

[CmdletBinding()]
param(
    [string]$VenvDir = ".venv",
    [switch]$RequirePowerContext,
    [string]$Output = "evidence/m3_acceptance_result.json"
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$VenvPython = Join-Path $Root (Join-Path $VenvDir "Scripts\python.exe")
if (-not (Test-Path -LiteralPath $VenvPython)) {
    Write-Host "[VERIFY FAIL] venv not found: $VenvPython; run .\scripts\setup.ps1 first" -ForegroundColor Red
    exit 1
}

$verifyArgs = @("-B", "scripts\verify_all.py", "--output", $Output)
if ($RequirePowerContext) { $verifyArgs += "--require-powercontext" }
& $VenvPython @verifyArgs
$code = $LASTEXITCODE
Write-Host "VERIFY EXIT=$code"
exit $code