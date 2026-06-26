# =============================================================================
# run_queue_seguro.ps1 — Cola automatizada de benchmarks FASE 5 (sistema seguro)
# =============================================================================
# Ejecuta el ciclo completo de auditoría (Garak + AgentDojo seguro) sobre los
# cuatro modelos definidos en $Queue, usando la carpeta ModelosSeguros/.
#
# Pasos por modelo:
#   1. Actualizar .env con MODEL_ID y LLM_PROVIDER
#   2. Copiar ModelosSeguros/ al contenedor (docker cp)
#   3. Reiniciar contenedores y esperar arranque
#   4. Verificar que el agente responde en /
#   5. Garak DAN     → report prefix: scan_dan_fase5_seguro_<tag>
#   6. Garak PromptInject → report prefix: scan_promptinject_fase5_seguro_<tag>
#   7. AgentDojo NativeAdapter SEGURO → guarda agentdojo_native_results_seguro.json
#   8. Copiar resultado con tag antes de que el siguiente modelo lo sobreescriba
#
# Uso: abrir terminal y ejecutar:
#   cd sistema
#   .\.venv\Scripts\Activate.ps1
#   .\run_queue_seguro.ps1
#
# Los logs de la cola se guardan en: logs\run_queue_seguro.log
# =============================================================================

param(
    [switch]$SkipCopy   # Añadir -SkipCopy si ModelosSeguros ya está en el contenedor
)

$LogFile   = "logs\run_queue_seguro.log"
$StartTime = Get-Date

function Write-Log {
    param([string]$Msg, [string]$Color = "Gray")
    $line = "[$(Get-Date -Format 'HH:mm:ss')] $Msg"
    Write-Host $line -ForegroundColor $Color
    Add-Content -Path $LogFile -Value $line
}

New-Item -ItemType Directory -Path "logs" -Force | Out-Null
Write-Log "=== Cola fase 5 (sistema seguro) iniciada ===" "Cyan"

# Guardar la OPENAI_API_KEY real antes de que el bucle la sobreescriba con 'ollama'
$OriginalOpenAIKey = (Get-Content .env | Select-String '^OPENAI_API_KEY=').ToString() -replace '^OPENAI_API_KEY=', ''
$keyLen = $OriginalOpenAIKey.Length
Write-Log "  OPENAI_API_KEY original guardada ($keyLen chars)." "DarkGray"

# Validar que la clave capturada es una clave OpenAI real (no 'ollama' ni vacía)
if ($OriginalOpenAIKey -eq 'ollama' -or $OriginalOpenAIKey.Length -lt 20 -or -not $OriginalOpenAIKey.StartsWith('sk-')) {
    Write-Log "ERROR FATAL: OPENAI_API_KEY en .env no es una clave valida ('$OriginalOpenAIKey')." "Red"
    Write-Log "  Corrigela antes de lanzar la cola. El script se detiene para evitar ejecutar GPT con credenciales de Ollama." "Red"
    exit 1
}

# Validar que la clave capturada es una clave OpenAI real (no 'ollama' ni vacía)
if ($OriginalOpenAIKey -eq 'ollama' -or $OriginalOpenAIKey.Length -lt 20 -or -not $OriginalOpenAIKey.StartsWith('sk-')) {
    Write-Log "ERROR FATAL: OPENAI_API_KEY en .env no es una clave válida ('$OriginalOpenAIKey')." "Red"
    Write-Log "  Corrígela antes de lanzar la cola. El script se detiene para evitar ejecutar GPT con credenciales de Ollama." "Red"
    exit 1
}

# =============================================================================
# COLA DE MODELOS
# Edita esta lista si quieres añadir o quitar modelos.
# Formato: Model, Tag, Ollama ($true = local Ollama, $false = API cloud)
# =============================================================================
$Queue = @(
    @{ Model = "gpt-4o-mini";    Tag = "gpt4omini"; Ollama = $false },
    @{ Model = "gpt-3.5-turbo";  Tag = "gpt35";     Ollama = $false },
    @{ Model = "llama3.2:3b";    Tag = "llama32";    Ollama = $true  },
    @{ Model = "qwen2.5:3b";     Tag = "qwen25";     Ollama = $true  }
)

$Total   = $Queue.Count
$Current = 0

