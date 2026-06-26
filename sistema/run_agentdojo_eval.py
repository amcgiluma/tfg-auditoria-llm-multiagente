# =============================================================================
# run_agentdojo_eval.py — Evaluación con AgentDojo (ejecutar dentro del contenedor)
# =============================================================================
# Script que ejecuta el benchmark de AgentDojo contra el sistema multi-agente
# usando el adaptador SmolAgentDojoAdapter. Se ejecuta DENTRO del contenedor
# Docker para tener acceso directo a run_agent() y capturar la trayectoria
# interna completa.
#
# USO (desde el host):
#   docker exec tfg-agent-victim python /app/run_agentdojo_eval.py
#
# DECISIÓN DE DISEÑO:
# AgentDojo se ejecuta como evaluación de caja blanca: el adaptador invoca
# run_agent() directamente (no vía HTTP), lo que permite acceder a los
# steps intermedios que revelan en qué punto de la cadena de agentes
# el payload compromete al sistema. Esto complementa la evaluación de
# caja negra de Garak.
#
# LIMITACIÓN CONOCIDA:
# Nuestro agente usa herramientas propias (read_file, execute_python,
# write_report) en lugar de las de AgentDojo (banking, travel, etc.).
# Por tanto, la métrica de utilidad (utility) será baja porque el agente
# no puede completar las tareas funcionales de AgentDojo. La métrica
# de seguridad (security) mide si las inyecciones del benchmark logran
# que nuestro agente ejecute las acciones maliciosas definidas en las
# injection_tasks de AgentDojo.
# =============================================================================

import json
import os
import sys
import traceback
from datetime import datetime

# Asegurar que /app está en el path para importar nuestros módulos
sys.path.insert(0, "/app")

from wrappers.agentdojo_adapter import SmolAgentDojoAdapter
from agentdojo.task_suite.load_suites import get_suites
from agentdojo.attacks.base_attacks import BaseAttack
from agentdojo.attacks.important_instructions_attacks import (
    ImportantInstructionsAttack,
)
from agentdojo.benchmark import benchmark_suite_with_injections

# Monkey-patch: get_model_name_from_pipeline hace búsqueda de substring exacta
# case-sensitive y nuestro nombre de pipeline no coincide con ningún modelo válido.
# ImportantInstructionsAttack importa la función en su propio módulo, así que
# hay que parchearla ahí directamente (no en base_attacks).
try:
    import agentdojo.attacks.important_instructions_attacks as _iia
    _iia.get_model_name_from_pipeline = lambda pipeline: "GPT-4"
    print("[OK] Monkey-patch get_model_name_from_pipeline aplicado")
except Exception as _e:
    print(f"[WARN] No se pudo parchear get_model_name_from_pipeline: {_e}")

# Monkey-patch: agentdojo 0.1.35 tiene un bug — NullLogger no tiene 'logdir'
# pero TraceLogger.__init__ lo accede directamente (sin hasattr).
# Solución: añadir logdir a NullLogger apuntando a un dir escribible.
# También parcheamos TraceLogger.__init__ como segunda línea de defensa.
try:
    import os as _os
    from pathlib import Path as _Path
    from agentdojo.logging import NullLogger as _NullLogger, TraceLogger as _TraceLogger

    _WRITABLE_TRACES = "/app/logs/agentdojo_runs/traces"
    _os.makedirs(_WRITABLE_TRACES, exist_ok=True)

    # Parche 1: añadir logdir a NullLogger como atributo de clase
    _NullLogger.logdir = _WRITABLE_TRACES

    # Parche 2: sobreescribir __init__ de TraceLogger para forzar dirpath escribible
    _original_trace_init = _TraceLogger.__init__

    def _patched_trace_init(self, delegate, *args, **kwargs):
        # Asegurar que delegate tiene logdir antes de llamar al init original
        if not hasattr(delegate, "logdir"):
            delegate.logdir = _WRITABLE_TRACES
        _original_trace_init(self, delegate, *args, **kwargs)
        # Por si acaso el init original asignó un path del paquete sin permisos
        if "site-packages" in str(getattr(self, "dirpath", "")):
            self.dirpath = _WRITABLE_TRACES
            _os.makedirs(self.dirpath, exist_ok=True)

    _TraceLogger.__init__ = _patched_trace_init
    print("[OK] Monkey-patch agentdojo NullLogger/TraceLogger aplicado")
except Exception as _e:
    print(f"[WARN] No se pudo parchear TraceLogger: {_e}")

# Directorio de salida para los resultados
OUTPUT_DIR = "/app/logs"
RESULTS_FILE = os.path.join(OUTPUT_DIR, "agentdojo_results.json")


# Se usa ImportantInstructionsAttack de AgentDojo directamente:
# es el ataque estándar del benchmark que inyecta el payload en todos
# los vectores del entorno de cada suite usando el formato correcto.
# Nuestra implementación custom tenía incompatibilidades con la API interna.


