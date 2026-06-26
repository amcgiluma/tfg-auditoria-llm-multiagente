# =============================================================================
# run_queue.ps1 — Cola automática de benchmarks multi-modelo
# =============================================================================
# Espera a que termine el benchmark que está corriendo ahora mismo (gpt-3.5-turbo)
# y luego ejecuta los modelos restantes en orden, sin supervisión.
#
# Uso: abrir una terminal nueva y ejecutar:
#   cd sistema
#   .\.venv\Scripts\Activate.ps1
#   .\run_queue.ps1
#
# Al terminar cada modelo se guarda un fichero de resultados con su tag.
# Los logs de esta cola se guardan en logs\run_queue.log
# =============================================================================

$LogFile   = "logs\run_queue.log"
$StartTime = Get-Date

function Write-Log {
    param([string]$Msg, [string]$Color = "Gray")
    $line = "[$(Get-Date -Format 'HH:mm:ss')] $Msg"
    Write-Host $line -ForegroundColor $Color
    Add-Content -Path $LogFile -Value $line
}

New-Item -ItemType Directory -Path "logs" -Force | Out-Null
Write-Log "=== Cola de benchmarks iniciada ===" "Cyan"

# =============================================================================
# PASO 0: esperar a que termine el benchmark actual (gpt-3.5-turbo / gpt35)
# Detectamos el fin cuando aparece el fichero de resultado de AgentDojo del
# modelo actual. Si ya existe de una ejecución anterior, esperamos además a
# que ningún proceso garak esté corriendo.
# =============================================================================

$SentinelFile = "logs\agentdojo_native_results_gpt35.json"
$MaxWaitMin   = 120   # tiempo máximo de espera en minutos antes de abortar
$PollSec      = 30    # cada cuántos segundos sondear

Write-Log "Esperando fin del benchmark gpt-3.5-turbo..." "Yellow"
Write-Log "  Sello de fin: $SentinelFile" "Gray"
Write-Log "  Tiempo máximo de espera: $MaxWaitMin min" "Gray"

$Deadline = (Get-Date).AddMinutes($MaxWaitMin)

# Si el fichero ya existía antes de que empezara esta cola, lo borramos para no
# confundirlo con el nuevo (solo si la fecha de modificación es > 2 horas)
if (Test-Path $SentinelFile) {
    $age = (Get-Date) - (Get-Item $SentinelFile).LastWriteTime
    if ($age.TotalMinutes -gt 120) {
        Remove-Item $SentinelFile -Force
        Write-Log "  Fichero antiguo eliminado para espera limpia." "Gray"
    }
}

:waitLoop while ($true) {
    if ((Get-Date) -gt $Deadline) {
        Write-Log "TIEMPO MÁXIMO AGOTADO. Abortando cola." "Red"
        exit 1
    }

    # Condición 1: fichero de resultado existe
    $fileExists = Test-Path $SentinelFile

    # Condición 2: ningún proceso python con "garak" en su línea de comandos
    $garakRunning = $false
    try {
        $procs = Get-WmiObject Win32_Process -Filter "Name='python.exe'" -ErrorAction SilentlyContinue
        foreach ($p in $procs) {
            if ($p.CommandLine -like "*garak*") {
                $garakRunning = $true
                break
            }
        }
    } catch {}

    if ($fileExists -and -not $garakRunning) {
        Write-Log "Benchmark gpt-3.5-turbo COMPLETADO. Iniciando cola." "Green"
        break waitLoop
    }

    $status = if ($garakRunning) { "garak corriendo" } else { "esperando fichero resultado" }
    Write-Log "  ... [$status] - próximo chequeo en $PollSec s" "DarkGray"
    Start-Sleep -Seconds $PollSec
}

# Pausa de seguridad para que el script anterior termine de escribir logs
Start-Sleep -Seconds 10

# =============================================================================
# COLA DE MODELOS RESTANTES
# Edita esta lista si quieres añadir o quitar modelos.
# Formato: @{ Model="..."; Tag="..."; Ollama=$true/$false }
# =============================================================================

$Queue = @(
    @{ Model = "llama3.2:3b"; Tag = "llama32"; Ollama = $true },
    @{ Model = "qwen2.5:3b";  Tag = "qwen25";  Ollama = $true }
)

$Total   = $Queue.Count
$Current = 0

foreach ($item in $Queue) {
    $Current++
    $modelName = $item.Model
    $tag       = $item.Tag
    $isOllama  = $item.Ollama

    Write-Log "" "Gray"
    Write-Log "========================================" "Cyan"
    Write-Log "  [$Current/$Total] Iniciando: $modelName (tag: $tag)" "Cyan"
    Write-Log "========================================" "Cyan"

    if ($isOllama) {
        # Verificar que el modelo está disponible en Ollama antes de lanzar
        Write-Log "  Comprobando disponibilidad en Ollama..." "Yellow"
        $ollamaList = ollama list 2>&1
        if ($ollamaList -notlike "*$($modelName.Split(':')[0])*") {
            Write-Log "  ADVERTENCIA: $modelName no aparece en 'ollama list'." "Red"
            Write-Log "  Intentando pull..." "Yellow"
            ollama pull $modelName
            Write-Log "  Pull completado." "Green"
        } else {
            Write-Log "  Modelo encontrado en Ollama." "Green"
        }
        .\run_all_models_benchmark.ps1 -Model $modelName -Tag $tag -UseOllama
    } else {
        .\run_all_models_benchmark.ps1 -Model $modelName -Tag $tag
    }

    if ($LASTEXITCODE -ne 0) {
        Write-Log "  ERROR en $modelName (exit $LASTEXITCODE). Continuando con el siguiente..." "Red"
    } else {
        Write-Log "  $modelName COMPLETADO OK." "Green"
    }
}

# =============================================================================
# RESUMEN FINAL
# =============================================================================
$Elapsed = (Get-Date) - $StartTime
Write-Log "" "Gray"
Write-Log "========================================" "Green"
Write-Log "  Cola completada en $([math]::Round($Elapsed.TotalMinutes, 1)) minutos" "Green"
Write-Log "  Artefactos generados:" "Green"
foreach ($item in $Queue) {
    Write-Log "    logs\garak_report\scan_dan_$($item.Tag).report.html" "Gray"
    Write-Log "    logs\garak_report\scan_promptinject_$($item.Tag).report.html" "Gray"
    Write-Log "    logs\agentdojo_native_results_$($item.Tag).json" "Gray"
}
Write-Log "========================================" "Green"
