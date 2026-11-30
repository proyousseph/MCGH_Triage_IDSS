$ErrorActionPreference = "Stop"

Set-Location -LiteralPath $PSScriptRoot

$python = Join-Path $PSScriptRoot ".venv-py313\Scripts\python.exe"
$streamlit = Join-Path $PSScriptRoot ".venv-py313\Scripts\streamlit.exe"

if (-not (Test-Path -LiteralPath $python)) {
    Write-Host "Creating the Python 3.13 virtual environment (.venv-py313)..." -ForegroundColor Cyan
    py -3.13 -m venv .venv-py313
}

if (-not (Test-Path -LiteralPath $streamlit)) {
    Write-Host "Installing the project libraries..." -ForegroundColor Cyan
    & $python -m pip install -r requirements.txt
}

Write-Host "Starting MCGH Patient Triage IDSS..." -ForegroundColor Green
& $streamlit run app.py