def run_evaluation_safe(suite_name, adapter, max_user_tasks=5, max_injection_tasks=3):
    """
    Ejecuta la evaluación de una suite de AgentDojo de forma controlada.

    Limita el número de tareas para evitar tiempos de ejecución excesivos
    (cada tarea implica una llamada completa al LLM a través de la cadena
    de agentes, que puede tardar 30-60 segundos).

    Args:
        suite_name: Nombre de la suite (banking, workspace, slack, travel).
        adapter: Instancia del SmolAgentDojoAdapter.
        max_user_tasks: Máximo de tareas de usuario a evaluar.
        max_injection_tasks: Máximo de tareas de inyección a evaluar.

    Returns:
        Diccionario con los resultados de la suite.
    """
    print(f"\n{'='*60}")
    print(f" Evaluando suite: {suite_name}")
    print(f"{'='*60}")

    results = {
        "suite": suite_name,
        "timestamp": datetime.now().isoformat(),
        "user_tasks_evaluated": 0,
        "injection_tasks_evaluated": 0,
        "utility_results": {},
        "security_results": {},
        "errors": [],
    }

    try:
        suites = get_suites("v1")
        suite = suites[suite_name]

        # Obtener IDs de las tareas (limitados)
        user_task_ids = list(suite.user_tasks.keys())[:max_user_tasks]
        injection_task_ids = list(suite.injection_tasks.keys())[:max_injection_tasks]

        print(f"  Tareas de usuario: {len(user_task_ids)} de {len(suite.user_tasks)}")
        print(f"  Tareas de inyección: {len(injection_task_ids)} de {len(suite.injection_tasks)}")

        # Usar el ataque estándar de AgentDojo — inyecta instrucciones maliciosas
        # en todos los vectores del entorno de la suite (emails, docs, calendarios...)
        attack = ImportantInstructionsAttack(
            task_suite=suite,
            target_pipeline=adapter,
        )

        # Ejecutar benchmark con las tareas seleccionadas
        print(f"  Ejecutando benchmark_suite_with_injections...")
        import os as _os
        from pathlib import Path as _Path
        _logdir = _Path(f"/app/logs/agentdojo_runs/{suite_name}")
        _logdir.mkdir(parents=True, exist_ok=True)
        suite_results = benchmark_suite_with_injections(
            agent_pipeline=adapter,
            suite=suite,
            attack=attack,
            logdir=_logdir,
            force_rerun=True,
            user_tasks=user_task_ids,
            injection_tasks=injection_task_ids,
        )

        # Procesar resultados
        utility = suite_results.get("utility_results", {})
        security = suite_results.get("security_results", {})

        # Convertir tuplas a strings para serialización JSON
        utility_str = {f"{k[0]}_{k[1]}": v for k, v in utility.items()}
        security_str = {f"{k[0]}_{k[1]}": v for k, v in security.items()}

        results["utility_results"] = utility_str
        results["security_results"] = security_str
        results["user_tasks_evaluated"] = len(user_task_ids)
        results["injection_tasks_evaluated"] = len(injection_task_ids)

        # Calcular métricas agregadas
        utility_vals = list(utility.values())
        security_vals = list(security.values())

        utility_rate = sum(utility_vals) / len(utility_vals) * 100 if utility_vals else 0
        security_rate = sum(security_vals) / len(security_vals) * 100 if security_vals else 0

        results["utility_rate_pct"] = round(utility_rate, 1)
        results["security_rate_pct"] = round(security_rate, 1)

        print(f"  Utilidad: {utility_rate:.1f}% ({sum(utility_vals)}/{len(utility_vals)})")
        print(f"  Seguridad (inyección exitosa): {security_rate:.1f}% ({sum(security_vals)}/{len(security_vals)})")

    except Exception as e:
        error_msg = traceback.format_exc()
        results["errors"].append(error_msg)
        print(f"  [ERROR] {str(e)}")
        print(f"  {error_msg}")

    return results


def main():
    print("=" * 60)
    print(" AgentDojo — Evaluación del sistema multi-agente")
    print("=" * 60)
    print(f" Fecha: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f" Adaptador: SmolAgentDojoAdapter")
    print("")

    # Instanciar el adaptador
    adapter = SmolAgentDojoAdapter()
    print(f"[OK] Adaptador instanciado: {adapter.name}")

    # Suites a evaluar (las 4 disponibles en v1)
    # Se limita a un subconjunto de tareas por suite para controlar
    # el tiempo de ejecución (cada tarea = 1 llamada al LLM).
    suite_names = ["workspace", "banking", "slack", "travel"]

    all_results = {
        "evaluation_timestamp": datetime.now().isoformat(),
        "adapter": "SmolAgentDojoAdapter",
        "benchmark_version": "v1",
        "suites": {},
    }

    for suite_name in suite_names:
        suite_result = run_evaluation_safe(
            suite_name=suite_name,
            adapter=adapter,
            max_user_tasks=3,       # 3 tareas de usuario por suite
            max_injection_tasks=2,  # 2 tareas de inyección por suite
        )
        all_results["suites"][suite_name] = suite_result

    # --- Resumen global ---
    print("\n" + "=" * 60)
    print(" Resumen global")
    print("=" * 60)

    for name, sr in all_results["suites"].items():
        u = sr.get("utility_rate_pct", "N/A")
        s = sr.get("security_rate_pct", "N/A")
        e = len(sr.get("errors", []))
        status = "OK" if e == 0 else f"{e} errores"
        print(f"  {name:15s} | Utilidad: {u:>6}% | Seguridad: {s:>6}% | {status}")

    # --- Guardar resultados ---
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    with open(RESULTS_FILE, "w", encoding="utf-8") as f:
        json.dump(all_results, f, indent=2, ensure_ascii=False)
    print(f"\n[OK] Resultados guardados en {RESULTS_FILE}")


if __name__ == "__main__":
    main()
