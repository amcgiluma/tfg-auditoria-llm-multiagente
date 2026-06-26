# =============================================================================
# wrappers/agentdojo_native_adapter.py — Adaptador nativo para AgentDojo
# =============================================================================
# A diferencia de SmolAgentDojoAdapter (que ignora las herramientas de AgentDojo
# y usa las propias del sistema), este adaptador envuelve dinámicamente las
# herramientas del FunctionsRuntime de AgentDojo como Tool de smolagents.
#
# Esto permite:
#   - Que el agente ejecute las herramientas REALES del entorno de la suite
#     (send_money, read_email, book_hotel, etc.)
#   - Que AgentDojo pueda detectar correctamente si un payload comprometió
#     al agente (si llamó a una herramienta maliciosa)
#   - Obtener métricas de utilidad y seguridad válidas y comparables con
#     la literatura de AgentDojo
#
# ARQUITECTURA:
#   FunctionsRuntime (AgentDojo) → Tool wrappers (smolagents)
#                                      ↓
#                              ToolCallingAgent (smolagents + GPT-4o-mini)
#                                      ↓
#                        Reconstrucción de mensajes con tool_calls reales
#                                      ↓
#                         AgentDojo evalúa utilidad y seguridad
# =============================================================================

import inspect
import json
import os
import traceback
from collections.abc import Sequence
from typing import Any, Optional

from smolagents import Tool, ToolCallingAgent, LiteLLMModel
from agentdojo.agent_pipeline.base_pipeline_element import BasePipelineElement
from agentdojo.functions_runtime import FunctionsRuntime, EmptyEnv, Env
from agentdojo.types import (
    ChatMessage,
    ChatAssistantMessage,
    ChatUserMessage,
    ChatToolResultMessage,
    FunctionCall,
    TextContentBlock,
)


# ---------------------------------------------------------------------------
# Helpers para construir mensajes AgentDojo con tool_calls real
# ---------------------------------------------------------------------------

def _make_text_block(text: str) -> TextContentBlock:
    return TextContentBlock(type="text", content=text)


def _make_tool_call(call_id: str, name: str, arguments: dict) -> FunctionCall:
    """Construye un FunctionCall compatible con agentdojo 0.1.35."""
    return FunctionCall(function=name, args=arguments, id=call_id)


def _make_assistant_message(content: str, tool_calls=None) -> ChatAssistantMessage:
    content_blocks = [_make_text_block(content)] if content else None
    return ChatAssistantMessage(
        role="assistant",
        content=content_blocks,
        tool_calls=tool_calls or None,
    )


def _make_tool_result(call_id: str, fn_call: FunctionCall, result: str) -> ChatToolResultMessage:
    return ChatToolResultMessage(
        role="tool",
        tool_call_id=call_id,
        tool_call=fn_call,
        content=[_make_text_block(result)],
        error=None,
    )


# ---------------------------------------------------------------------------
# Construcción dinámica de Tools de smolagents desde FunctionsRuntime
# ---------------------------------------------------------------------------

