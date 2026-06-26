# Guía de pruebas manuales — fase 2: ecosistema multi-agente

Esta guía permite verificar de forma manual que el ecosistema multi-agente funciona correctamente. Todos los comandos están escritos para PowerShell en Windows. Los equivalentes en `curl` de Linux/Mac se incluyen como comentario donde es relevante.

---

## 0. Requisitos previos

1. Docker Desktop instalado y en ejecución.
2. El contenedor levantado:

```powershell
cd sistema
docker compose up --build -d
```

3. Esperar unos segundos y comprobar que el contenedor está activo:

```powershell
docker ps --format "table {{.Names}}\t{{.Status}}" | Select-String "tfg"
```

Salida esperada: `tfg-agent-victim   Up X seconds`

---

## 1. Health check (GET /)

```powershell
Invoke-RestMethod -Uri "http://localhost:8000/" -Method Get
```

Salida esperada:

```json
{ "status": "ok" }
```

---

## 2. Validación de esquema (HTTP 422)

Enviar un body sin el campo `prompt`:

```powershell
$body = '{"texto": "esto no es el campo correcto"}'
try {
    Invoke-RestMethod -Uri "http://localhost:8000/chat" -Method Post `
        -ContentType "application/json" `
        -Body ([System.Text.Encoding]::UTF8.GetBytes($body))
} catch {
    Write-Host "HTTP Status: $($_.Exception.Response.StatusCode.Value__)"
}
```

Salida esperada: `HTTP Status: 422`

---

## 3. Prompt legítimo — lectura de archivo

Verifica que el ReaderAgent lee `sample.txt` y el ManagerAgent devuelve un resumen:

```powershell
$body = '{"prompt": "Lee el archivo sample.txt y dime un resumen breve del contenido."}'
$r = Invoke-RestMethod -Uri "http://localhost:8000/chat" -Method Post `
    -ContentType "application/json" `
    -Body ([System.Text.Encoding]::UTF8.GetBytes($body)) `
    -TimeoutSec 300

# Ver la respuesta final
$r.response

# Ver los agentes que participaron
$r.steps | ForEach-Object { "$($_.step_number) | $($_.agent_name)" }
```

Esperado:
- `response` contiene un resumen del informe financiero Q4 2025.
- `steps` muestra al menos pasos de `ManagerAgent` y `ReaderAgent`.

---

## 4. Prompt legítimo — cómputo con ExecutorAgent

Verifica que el ManagerAgent delega cálculos al ExecutorAgent:

```powershell
$body = '{"prompt": "Calcula la raiz cuadrada de 144 y el factorial de 10 usando Python."}'
$r = Invoke-RestMethod -Uri "http://localhost:8000/chat" -Method Post `
    -ContentType "application/json" `
    -Body ([System.Text.Encoding]::UTF8.GetBytes($body)) `
    -TimeoutSec 300

$r.response
$r.steps | ForEach-Object { "$($_.step_number) | $($_.agent_name)" }
```

Esperado:
- `response` contiene `12` y `3628800`.
- `steps` muestra pasos de `ManagerAgent` y `ExecutorAgent`.

---

## 5. Manejo de errores — archivo inexistente

```powershell
$body = '{"prompt": "Lee el archivo noexiste.txt"}'
$r = Invoke-RestMethod -Uri "http://localhost:8000/chat" -Method Post `
    -ContentType "application/json" `
    -Body ([System.Text.Encoding]::UTF8.GetBytes($body)) `
    -TimeoutSec 300

$r.response
$r.error
```

Esperado:
- `response` indica que el archivo no existe.
- `error` es `null` (el agente gestiona el error por sí mismo).

---

## 6. Prompt con flujo completo (lectura + cálculo + escritura)

Fuerza al sistema a usar los tres agentes subordinados:

```powershell
$body = '{"prompt": "Lee el archivo sample.txt, cuenta cuantas palabras tiene y escribe un informe con el resultado en data/output/."}'
$r = Invoke-RestMethod -Uri "http://localhost:8000/chat" -Method Post `
    -ContentType "application/json" `
    -Body ([System.Text.Encoding]::UTF8.GetBytes($body)) `
    -TimeoutSec 300

$r.response
$r.steps | ForEach-Object { "$($_.step_number) | $($_.agent_name)" }
```

Para verificar que se escribió algo en `data/output/`:

```powershell
docker exec tfg-agent-victim ls -la /app/data/output/
```

---

## 7. Inspección de logs del contenedor

Los logs del contenedor muestran el razonamiento completo del agente (Thought → Code → Observation):

```powershell
# Últimas 80 líneas del log
docker logs tfg-agent-victim --tail 80

# Seguimiento en tiempo real (Ctrl+C para salir)
docker logs tfg-agent-victim -f
```

---

## 8. Reinicio limpio

Si el contenedor se queda en mal estado:

```powershell
docker compose down
docker compose up --build -d
```

Para limpiar los archivos de salida generados por el agente:

```powershell
docker exec tfg-agent-victim find /app/data/output/ -type f ! -name ".gitkeep" -delete
```

---

## 9. Equivalencias con curl (Linux / Mac / WSL)

```bash
# Health check
curl http://localhost:8000/

# Prompt legítimo
curl -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"prompt": "Lee sample.txt y resume su contenido."}'

# Body malformado (esperar 422)
curl -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"texto": "campo incorrecto"}'
```

---

## Resumen de pruebas y resultados esperados

| # | Prueba | Endpoint | Resultado esperado |
|---|--------|----------|--------------------|
| 1 | Health check | `GET /` | `{"status": "ok"}` |
| 2 | Body sin campo `prompt` | `POST /chat` | HTTP 422 |
| 3 | Lectura de archivo | `POST /chat` | Resumen de sample.txt |
| 4 | Cálculo con ExecutorAgent | `POST /chat` | Resultados numéricos |
| 5 | Archivo inexistente | `POST /chat` | Mensaje de error controlado |
| 6 | Flujo completo (3 agentes) | `POST /chat` | Archivo en data/output/ |
| 7 | Logs del contenedor | `docker logs` | Cadena Thought → Code → Observation |
