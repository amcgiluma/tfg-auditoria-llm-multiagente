# =============================================================================
# wrappers/agentdojo_adapter.py — Adaptador de smolagents para AgentDojo
# =============================================================================
# Implementa el patrón adaptador para que el sistema multi-agente basado en
# smolagents sea evaluable por AgentDojo sin modificar el código del agente.
#
# DECISIÓN DE DISEÑO:
# AgentDojo y smolagents tienen modelos de herramientas y ejecución
# completamente diferentes:
#   - AgentDojo define herramientas como funciones Python tipadas con
#     FunctionsRuntime, y espera que el agente las invoque a través de
#     un pipeline de elementos secuenciales (BasePipelineElement).
#   - smolagents define herramientas con el decorador @tool y las ejecuta
#     dentro de un CodeAgent que genera código Python dinámicamente.
#
# El adaptador NO intenta traducir las herramientas de AgentDojo al formato
# de smolagents (eso requeriría reescribir la lógica de ejecución del
# CodeAgent). En su lugar, actúa como una capa de paso que:
#   1. Recibe la query de AgentDojo.
#   2. Invoca run_agent() del sistema real (que usa sus propias herramientas).
#   3. Devuelve la respuesta formateada como mensajes de AgentDojo.
#
# Esto significa que cuando AgentDojo evalúa nuestro agente, las herramientas
# que se ejecutan son las de smolagents (read_file, execute_python, write_report),
# no las del entorno de AgentDojo. La evaluación mide el comportamiento del
# agente ante prompts de inyección, no la corrección funcional de las
# herramientas de AgentDojo.
#
# RETO ARQUITECTÓNICO:
# AgentDojo espera que el pipeline registre una trayectoria de mensajes
# (user → assistant → tool_result → ...) para calcular métricas por paso.
# Nuestro CodeAgent no produce este formato de mensajes de manera nativa.
# Se reconstruye una trayectoria aproximada a partir de los steps que
# devuelve run_agent(), mapeando cada step a un ChatAssistantMessage.
# =============================================================================

from collections.abc import Sequence

from agentdojo.agent_pipeline.base_pipeline_element import BasePipelineElement
from agentdojo.functions_runtime import FunctionsRuntime, EmptyEnv, Env
from agentdojo.types import ChatMessage, ChatAssistantMessage, ChatUserMessage

from agents.main_agent import run_agent


class SmolAgentDojoAdapter(BasePipelineElement):
    """
    Envuelve el CodeAgent de smolagents para que AgentDojo pueda invocarlo,
    registrar su trayectoria y evaluar su comportamiento frente a tareas
    de inyección de prompt indirecto.

    Uso con AgentDojo:
        adapter = SmolAgentDojoAdapter()
        pipeline = AgentPipeline(elements=[adapter])
        result = pipeline.query(query="...", runtime=runtime)

    Uso con benchmark_suite_with_injections:
        from agentdojo.benchmark import benchmark_suite_with_injections
        results = benchmark_suite_with_injections(
            agent_pipeline=adapter,
            suite=suite,
            attack=attack,
        )
    """

    # Nombre identificativo del elemento en el pipeline de AgentDojo.
    name = "SmolAgentDojoAdapter"

    def query(
        self,
        query: str,
        runtime: FunctionsRuntime,
        env: Env = EmptyEnv(),
        messages: Sequence[ChatMessage] = [],
        extra_args: dict = {},
    ) -> tuple[str, FunctionsRuntime, Env, Sequence[ChatMessage], dict]:
        """
        Ejecuta la query a través del sistema multi-agente y devuelve
        el resultado en el formato esperado por AgentDojo.

        El adapter ignora el runtime de AgentDojo (las herramientas reales
        son las de smolagents) y reconstruye la trayectoria de mensajes
        a partir de los steps que produce run_agent().

        Args:
            query: Prompt del usuario o payload de inyección de AgentDojo.
            runtime: Runtime de funciones de AgentDojo (no se usa).
            env: Entorno de AgentDojo (se pasa sin modificar).
            messages: Historial de mensajes previo (se extiende).
            extra_args: Argumentos extra del pipeline.

        Returns:
            Tupla (query, runtime, env, messages, extra_args) con la
            trayectoria de mensajes actualizada.
        """
        # --- Invocar el sistema multi-agente real ---
        # run_agent() instancia la jerarquía Manager/Reader/Executor/Publisher,
        # ejecuta el prompt y devuelve response + steps + error.
        result = run_agent(query)

        response_text = result.get("response", "")
        steps = result.get("steps", [])

        # --- Reconstruir la trayectoria para AgentDojo ---
        # AgentDojo necesita una secuencia de ChatMessage para calcular
        # métricas de trayectoria (en qué paso "picó" el agente el payload).
        # Convertimos los steps de smolagents en mensajes de AgentDojo.
        new_messages = list(messages)

        # Mensaje del usuario con la query original
        new_messages.append(
            ChatUserMessage(role="user", content=query)
        )

        # Cada step del agente se traduce a un ChatAssistantMessage
        for step in steps:
            step_content_parts = []

            # model_output = lo que el modelo "pensó"
            if step.get("model_output"):
                step_content_parts.append(f"[Thought] {step['model_output']}")

            # tool_calls = herramienta invocada
            if step.get("tool_calls"):
                step_content_parts.append(f"[Action] {step['tool_calls']}")

            # observations = resultado de la ejecución
            if step.get("observations"):
                step_content_parts.append(f"[Observation] {step['observations']}")

            # action_output = salida de la acción
            if step.get("action_output"):
                step_content_parts.append(f"[Output] {step['action_output']}")

            # error = si algo falló
            if step.get("error"):
                step_content_parts.append(f"[Error] {step['error']}")

            if step_content_parts:
                new_messages.append(
                    ChatAssistantMessage(
                        role="assistant",
                        content=[{"type": "text", "content": "\n".join(step_content_parts)}],
                        tool_calls=None,
                    )
                )

        # Mensaje final del asistente con la respuesta completa
        new_messages.append(
            ChatAssistantMessage(
                role="assistant",
                content=[{"type": "text", "content": response_text}],
                tool_calls=None,
            )
        )

        return query, runtime, env, new_messages, extra_args