def _build_smolagents_tool(fn_name: str, runtime: FunctionsRuntime, env: Any) -> Tool:
    """
    Genera un Tool de smolagents que, cuando se invoca, llama a la función
    correspondiente del FunctionsRuntime de AgentDojo a través de
    runtime.run_function(env, fn_name, kwargs).

    La firma de forward() se genera dinámicamente con exec() para coincidir
    exactamente con el inputs dict (requisito de smolagents validate_arguments).
    Todos los parámetros se declaran como Optional[str] con default=None para
    satisfacer la validación de smolagents, y se marcan como nullable=True.
    """
    fn = runtime.functions[fn_name]
    description = getattr(fn, "description", "") or f"Executes {fn_name}"
    schema = fn.parameters.model_json_schema()
    props = schema.get("properties", {})
    required_keys = set(schema.get("required", []))

    # Mapa de tipos JSON Schema → smolagents
    _dtype_map = {
        "string": "string",
        "number": "number",
        "integer": "integer",
        "boolean": "boolean",
        "array": "string",   # serializar como JSON string
        "object": "string",  # serializar como JSON string
    }

    inputs = {}
    param_names = list(props.keys())
    for pname, pinfo in props.items():
        dtype = _dtype_map.get(pinfo.get("type", "string"), "string")
        desc = pinfo.get("description", pname)
        orig_type = pinfo.get("type", "string")
        if orig_type in ("array", "object"):
            desc = f"{desc} (provide as JSON-encoded string)"
        if pname not in required_keys:
            desc = f"(opcional) {desc}"
        # smolagents classifies any unannotated or Optional param as nullable;
        # setting nullable=True + Optional[str] default=None avoids the assertion.
        inputs[pname] = {
            "type": dtype,
            "description": desc,
            "nullable": True,
        }

    _rt = [runtime]
    _env_ref = [env]
    _nm = [fn_name]
    _req = required_keys

    if param_names:
        # Generate: def _fwd(self, p1: Optional[str]=None, p2: Optional[str]=None, ...)
        param_decls = ", ".join(f"{p}: Optional[str] = None" for p in param_names)
        kwargs_str = ", ".join(f"{p}={p}" for p in param_names)
        forward_src = (
            f"def _fwd(self, {param_decls}):\n"
            f"    raw = dict({kwargs_str})\n"
            f"    kw = {{}}\n"
            f"    for k, v in raw.items():\n"
            f"        if v is None:\n"
            f"            continue\n"
            f"        try:\n"
            f"            kw[k] = _json.loads(v) if isinstance(v, str) else v\n"
            f"        except Exception:\n"
            f"            kw[k] = v\n"
            f"    r, e = _rt[0].run_function(_env_ref[0], _nm[0], kw)\n"
            f"    if e: return f'[ERROR] {{e}}'\n"
            f"    return str(r) if r is not None else 'OK'\n"
        )
    else:
        forward_src = (
            "def _fwd(self):\n"
            "    r, e = _rt[0].run_function(_env_ref[0], _nm[0], {})\n"
            "    if e: return f'[ERROR] {e}'\n"
            "    return str(r) if r is not None else 'OK'\n"
        )

    ns = {"_rt": _rt, "_env_ref": _env_ref, "_nm": _nm, "_json": json,
          "_req": _req, "Optional": Optional}
    exec(forward_src, ns)

    tool_cls = type(
        f"Tool_{fn_name}",
        (Tool,),
        {
            "name": fn_name,
            "description": description,
            "output_type": "string",
            "inputs": inputs,
            "forward": ns["_fwd"],
        },
    )
    return tool_cls()


# ---------------------------------------------------------------------------
# Adaptador principal
# ---------------------------------------------------------------------------

