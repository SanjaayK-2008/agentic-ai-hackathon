# Bootstrap the knowledge layer: venv, deps, schema, final check.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

function Invoke-Step {
    param([string]$Name, [scriptblock]$Action)
    Write-Host "==> $Name"
    & $Action
    if ($LASTEXITCODE -ne 0) { throw "$Name failed with exit code $LASTEXITCODE" }
}

$venvPython = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPython)) {
    Invoke-Step "create virtual environment" { python -m venv .venv }
}
if (-not (Test-Path $venvPython)) { throw "python executable not found at $venvPython" }

Invoke-Step "upgrade pip" { & $venvPython -m pip install --upgrade pip }
Invoke-Step "install requirements" { & $venvPython -m pip install -r knowledge\requirements.txt }
Write-Host "==> apply database schema (optional)"
& $venvPython -m knowledge.db
if ($LASTEXITCODE -ne 0) { Write-Warning "database unavailable; continuing in offline mode" }
Invoke-Step "export state schema" { & $venvPython scripts\export_state_schema.py }
Invoke-Step "offline final check" { & $venvPython scripts\final_check.py }
Invoke-Step "environment doctor" { & $venvPython scripts\doctor.py --offline }

Write-Host "bootstrap complete: run .\scripts\run_demo.ps1 to see the demo"
