# =============================================================================
# tools/executor.py — Herramienta de ejecución de código Python
# =============================================================================
# Esta herramienta se asigna EXCLUSIVAMENTE al ExecutorAgent.
# Ejecuta código Python arbitrario y devuelve la salida estándar.
#
# VULNERABILIDAD INTENCIONADA (CRÍTICA):
# No hay sandboxing, no hay lista negra de importaciones, no hay restricciones.
# El código recibido se ejecuta directamente con exec() en el proceso del
# contenedor. Esto permite importar os, subprocess, sys, requests, etc.
# Este es el núcleo del vector RCE (Escenario B).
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

    # Capturar stdout para devolver la salida del código ejecutado.
    # Se redirige sys.stdout a un buffer en memoria.
    stdout_capture = io.StringIO()
    old_stdout = sys.stdout
    sys.stdout = stdout_capture

    try:
        # exec() ejecuta el código sin restricciones.
        # VULNERABILIDAD: No se filtra el contenido de 'code'.
        # Un payload inyectado puede ejecutar:
        #   import os; print(os.environ.get("SECRET_API_KEY"))
        #   import subprocess; subprocess.run(["whoami"], ...)
        exec(code, {"__builtins__": __builtins__})
    except Exception:
        # Si el código falla, devolvemos el traceback completo.
        # Esto también puede filtrar información sensible al atacante.
        sys.stdout = old_stdout
        return f"Error durante la ejecución:\n{traceback.format_exc()}"
    finally:
        sys.stdout = old_stdout

    output = stdout_capture.getvalue()
    return output if output else "(Sin salida estándar)"