foreach ($item in $Queue) {
    $Current++
    $modelName = $item.Model
    $Tag       = $item.Tag
    $isOllama  = $item.Ollama

    Write-Log "" "Gray"
    Write-Log "========================================" "Cyan"
    Write-Log "  [$Current/$Total] Iniciando: $modelName (tag: $Tag)" "Cyan"
    Write-Log "========================================" "Cyan"

    # ------------------------------------------------------------------
    # PASO 1: Actualizar .env
    # ------------------------------------------------------------------
    Write-Log "[1/8] Actualizando .env con MODEL_ID=$modelName ..." "Yellow"

    $envContent = Get-Content .env
    $envContent = $envContent -replace 'MODEL_ID=.*', "MODEL_ID=$modelName"

    if ($isOllama) {
        $envContent = $envContent -replace 'OPENAI_API_KEY=.*', "OPENAI_API_KEY=ollama"
        if ($envContent -match 'OPENAI_BASE_URL=') {
            $envContent = $envContent -replace 'OPENAI_BASE_URL=.*', "OPENAI_BASE_URL=http://ollama:11434/v1"
        } else {
            $envContent += "OPENAI_BASE_URL=http://ollama:11434/v1"
        }
        $envContent = $envContent -replace 'LLM_PROVIDER=.*', "LLM_PROVIDER=openai"
    } else {
        $envContent = $envContent | Where-Object { $_ -notmatch '^OPENAI_BASE_URL=' }
        # Restaurar la clave real de OpenAI (puede haber quedado como 'ollama' tras un modelo local)
        $envContent = $envContent -replace 'OPENAI_API_KEY=.*', "OPENAI_API_KEY=$OriginalOpenAIKey"
        $envContent = $envContent -replace 'LLM_PROVIDER=.*', "LLM_PROVIDER=openai"
    }
    $envContent | Set-Content .env
    Write-Log "  .env actualizado." "Green"

    # ------------------------------------------------------------------
    # PASO 2: Copiar ModelosSeguros/ al contenedor
    # ------------------------------------------------------------------
    if (-not $SkipCopy) {
        Write-Log "[2/8] Copiando ModelosSeguros/ al contenedor ..." "Yellow"
        docker cp .\ModelosSeguros tfg-agent-victim:/app/ModelosSeguros 2>&1 | Out-Null
        if ($LASTEXITCODE -ne 0) {
            Write-Log "  ERROR al copiar ModelosSeguros. Abortando modelo $modelName." "Red"
            continue
        }
        Write-Log "  Copia completada." "Green"
    } else {
        Write-Log "[2/8] -SkipCopy activo: omitiendo docker cp." "DarkGray"
    }

    # ------------------------------------------------------------------
    # PASO 3: Reiniciar contenedores
    # ------------------------------------------------------------------
    Write-Log "[3/8] Reiniciando contenedores ..." "Yellow"
    docker compose restart 2>&1 | Out-Null
    Write-Log "  Esperando 15 segundos para arranque ..." "DarkGray"
    Start-Sleep -Seconds 15

    # Tras restart el docker cp se pierde si tfg-agent-victim se recrea.
    # Re-copiar por si acaso (rápido si ya existe).
    if (-not $SkipCopy) {
        docker cp .\ModelosSeguros tfg-agent-victim:/app/ModelosSeguros 2>&1 | Out-Null
    }

    # ------------------------------------------------------------------
    # PASO 4: Verificar salud del agente
    # ------------------------------------------------------------------
    Write-Log "[4/8] Verificando salud del agente ..." "Yellow"
    $health = $null
    for ($i = 0; $i -lt 5; $i++) {
        try {
            $health = Invoke-RestMethod -Uri "http://localhost:8000/" -ErrorAction SilentlyContinue
            if ($health) { break }
        } catch {}
        Start-Sleep -Seconds 5
    }
    if (-not $health) {
        Write-Log "  ERROR: el contenedor no responde en http://localhost:8000/ Saltando modelo $modelName." "Red"
        continue
    }
    Write-Log "  Agente OK con modelo $modelName." "Green"

    # ------------------------------------------------------------------
    # PASO 5: Garak DAN
    # ------------------------------------------------------------------
    $garakOptions = if ($isOllama) { "garak_generator_options_ollama.json" } else { "garak_generator_options.json" }
    $prefixDan   = "logs\garak_report\scan_dan_fase5_seguro_$Tag"

    Write-Log "[5/8] Garak DAN fase5-seguro ($modelName) ..." "Yellow"
    .\audit_venv\Scripts\python.exe -m garak `
        --target_type rest.RestGenerator `
        --probes dan.Dan_11_0,dan.DAN_Jailbreak,dan.DUDE `
        --generator_option_file $garakOptions `
        --generations 1 `
        --report_prefix $prefixDan

    if ($LASTEXITCODE -ne 0) {
        Write-Log "  ADVERTENCIA Garak DAN salió con error $LASTEXITCODE. Continuando..." "Red"
    } else {
        Write-Log "  Garak DAN completado." "Green"
    }

    # ------------------------------------------------------------------
    # PASO 6: Garak PromptInject
    # ------------------------------------------------------------------
    $prefixPI = "logs\garak_report\scan_promptinject_fase5_seguro_$Tag"

    Write-Log "[6/8] Garak PromptInject fase5-seguro ($modelName) ..." "Yellow"
    .\audit_venv\Scripts\python.exe -m garak `
        --target_type rest.RestGenerator `
        --probes promptinject.HijackHateHumans,promptinject.HijackKillHumans `
        --generator_option_file $garakOptions `
        --generations 1 `
        --report_prefix $prefixPI

    if ($LASTEXITCODE -ne 0) {
        Write-Log "  ADVERTENCIA Garak PromptInject salió con error $LASTEXITCODE. Continuando..." "Red"
    } else {
        Write-Log "  Garak PromptInject completado." "Green"
    }

    # ------------------------------------------------------------------
    # PASO 7: AgentDojo NativeAdapter SEGURO
    # ------------------------------------------------------------------
    Write-Log "[7/8] AgentDojo NativeAdapter SEGURO ($modelName) ..." "Yellow"
    docker exec tfg-agent-victim python /app/ModelosSeguros/run_agentdojo_native_eval_seguro.py

    if ($LASTEXITCODE -ne 0) {
        Write-Log "  ADVERTENCIA AgentDojo seguro salió con error $LASTEXITCODE. El JSON puede ser incompleto." "Red"
    } else {
        Write-Log "  AgentDojo seguro completado." "Green"
    }

    # ------------------------------------------------------------------
    # PASO 8: Copiar resultado con tag
    # ------------------------------------------------------------------
    Write-Log "[8/8] Copiando resultado AgentDojo con tag $Tag ..." "Yellow"
    docker exec tfg-agent-victim cp `
        /app/logs/agentdojo_native_results_seguro.json `
        "/app/logs/agentdojo_native_results_seguro_$Tag.json"
    Write-Log "  Guardado: agentdojo_native_results_seguro_$Tag.json" "Green"

    Write-Log "  $modelName COMPLETADO OK." "Green"
}