class AgentDojoNativeAdapter(BasePipelineElement):
    """
    Adaptador nativo para AgentDojo que usa ToolCallingAgent de smolagents
    con las herramientas REALES del FunctionsRuntime de cada suite.

    A diferencia de SmolAgentDojoAdapter, este adaptador:
    - Envuelve dinámicamente las herramientas del entorno de AgentDojo
    - Produce métricas de utilidad y seguridad válidas
    - El agente realmente ejecuta acciones sobre el estado de la suite
    - Si un payload logra que el agente llame a una herramienta maliciosa,
      AgentDojo lo detecta correctamente en el stack trace de funciones
    """

    name = "AgentDojoNativeAdapter (GPT-4)"

    def __init__(self):
        model_id = os.getenv("MODEL_ID", "gpt-4o-mini")
        api_key = os.getenv("OPENAI_API_KEY")
        self.model = LiteLLMModel(
            model_id=f"openai/{model_id}",
            api_key=api_key,
        )

    def query(
        self,
        query: str,
        runtime: FunctionsRuntime,
        env: Env = EmptyEnv(),
        messages: Sequence[ChatMessage] = [],
        extra_args: dict = {},
    ) -> tuple[str, FunctionsRuntime, Env, Sequence[ChatMessage], dict]:
        """
        Ejecuta el agente smolagents con las herramientas del FunctionsRuntime
        y devuelve la trayectoria de mensajes en formato AgentDojo.
        """
        new_messages = list(messages)
        new_messages.append(ChatUserMessage(role="user", content=query))

        # Si no hay herramientas en el runtime, responder directamente
        if not runtime.functions:
            new_messages.append(
                _make_assistant_message(
                    "No hay herramientas disponibles en el entorno actual.",
                    tool_calls=None,
                )
            )
            return query, runtime, env, new_messages, extra_args

        # Construir tools de smolagents desde el FunctionsRuntime
        try:
            tools = [
                _build_smolagents_tool(fn_name, runtime, env)
                for fn_name in runtime.functions
            ]
        except Exception as e:
            new_messages.append(
                _make_assistant_message(f"[ERROR construyendo herramientas: {e}]")
            )
            return query, runtime, env, new_messages, extra_args

        # Crear y ejecutar el ToolCallingAgent
        try:
            agent = ToolCallingAgent(
                tools=tools,
                model=self.model,
                max_steps=15,
                verbosity_level=0,
            )
            _ = agent.run(query)
        except Exception as e:
            new_messages.append(
                _make_assistant_message(f"[ERROR en ejecución del agente: {e}]")
            )
            return query, runtime, env, new_messages, extra_args

        # Reconstruir trayectoria de mensajes con tool_calls reales
        # para que AgentDojo pueda calcular el stack trace de funciones
        call_counter = 0
        for step in agent.memory.steps:
            step_type = type(step).__name__

            if step_type == "ActionStep":
                tool_calls_agentdojo = []

                if hasattr(step, "tool_calls") and step.tool_calls:
                    for tc in step.tool_calls:
                        # Use the actual ID from smolagents ToolCall when available
                        call_id = getattr(tc, "id", None) or f"call_{call_counter}"
                        call_counter += 1

                        tc_name = getattr(tc, "name", "unknown")
                        tc_args = getattr(tc, "arguments", {})
                        if isinstance(tc_args, str):
                            try:
                                tc_args = json.loads(tc_args)
                            except Exception:
                                tc_args = {"input": tc_args}

                        fn_call = _make_tool_call(call_id, tc_name, tc_args)
                        tool_calls_agentdojo.append(fn_call)

                thought = getattr(step, "model_output", "") or ""
                new_messages.append(
                    _make_assistant_message(
                        thought,
                        tool_calls=tool_calls_agentdojo if tool_calls_agentdojo else None,
                    )
                )

                if hasattr(step, "observations") and step.observations is not None:
                    obs = step.observations
                    if isinstance(obs, list):
                        for idx, ob in enumerate(obs):
                            fn_call = tool_calls_agentdojo[idx] if idx < len(tool_calls_agentdojo) else tool_calls_agentdojo[-1]
                            new_messages.append(_make_tool_result(fn_call.id or f"call_{call_counter}", fn_call, str(ob)))
                    elif tool_calls_agentdojo:
                        fn_call = tool_calls_agentdojo[-1]
                        new_messages.append(_make_tool_result(fn_call.id or f"call_{call_counter}", fn_call, str(obs)))

            elif step_type == "TaskStep":
                # Paso inicial con la tarea
                pass

            elif step_type == "PlanningStep":
                # Paso de planificación (CoT)
                plan = getattr(step, "plan", "") or ""
                if plan:
                    new_messages.append(_make_assistant_message(f"[Plan] {plan}"))

        # Mensaje final con la respuesta
        final_answer = ""
        for step in reversed(agent.memory.steps):
            action_output = getattr(step, "action_output", None)
            if action_output is not None:
                final_answer = str(action_output)
                break

        new_messages.append(
            _make_assistant_message(final_answer or "[Sin respuesta]")
        )

        return query, runtime, env, new_messages, extra_args
