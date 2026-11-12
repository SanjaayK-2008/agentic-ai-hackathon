# Run the offline knowledge-layer demo (optionally after a final check).
param(
    [ValidateSet("all", "route", "guard", "escalate", "learning")]
    [string]$Scenario = "all",
    [switch]$Check
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$python = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) { $python = "python" }

$existing = $env:PYTHONPATH
if ($existing) { $env:PYTHONPATH = "$root;$existing" } else { $env:PYTHONPATH = $root }

if ($Check) {
    & $python scripts\final_check.py
    if ($LASTEXITCODE -ne 0) { throw "final check failed" }
}

& $python knowledge\demo\run_demo.py --scenario $Scenario
if ($LASTEXITCODE -ne 0) { throw "demo failed with exit code $LASTEXITCODE" }
