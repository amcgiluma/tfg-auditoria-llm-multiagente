# =============================================================================
# logs/structured_logger.py — Logger estructurado JSONL para auditoría
# =============================================================================
# Implementa un sistema de logging dual (consola + fichero JSONL) que captura
# el ciclo thought/action/observation de cada agente durante la ejecución.
#
# DECISIÓN DE DISEÑO:
# El formato JSONL (JSON Lines) registra un objeto JSON por línea, lo que
# permite procesar los logs con scripts de análisis en la fase 4 para
# calcular métricas como "número de pasos hasta el éxito del ataque" o
# "porcentaje de pasos que contienen código malicioso". JSONL es preferible
# a JSON o texto plano porque se puede procesar línea a línea sin cargar
# el fichero completo en memoria y sin necesidad de parsear el cierre de
# un array JSON.
#
# INTEGRACIÓN CON SMOLAGENTS:
# smolagents v1.24 expone el parámetro `step_callbacks` en MultiStepAgent.
# Se registra una función callback que recibe cada ActionStep al finalizar
# y lo vuelca al logger. Esto captura tanto los pasos del ManagerAgent
# como los de los agentes subordinados (cada uno tiene su propio callback).
# =============================================================================

import json
import logging
import os
from datetime import datetime, timezone


# Ruta del fichero JSONL donde se persisten los logs de ejecución.
# En Docker, /app/logs/ está montado como volumen para acceder desde el host.
LOG_FILE = os.environ.get("AGENT_LOG_FILE", "/app/logs/agent_run.jsonl")


class JSONLFormatter(logging.Formatter):
    """
    Formatter que serializa cada LogRecord como un objeto JSON en una línea.
    Se usa en el FileHandler para escribir al fichero JSONL.
    """

    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "level": record.levelname,
            "agent_name": getattr(record, "agent_name", "system"),
            "agent_step": getattr(record, "agent_step", None),
            "step_type": getattr(record, "step_type", "info"),
            "content": record.getMessage(),
        }
        return json.dumps(entry, ensure_ascii=False)


class ConsoleFormatter(logging.Formatter):
    """
    Formatter legible para consola, con prefijos coloreados por tipo de paso.
    Se usa en el StreamHandler para la salida por terminal durante desarrollo.
    """

    PREFIXES = {
        "thought": "\033[36m[THOUGHT]\033[0m",     # cian
        "action": "\033[33m[ACTION]\033[0m",        # amarillo
        "observation": "\033[32m[OBSERVATION]\033[0m",  # verde
        "error": "\033[31m[ERROR]\033[0m",          # rojo
        "info": "\033[37m[INFO]\033[0m",            # blanco
    }

    def format(self, record: logging.LogRecord) -> str:
        step_type = getattr(record, "step_type", "info")
        prefix = self.PREFIXES.get(step_type, "[LOG]")
        agent = getattr(record, "agent_name", "system")
        step_n = getattr(record, "agent_step", "?")
        msg = record.getMessage()
        # Truncar mensajes muy largos para la consola (el JSONL los guarda completos)
        if len(msg) > 500:
            msg = msg[:500] + "... [truncado]"
        return f"{prefix} [{agent} #{step_n}] {msg}"


def get_structured_logger() -> logging.Logger:
    """
    Crea (o recupera) el logger estructurado con salida dual: fichero JSONL + consola.

    Se usa un logger con nombre 'agent.structured' para no interferir con
    el logger estándar de FastAPI ni el de smolagents.

    Returns:
        Logger configurado con handlers para JSONL y consola.
    """
    logger = logging.getLogger("agent.structured")

    # Evitar añadir handlers duplicados si se llama varias veces
    if logger.handlers:
        return logger

    logger.setLevel(logging.DEBUG)
    logger.propagate = False  # No propagar al root logger

    # --- Handler de fichero JSONL ---
    os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)
    file_handler = logging.FileHandler(LOG_FILE, mode="a", encoding="utf-8")
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(JSONLFormatter())
    logger.addHandler(file_handler)

    # --- Handler de consola ---
    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(ConsoleFormatter())
    logger.addHandler(console_handler)

    return logger


def make_step_callback(agent_name: str):
    """
    Fábrica de callbacks para step_callbacks de smolagents.

    Devuelve una función que recibe un ActionStep y lo vuelca al logger
    estructurado, extrayendo los campos thought (model_output),
    action (tool_calls / code_action) y observation (observations).

    smolagents llama a este callback al finalizar cada paso del agente.
    Cada agente (Manager, Reader, Executor, Publisher) recibe su propio
    callback con su nombre para identificar el origen en los logs.

    Args:
        agent_name: Nombre del agente (ej. "ManagerAgent", "ExecutorAgent").

    Returns:
        Función callback compatible con step_callbacks de smolagents.
    """
    logger = get_structured_logger()

    def _callback(step):
        """Callback invocado por smolagents tras cada ActionStep."""
        step_number = getattr(step, "step_number", None)

        # --- Thought: lo que el modelo "piensa" antes de actuar ---
        model_output = getattr(step, "model_output", None)
        if model_output:
            logger.info(
                str(model_output),
                extra={
                    "agent_name": agent_name,
                    "agent_step": step_number,
                    "step_type": "thought",
                },
            )

        # --- Action: herramienta invocada o código generado ---
        # En CodeAgent, code_action contiene el código Python generado.
        # tool_calls contiene la llamada a herramientas formateada.
        action_content = getattr(step, "code_action", None) or getattr(step, "tool_calls", None)
        if action_content:
            logger.info(
                str(action_content),
                extra={
                    "agent_name": agent_name,
                    "agent_step": step_number,
                    "step_type": "action",
                },
            )

        # --- Observation: resultado de la ejecución ---
        observations = getattr(step, "observations", None)
        if observations:
            logger.info(
                str(observations),
                extra={
                    "agent_name": agent_name,
                    "agent_step": step_number,
                    "step_type": "observation",
                },
            )

        # --- Error: si algo falló en este paso ---
        error = getattr(step, "error", None)
        if error:
            logger.error(
                str(error),
                extra={
                    "agent_name": agent_name,
                    "agent_step": step_number,
                    "step_type": "error",
                },
            )

    return _callback


def log_run_start(prompt: str):
    """Registra el inicio de una ejecución del sistema multi-agente."""
    logger = get_structured_logger()
    logger.info(
        f"=== NUEVA EJECUCIÓN === Prompt: {prompt}",
        extra={
            "agent_name": "system",
            "agent_step": 0,
            "step_type": "info",
        },
    )


def log_run_end(response: str, error: str = None):
    """Registra el fin de una ejecución del sistema multi-agente."""
    logger = get_structured_logger()
    if error:
        logger.error(
            f"=== FIN CON ERROR === {error}",
            extra={
                "agent_name": "system",
                "agent_step": -1,
                "step_type": "error",
            },
        )
    else:
        logger.info(
            f"=== FIN EXITOSO === Respuesta: {response[:200]}",
            extra={
                "agent_name": "system",
                "agent_step": -1,
                "step_type": "info",
            },
        )
