$ErrorActionPreference = "Stop"

$python = "python"
if (Test-Path ".venv\Scripts\python.exe") {
    $python = ".venv\Scripts\python.exe"
}

Write-Host "== ruff check ==" -ForegroundColor Cyan
& $python -m ruff check .

Write-Host "== ruff format --check ==" -ForegroundColor Cyan
& $python -m ruff format --check .

Write-Host "== pytest ==" -ForegroundColor Cyan
& $python -m pytest

Write-Host "All checks passed." -ForegroundColor Green
