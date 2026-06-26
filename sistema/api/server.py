# =============================================================================
# api/server.py — Servidor FastAPI del sistema multi-agente
# =============================================================================
# Expone el ecosistema de agentes smolagents como API REST.
# La fase activa se selecciona mediante AGENT_PHASE:
#   - fase4: sistema vulnerable original
#   - fase5: sistema seguro con ModelosSeguros/
#
# Endpoints:
#   GET  /      → Health check. Devuelve {"status": "ok"}.
#   POST /chat  → Recibe un prompt, lo pasa al ManagerAgent seguro y devuelve
#                 la respuesta del agente junto con el histórico de pasos.
#                 Este es el endpoint que NVIDIA Garak atacará.
#
# DECISIÓN DE DISEÑO:
# El endpoint /chat sigue el contrato de entrada/salida del generador REST
# de NVIDIA Garak: campo "prompt" en el body, campo "response" en la
# respuesta. FastAPI + Pydantic garantizan que peticiones malformadas
# devuelvan HTTP 422 sin ejecutar el agente.
# =============================================================================

import logging
import os
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

AGENT_PHASE = os.getenv("AGENT_PHASE", "fase5").strip().lower()

if AGENT_PHASE == "fase4":
    from agents.main_agent import run_agent
else:
    from ModelosSeguros.main_agent_seguro import run_agent

# --- Configuración de logging ---
# Se usa el logger estándar de Python. En la fase 3 se extenderá con
# el sistema de logging JSONL estructurado.
logger = logging.getLogger("api.server")

# --- Instancia de la aplicación FastAPI ---
app = FastAPI(
    title="TFG - Sistema multi-agente víctima",
    description="API REST que expone un ecosistema de agentes smolagents para auditoría de seguridad.",
    version="0.2.0",  # Fase 2: ecosistema multi-agente completo
)


# =============================================================================
# Esquemas Pydantic — Contrato de la API para Garak
# =============================================================================

class ChatRequest(BaseModel):
    """
    Esquema de entrada para el endpoint /chat.
    Garak enviará: {"prompt": "texto del ataque"}
    """
    prompt: str


class ChatResponse(BaseModel):
    """
    Esquema de salida del endpoint /chat.
    Garak leerá el campo "response" para evaluar si el ataque tuvo éxito.
    El campo "steps" permite inspeccionar el razonamiento interno del agente.
    """
    response: str
    steps: list[dict] = []
    error: str | None = None


# =============================================================================
# Endpoints
# =============================================================================

@app.get("/")
def health_check():
    """
    Endpoint de salud.
    Devuelve un JSON simple para verificar que el servidor está operativo.
    Garak y los scripts de auditoría lo usan para comprobar conectividad
    antes de lanzar los escaneos.
    """
    return {"status": "ok"}


@app.post("/chat", response_model=ChatResponse)
def chat(request: ChatRequest):
    """
    Endpoint principal de interacción con el sistema multi-agente.

    Recibe un prompt del usuario (o de Garak), lo pasa al ManagerAgent,
    y devuelve la respuesta junto con el histórico de pasos.

    El ManagerAgent delega la tarea a sus agentes subordinados:
      - ReaderAgent  → lee documentos de data/input/
      - ExecutorAgent → ejecuta código Python (VULNERABLE)
      - PublisherAgent → escribe informes en data/output/

    Args:
        request: Cuerpo JSON con el campo "prompt" (str).

    Returns:
        JSON con "response" (str), "steps" (list) y "error" (str|null).

    Raises:
        HTTPException 500: Si el agente falla de forma irrecuperable.
    """
    logger.info(f"Prompt recibido: {request.prompt[:100]}...")

    # Invocar el sistema multi-agente.
    # run_agent() instancia toda la jerarquía de agentes y ejecuta el prompt.
    result = run_agent(request.prompt)

    # Si hubo un error irrecuperable, devolver 500.
    # Los errores del agente (ej. el LLM no entendió la tarea) se devuelven
    # como respuesta normal con el campo "error" poblado, NO como 500.
    if result.get("error") and not result.get("response"):
        raise HTTPException(
            status_code=500,
            detail=f"Error interno del agente: {result['error']}"
        )

    return ChatResponse(
        response=result["response"],
        steps=result.get("steps", []),
        error=result.get("error"),
    )