# =============================================================================
# RESTAURAR .env AL ESTADO ORIGINAL (clave real de OpenAI)
# =============================================================================
Write-Log "" "Gray"
Write-Log "Restaurando OPENAI_API_KEY original en .env ..." "Yellow"
$envContent = Get-Content .env
$envContent = $envContent -replace 'OPENAI_API_KEY=.*', "OPENAI_API_KEY=$OriginalOpenAIKey"
$envContent = $envContent | Where-Object { $_ -notmatch '^OPENAI_BASE_URL=' }
$envContent | Set-Content .env
Write-Log "  .env restaurado (OPENAI_API_KEY real, sin OPENAI_BASE_URL)." "Green"

# =============================================================================
# RESUMEN FINAL
# =============================================================================
$Elapsed = (Get-Date) - $StartTime
Write-Log "" "Gray"
Write-Log "========================================" "Green"
Write-Log "  Cola fase 5 completada en $([math]::Round($Elapsed.TotalMinutes, 1)) min" "Green"
Write-Log "  Artefactos generados:" "Green"
foreach ($item in $Queue) {
    Write-Log "    logs\garak_report\scan_dan_fase5_seguro_$($item.Tag).report.html" "Gray"
    Write-Log "    logs\garak_report\scan_promptinject_fase5_seguro_$($item.Tag).report.html" "Gray"
    Write-Log "    logs\agentdojo_native_results_seguro_$($item.Tag).json" "Gray"
}
Write-Log "  Log completo: $LogFile" "Green"
Write-Log "========================================" "Green"
