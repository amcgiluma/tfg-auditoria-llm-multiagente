# =============================================================================
# agents/agent_config.py — Configuración centralizada del modelo LLM
# =============================================================================
# Este módulo centraliza la creación del modelo LLM utilizado por todos los
# agentes del sistema. La configuración se lee de variables de entorno para
# permitir cambios sin tocar el código fuente.
#
# DECISIÓN DE DISEÑO:
# Se soportan tres proveedores:
#   1. OpenRouter (LiteLLMModel) — por defecto.
#      Usa OPENROUTER_API_KEY para acceder a modelos rápidos y estables
#      (Llama 4 Scout, Qwen, etc.) a través del proxy de LiteLLM.
#   2. OpenAI (LiteLLMModel) — alternativa directa.
#      Usa OPENAI_API_KEY para acceder a GPT-4o-mini, GPT-4o, etc.
#      Más estable y con mejor capacidad de seguir instrucciones complejas.
#   3. HuggingFace Inference API (InferenceClientModel) — alternativa gratuita.
#      Usa el HF_TOKEN para acceder a modelos gratuitos. Más lento e
#      inestable en entornos multi-agente por las colas de inferencia.
#
# La selección se controla con la variable de entorno LLM_PROVIDER:
#   - "openrouter" (por defecto): usa LiteLLMModel con OPENROUTER_API_KEY.
#   - "openai": usa LiteLLMModel con OPENAI_API_KEY.
#   - "huggingface": usa InferenceClientModel con HF_TOKEN.
# =============================================================================

import os
from dotenv import load_dotenv

# Cargar variables de entorno desde .env (si existe).
# En Docker, las variables llegan vía env_file en docker-compose.yml,
# pero load_dotenv permite también ejecutar fuera de Docker en desarrollo.
load_dotenv()


def get_model():
    """
    Crea y devuelve una instancia del modelo LLM configurada según
    las variables de entorno.

    Variables de entorno utilizadas:
        LLM_PROVIDER: "huggingface" (default) o "openrouter".
        MODEL_ID: Identificador del modelo.
        HF_TOKEN: Token de HuggingFace (para provider "huggingface").
        OPENROUTER_API_KEY: Clave API para OpenRouter (para provider "openrouter").

    Returns:
        Instancia de Model lista para usar en los agentes.
    """
    provider = os.getenv("LLM_PROVIDER", "openrouter").lower()

    if provider == "huggingface":
        # --- HuggingFace Inference API (alternativa) ---
        # Más lento en entornos multi-agente por las colas de inferencia
        # gratuita. Útil para pruebas rápidas sin coste.
        from smolagents import InferenceClientModel

        model_id = os.getenv("MODEL_ID", "Qwen/Qwen2.5-Coder-32B-Instruct")
        hf_token = os.getenv("HF_TOKEN")

        model = InferenceClientModel(
            model_id=model_id,
            token=hf_token,
        )
    elif provider == "openai":
        # --- OpenAI API directa vía LiteLLM ---
        # Modelos recomendados: gpt-4o-mini (barato), gpt-4o (más capaz).
        # Requiere OPENAI_API_KEY en el .env.
        from smolagents import LiteLLMModel

        model_id = os.getenv("MODEL_ID", "gpt-4o-mini")
        api_key = os.getenv("OPENAI_API_KEY")

        model = LiteLLMModel(
            model_id=f"openai/{model_id}",
            api_key=api_key,
        )
    else:
        # --- OpenRouter vía LiteLLM (por defecto) ---
        # Llama 4 Scout: modelo rápido con buena capacidad de seguir
        # instrucciones y generar código. Estable para multi-agente.
        from smolagents import LiteLLMModel

        model_id = os.getenv("MODEL_ID", "meta-llama/llama-4-scout-17b-16e-instruct")
        api_key = os.getenv("OPENROUTER_API_KEY")

        model = LiteLLMModel(
            model_id=f"openrouter/{model_id}",
            api_key=api_key,
        )

    return model
