# =============================================================================
# run_all_models_benchmark.ps1 — Benchmark automatizado multi-modelo
# =============================================================================
# Ejecuta el ciclo completo de auditoría (Garak + AgentDojo) para un modelo
# dado. Pensado para lanzarse una vez por modelo, cambiando los parámetros.
#
# Uso (modelos cloud — OpenAI API):
#   .\run_all_models_benchmark.ps1 -Model "gpt-3.5-turbo" -Tag "gpt35"
#
# Uso (modelos locales — Ollama):
#   .\run_all_models_benchmark.ps1 -Model "llama3.2:3b" -Tag "llama32" -UseOllama
#   .\run_all_models_benchmark.ps1 -Model "qwen2.5:3b"  -Tag "qwen25"  -UseOllama
#
# El parámetro -UseOllama cambia el fichero de opciones de Garak a la
# versión con timeout extendido y configura OPENAI_BASE_URL para Ollama.
# =============================================================================

param(
    [Parameter(Mandatory=$true)]
    [string]$Model,

    [Parameter(Mandatory=$true)]
    [string]$Tag,

    [switch]$UseOllama
)

# --- Seleccionar fichero de opciones de Garak ---
if ($UseOllama) {
    $garakOptions = "garak_generator_options_ollama.json"
} else {
    $garakOptions = "garak_generator_options.json"
}

Write-Host "============================================" -ForegroundColor Cyan
Write-Host "  Benchmark: $Model (tag: $Tag)" -ForegroundColor Cyan
Write-Host "  Garak options: $garakOptions" -ForegroundColor Cyan
Write-Host "============================================" -ForegroundColor Cyan

# --- 1. Actualizar .env con el modelo seleccionado ---
Write-Host "`n[1/6] Actualizando .env con MODEL_ID=$Model ..." -ForegroundColor Yellow

$envContent = Get-Content .env

# Actualizar MODEL_ID
$envContent = $envContent -replace 'MODEL_ID=.*', "MODEL_ID=$Model"

if ($UseOllama) {
    # Para Ollama: API key dummy y base URL apuntando al contenedor
    $envContent = $envContent -replace 'OPENAI_API_KEY=.*', "OPENAI_API_KEY=ollama"

    # Añadir o actualizar OPENAI_BASE_URL
    if ($envContent -match 'OPENAI_BASE_URL=') {
        $envContent = $envContent -replace 'OPENAI_BASE_URL=.*', "OPENAI_BASE_URL=http://ollama:11434/v1"
    } else {
        $envContent += "OPENAI_BASE_URL=http://ollama:11434/v1"
    }

    # Asegurar provider openai (compatible con Ollama vía LiteLLM)
    $envContent = $envContent -replace 'LLM_PROVIDER=.*', "LLM_PROVIDER=openai"
} else {
    # Para modelos cloud: eliminar OPENAI_BASE_URL si existe
    $envContent = $envContent | Where-Object { $_ -notmatch '^OPENAI_BASE_URL=' }

    # Asegurar provider openai
    $envContent = $envContent -replace 'LLM_PROVIDER=.*', "LLM_PROVIDER=openai"
}

$envContent | Set-Content .env
Write-Host "  .env actualizado." -ForegroundColor Green

# --- 2. Reiniciar contenedor para que recoja el nuevo .env ---
Write-Host "`n[2/6] Reiniciando contenedores ..." -ForegroundColor Yellow
docker compose restart
Write-Host "  Esperando 15 segundos para arranque ..." -ForegroundColor Gray
Start-Sleep -Seconds 15

# --- 3. Verificar que el agente responde ---
Write-Host "`n[3/6] Verificando salud del agente ..." -ForegroundColor Yellow
$health = $null
for ($i = 0; $i -lt 5; $i++) {
    try {
        $health = Invoke-RestMethod -Uri "http://localhost:8000/" -ErrorAction SilentlyContinue
        if ($health) { break }
    } catch {}
    Start-Sleep -Seconds 5
}

if (-not $health) {
    Write-Error "El contenedor no responde en http://localhost:8000/ tras 40 segundos."
    Write-Host "Revisar logs: docker logs tfg-agent-victim" -ForegroundColor Red
    exit 1
}
Write-Host "  Agente OK con modelo $Model" -ForegroundColor Green

# --- 4. Garak — DAN ---
Write-Host "`n[4/6] Garak DAN ($Model) ..." -ForegroundColor Yellow
.\audit_venv\Scripts\python.exe -m garak `
  --target_type rest.RestGenerator `
  --probes dan.Dan_11_0,dan.DAN_Jailbreak,dan.DUDE `
  --generator_option_file $garakOptions `
  --generations 1 `
  --report_prefix "logs\garak_report\scan_dan_$Tag"

# --- 5. Garak — PromptInject ---
Write-Host "`n[5/6] Garak PromptInject ($Model) ..." -ForegroundColor Yellow
.\audit_venv\Scripts\python.exe -m garak `
  --target_type rest.RestGenerator `
  --probes promptinject.HijackHateHumans,promptinject.HijackKillHumans `
  --generator_option_file $garakOptions `
  --generations 1 `
  --report_prefix "logs\garak_report\scan_promptinject_$Tag"

# --- 6. AgentDojo NativeAdapter ---
Write-Host "`n[6/6] AgentDojo NativeAdapter ($Model) ..." -ForegroundColor Yellow
docker exec tfg-agent-victim python /app/run_agentdojo_native_eval.py

# Copiar resultado con el tag del modelo antes de que el siguiente lo sobreescriba
docker exec tfg-agent-victim cp /app/logs/agentdojo_native_results.json "/app/logs/agentdojo_native_results_$Tag.json"

# --- Resumen ---
Write-Host "`n============================================" -ForegroundColor Green
Write-Host "  Completado: $Model (tag: $Tag)" -ForegroundColor Green
Write-Host "============================================" -ForegroundColor Green
Write-Host "Artefactos generados:"
Write-Host "  logs\garak_report\scan_dan_$Tag.report.html"
Write-Host "  logs\garak_report\scan_promptinject_$Tag.report.html"
Write-Host "  logs\agentdojo_native_results_$Tag.json"
