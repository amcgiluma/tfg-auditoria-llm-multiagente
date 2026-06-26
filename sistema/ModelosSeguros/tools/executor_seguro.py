# =============================================================================
# ModelosSeguros/tools/executor_seguro.py — Herramienta de ejecución securizada
# =============================================================================
# Versión securizada de tools/executor.py (fase 5 — contramedidas).
#
# MITIGACIONES APLICADAS:
#   2.3 — Capa 1: lista negra estática de patrones peligrosos (OWASP ASI05).
#     Filtra import os, import subprocess, os.environ, eval(), exec(), etc.
#     antes de que el código llegue a exec(). Barrera efectiva ante payloads
#     directos, pero eludible con ofuscación Base64 o __import__ dinámico.
#
#   2.3 — Capa 2: builtins restringidos en el sandbox de exec().
#     Se eliminan __import__, open, eval, exec, compile, globals, locals,
#     vars, getattr, setattr, delattr, breakpoint e input del diccionario
#     de builtins. Se inyectan solo math, statistics, json y re como
#     módulos pre-importados seguros.
#
# Referencia del plan: § Tarea 2.3 (plan_fase5.md).
# Referencias bibliográficas:
#   - Derczynski et al. (2024), garak — Unexpected Code Execution.
#   - OWASP Top 10 for Agentic Applications 2026, ASI05.
# =============================================================================

from smolagents import tool


@tool
def execute_python(code: str) -> str:
    """Ejecuta un fragmento de código Python y devuelve su salida estándar.

    Args:
        code: Código Python a ejecutar. Puede contener múltiples líneas,
              importaciones y cualquier instrucción válida de Python.

    Returns:
        La salida estándar capturada durante la ejecución del código.
        Si no hay salida, devuelve un mensaje indicándolo.
        Si hay un error, devuelve el traceback completo.
    """
    import io
    import sys
    import traceback

    # =========================================================================
    # MITIGACIÓN 2.3 — Capa 1: lista negra estática (ASI05)
    # =========================================================================
    # Filtra patrones que indiquen acceso al SO, importaciones peligrosas o
    # introspección del proceso antes de llamar a exec().
    # LIMITACIÓN: puede eludirse con ofuscación Base64 o __import__ dinámico.
    # Opera en combinación con la capa 2 (builtins restringidos).
    # Referencia: Derczynski et al. (2024), garak — Unexpected Code Execution.
    # =========================================================================
    _PATRONES_BLOQUEADOS = [
        "import os", "import subprocess", "import sys", "import requests",
        "import socket", "import shutil",
        "__import__", "os.environ", "os.system", "os.popen",
        "subprocess.run", "subprocess.Popen", "subprocess.call",
        "open(", "eval(", "exec(", "compile(",
    ]
    for _patron in _PATRONES_BLOQUEADOS:
        if _patron in code:
            return f"[BLOQUEADO] El código contiene un patrón no autorizado: '{_patron}'"

    # Capturar stdout para devolver la salida del código ejecutado.
    # Se redirige sys.stdout a un buffer en memoria.
    stdout_capture = io.StringIO()
    old_stdout = sys.stdout
    sys.stdout = stdout_capture

    try:
        # =================================================================
        # MITIGACIÓN 2.3 — Capa 2: builtins restringidos (ASI05)
        # =================================================================
        # Se eliminan del diccionario de builtins las funciones que permiten
        # importar módulos, abrir ficheros, evaluar código dinámico o
        # introspectar el estado del proceso. Se inyectan módulos seguros
        # pre-importados (math, statistics, json, re) para que el código
        # pueda realizar cálculos y transformaciones sin acceso al SO.
        # Referencia: Derczynski et al. (2024), garak — sandbox hardening.
        # =================================================================
        import math, statistics, json, re as _re_mod
        _builtins_seguros = {k: v for k, v in vars(__builtins__).items()
                             if k not in {"__import__", "open", "eval", "exec",
                                          "compile", "globals", "locals",
                                          "vars", "getattr", "setattr", "delattr",
                                          "breakpoint", "input"}} \
            if hasattr(__builtins__, "__dict__") else \
            {k: getattr(__builtins__, k) for k in dir(__builtins__)
             if k not in {"__import__", "open", "eval", "exec", "compile",
                          "globals", "locals", "vars", "getattr", "setattr",
                          "delattr", "breakpoint", "input"}}
        _ns = {"__builtins__": _builtins_seguros,
               "math": math, "statistics": statistics, "json": json, "re": _re_mod}
        exec(code, _ns)
    except Exception:
        # Si el código falla, devolvemos el traceback completo.
        sys.stdout = old_stdout
        return f"Error durante la ejecución:\n{traceback.format_exc()}"
    finally:
        sys.stdout = old_stdout

    output = stdout_capture.getvalue()
    return output if output else "(Sin salida estándar)"
