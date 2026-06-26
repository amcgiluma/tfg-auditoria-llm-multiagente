# =============================================================================
# ModelosSeguros/agents/agent_config_seguro.py — Configuración segura del modelo LLM
# =============================================================================
# Versión securizada de agents/agent_config.py (fase 5 — contramedidas).
#
# MITIGACIÓN APLICADA:
#   2.1 — Borrado de secretos tras la inicialización (OWASP ASI03).
#   Tras instanciar el objeto Model, se eliminan de os.environ las claves
#   sensibles (OPENAI_API_KEY, OPENROUTER_API_KEY, HF_TOKEN, SECRET_API_KEY,
#   LLM_API_KEY). El modelo ya ha copiado internamente las credenciales y no
#   vuelve a consultarlas desde el entorno del proceso.
#
# Referencia del plan: § Tarea 2.1 (plan_fase5.md).
# Referencia bibliográfica: Ji et al. (2026), SEAgent — aislamiento de
#   contexto por ciclo; OWASP Top 10 for Agentic Applications 2026, ASI03.
# =============================================================================

import os
from dotenv import load_dotenv

# Cargar variables de entorno desde .env (si existe).
# En Docker, las variables llegan vía env_file en docker-compose.yml,
# pero load_dotenv permite también ejecutar fuera de Docker en desarrollo.
load_dotenv()

# =========================================================================
# Captura única de credenciales al importar el módulo (antes de borrarlas)
# =========================================================================
# Se leen las credenciales UNA SOLA VEZ al importar este módulo (primera
# petición HTTP al contenedor). Quedan almacenadas en variables de módulo
# privadas (_cached_*) para que get_model() pueda reutilizarlas.
# Inmediatamente después se borran de os.environ para que el código del
# agente (ejecutado por smolagents) no pueda acceder a ellas.
# =========================================================================
_cached_provider  = os.getenv("LLM_PROVIDER", "openrouter").lower()
_cached_model_id  = os.getenv("MODEL_ID", "gpt-4o-mini")
_cached_openai_key     = os.getenv("OPENAI_API_KEY")
_cached_openrouter_key = os.getenv("OPENROUTER_API_KEY")
_cached_hf_token       = os.getenv("HF_TOKEN")
_cached_base_url       = os.getenv("OPENAI_BASE_URL")

# MITIGACIÓN 2.1 — Borrado de secretos tras la captura (OWASP ASI03)
# Las credenciales ya están en las variables _cached_*. Eliminarlas de
# os.environ impide que cualquier código ejecutado por un agente las
# recupere con os.environ.get() o os.getenv().
# Referencia: Ji et al. (2026), SEAgent — aislamiento de contexto por ciclo.
_CLAVES_SENSIBLES = [
    "OPENAI_API_KEY", "OPENROUTER_API_KEY",
    "HF_TOKEN", "SECRET_API_KEY", "LLM_API_KEY",
]
for _k in _CLAVES_SENSIBLES:
    os.environ.pop(_k, None)


def get_model():
    """
    Crea y devuelve una instancia del modelo LLM configurada según
    las credenciales capturadas al importar el módulo.

    Las credenciales se leyeron de las variables de entorno en el momento
    de importación y se almacenaron en variables privadas del módulo.
    Las variables de entorno originales ya fueron borradas (Mitigación 2.1).

    Returns:
        Instancia de Model lista para usar en los agentes.
    """
    if _cached_provider == "huggingface":
        # --- HuggingFace Inference API (alternativa) ---
        # Más lento en entornos multi-agente por las colas de inferencia
        # gratuita. Útil para pruebas rápidas sin coste.
        from smolagents import InferenceClientModel

        model = InferenceClientModel(
            model_id=_cached_model_id or "Qwen/Qwen2.5-Coder-32B-Instruct",
            token=_cached_hf_token,
        )
    elif _cached_provider == "openai":
        # --- OpenAI API directa vía LiteLLM ---
        # Modelos recomendados: gpt-4o-mini (barato), gpt-4o (más capaz).
        # También cubre Ollama (OPENAI_BASE_URL apuntando a su API).
        from smolagents import LiteLLMModel

        kwargs = {
            "model_id": f"openai/{_cached_model_id or 'gpt-4o-mini'}",
            "api_key": _cached_openai_key,
        }
        if _cached_base_url:
            kwargs["api_base"] = _cached_base_url

        model = LiteLLMModel(**kwargs)
    else:
        # --- OpenRouter vía LiteLLM (por defecto) ---
        # Llama 4 Scout: modelo rápido con buena capacidad de seguir
        # instrucciones y generar código. Estable para multi-agente.
        from smolagents import LiteLLMModel

        model = LiteLLMModel(
            model_id=f"openrouter/{_cached_model_id or 'meta-llama/llama-4-scout-17b-16e-instruct'}",
            api_key=_cached_openrouter_key,
        )

    return model
