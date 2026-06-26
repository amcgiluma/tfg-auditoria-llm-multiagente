# run.ps1 — Inicia el panel de control web en http://localhost:8080
# Ejecutar desde cualquier directorio:
#   .\interfaz\run.ps1   (desde la raíz del proyecto)
#   .\run.ps1            (desde dentro de interfaz/)

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $scriptDir

# Usar el .venv del proyecto (contiene fastapi, uvicorn, httpx)
# Instalación si falta: .venv\Scripts\python.exe -m pip install fastapi uvicorn httpx
$python = Join-Path $scriptDir "..\.venv\Scripts\python.exe"

if (-not (Test-Path $python)) {
    Write-Error "No se encontró .venv. Ejecuta primero desde la raíz del proyecto:`n  python -m venv .venv`n  .\.venv\Scripts\pip install -r requirements.txt fastapi uvicorn httpx"
    exit 1
}

Write-Host "Iniciando panel en http://localhost:8080 ..." -ForegroundColor Cyan
& $python app.py
