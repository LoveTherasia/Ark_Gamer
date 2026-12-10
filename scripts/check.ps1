$ErrorActionPreference = "Stop"

$python = "python"
if (Test-Path ".venv\Scripts\python.exe") {
    $python = ".venv\Scripts\python.exe"
}

function Invoke-Checked {
    param(
        [Parameter(Mandatory = $true)][string]$Name,
        [Parameter(Mandatory = $true)][scriptblock]$Command
    )

    Write-Host "== $Name ==" -ForegroundColor Cyan
    & $Command
    if ($LASTEXITCODE -ne 0) {
        $code = $LASTEXITCODE
        Write-Host "FAILED: $Name (exit code $code)" -ForegroundColor Red
        exit $code
    }
}

Invoke-Checked "ruff check" { & $python -m ruff check . }
Invoke-Checked "ruff format --check" { & $python -m ruff format --check . }
Invoke-Checked "pytest" { & $python -m pytest }

Write-Host "All checks passed." -ForegroundColor Green
