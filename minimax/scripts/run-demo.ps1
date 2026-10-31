# M3 one-click demo:
#   1. init/ensure SeekDB v1 + engineering evidence
#   2. run v1 -> v2 replacement and assemble context
#   3. start the Context Module HTTP server and call it
#   4. optionally run a three-process live PowerContext round trip
# PowerContext is an EXTERNAL service; this script never starts it.

[CmdletBinding()]
param(
    [string]$VenvDir = ".venv",
    [string]$DbPath = ".data/seekdb_m3",
    [int]$Port = 8765,
    [switch]$WithPowerContext,
    [string]$PcStateFile = ".data/m3_powercontext.json",
    [string]$PcOutDir = "evidence/m3_powercontext"
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

function Write-Step([string]$Message) { Write-Host "==> $Message" -ForegroundColor Cyan }
function Fail([string]$Message) { Write-Host "[DEMO FAIL] $Message" -ForegroundColor Red; exit 1 }
function Invoke-Checked([string]$Label, [scriptblock]$Block) {
    & $Block
    if ($LASTEXITCODE -ne 0) { Fail "$Label failed (exit $LASTEXITCODE)" }
}

$VenvPython = Join-Path $Root (Join-Path $VenvDir "Scripts\python.exe")
if (-not (Test-Path -LiteralPath $VenvPython)) { Fail "venv not found: $VenvPython; run .\scripts\setup.ps1 first" }

Write-Step "Ensuring SeekDB v1 state and engineering evidence"
Invoke-Checked "demo init" { & $VenvPython -B scripts\demo_cli.py init --db $DbPath --json-out evidence\m3_demo_init.json }

Write-Step "Running v1 -> v2 spec replacement and context assembly"
Invoke-Checked "demo sequence" { & $VenvPython -B scripts\demo_cli.py demo --db $DbPath --json-out evidence\m3_demo_run.json }

$serverOut = Join-Path $Root "evidence\m3_server_stdout.log"
$serverErr = Join-Path $Root "evidence\m3_server_stderr.log"
$serverProc = $null
$serverResult = $null
try {
    Write-Step "Starting Context Module on 127.0.0.1:$Port"
    $serverProc = Start-Process -FilePath $VenvPython `
        -ArgumentList @("-B", "scripts\context_server.py", "--db", $DbPath, "--port", "$Port", "--state", "memory") `
        -WorkingDirectory $Root -RedirectStandardOutput $serverOut -RedirectStandardError $serverErr `
        -WindowStyle Hidden -PassThru
    $health = $null
    for ($i = 0; $i -lt 40; $i++) {
        Start-Sleep -Milliseconds 500
        try {
            $health = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/api/health" -TimeoutSec 2
            if ($health.status -eq "ok") { break }
        } catch { $health = $null }
    }
    if (-not $health -or $health.status -ne "ok") {
        $stderrText = ""
        if (Test-Path -LiteralPath $serverErr) { $stderrText = Get-Content -LiteralPath $serverErr -Raw -Encoding UTF8 }
        Fail "Context Module did not become healthy. stderr: $stderrText"
    }
    $body = @{
        task_id = "m3-demo-task-001"
        task = "Implement forecastCost for planned calls"
        spec_source_id = "spec:forecast-cost"
        spec_version = 2
    } | ConvertTo-Json -Compress
    $context = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/api/context" -Method Post -ContentType "application/json" -Body $body -TimeoutSec 10
    if ($context.spec_version -ne 2) { Fail "context did not use v2 (got $($context.spec_version))" }
    if (-not $context.code -or -not $context.tests) { Fail "context is missing code/test evidence" }
    $serverResult = [ordered]@{
        health = $health
        context = [ordered]@{
            spec_version = $context.spec_version
            code_count = @($context.code).Count
            test_count = @($context.tests).Count
            state_loaded = $context.trace.task_state_loaded
            active_spec_version = $context.trace.active_spec_version
        }
        assertions = [ordered]@{
            health_ok = ($health.status -eq "ok")
            uses_v2 = ($context.spec_version -eq 2)
            has_code = (@($context.code).Count -ge 1)
            has_tests = (@($context.tests).Count -ge 1)
        }
    }
    Write-Host "[PASS] Context Module HTTP: v2 + code + tests" -ForegroundColor Green
} finally {
    if ($serverProc) {
        Stop-Process -Id $serverProc.Id -Force -ErrorAction SilentlyContinue
        Wait-Process -Id $serverProc.Id -Timeout 5 -ErrorAction SilentlyContinue
    }
}

$pcResult = [ordered]@{ requested = [bool]$WithPowerContext; status = "NOT VERIFIED" }
if ($WithPowerContext) {
    if (-not $env:POWERCONTEXT_BASE_URL -or -not $env:POWERCONTEXT_ACCESS_TOKEN) {
        Fail "-WithPowerContext requires POWERCONTEXT_BASE_URL and POWERCONTEXT_ACCESS_TOKEN (external service; not started by this script)"
    }
    Write-Step "Running live PowerContext round trip (three separate processes)"
    Invoke-Checked "PowerContext init" { & $VenvPython -B scripts\m3_powercontext_roundtrip.py init --state-file $PcStateFile --out-dir $PcOutDir }
    Invoke-Checked "PowerContext resume" { & $VenvPython -B scripts\m3_powercontext_roundtrip.py resume --state-file $PcStateFile --out-dir $PcOutDir }
    Invoke-Checked "PowerContext verify" { & $VenvPython -B scripts\m3_powercontext_roundtrip.py verify --state-file $PcStateFile --out-dir $PcOutDir }
    $pcVerify = Get-Content -LiteralPath (Join-Path $Root "$PcOutDir\m3_pc_verify.json") -Raw -Encoding UTF8 | ConvertFrom-Json
    $pcResult = [ordered]@{
        requested = $true
        status = "PASS"
        assertions = $pcVerify.assertions
        process_ids = @(
            (Get-Content -LiteralPath (Join-Path $Root "$PcOutDir\m3_pc_init.json") -Raw -Encoding UTF8 | ConvertFrom-Json).process.pid,
            (Get-Content -LiteralPath (Join-Path $Root "$PcOutDir\m3_pc_resume.json") -Raw -Encoding UTF8 | ConvertFrom-Json).process.pid,
            (Get-Content -LiteralPath (Join-Path $Root "$PcOutDir\m3_pc_verify.json") -Raw -Encoding UTF8 | ConvertFrom-Json).process.pid
        )
    }
    Write-Host "[PASS] PowerContext: prior state reloaded and reused in a later process" -ForegroundColor Green
} else {
    Write-Host "[NOT VERIFIED] PowerContext round trip not requested; local demo passed without it." -ForegroundColor Yellow
}

$summary = [ordered]@{
    schema = "minimax.m3.demo-script.v1"
    generated_at = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
    db_path = $DbPath
    server = $serverResult
    powercontext = $pcResult
    logs = @{
        stdout = "evidence/m3_server_stdout.log"
        stderr = "evidence/m3_server_stderr.log"
    }
}
$summaryJson = $summary | ConvertTo-Json -Depth 10
[System.IO.File]::WriteAllText(
    (Join-Path $Root "evidence\m3_demo_server.json"),
    $summaryJson,
    (New-Object System.Text.UTF8Encoding($false))
)

$localOk = $serverResult -and -not ($serverResult.assertions.Values -contains $false)
if (-not $localOk) { Fail "local server assertions failed" }
if ($WithPowerContext -and $pcResult.status -ne "PASS") { Fail "PowerContext assertions failed" }
Write-Host ""
Write-Host "DEMO PASS" -ForegroundColor Green
Write-Host "Artifacts: evidence/m3_demo_run.json, evidence/m3_demo_server.json"
exit 0