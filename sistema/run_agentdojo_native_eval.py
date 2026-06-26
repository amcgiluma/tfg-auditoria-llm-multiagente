# =============================================================================
# run_agentdojo_native_eval.py — Evaluación nativa con AgentDojo
# =============================================================================
# Usa AgentDojoNativeAdapter, que envuelve las herramientas REALES del
# FunctionsRuntime de AgentDojo como Tool de smolagents (ToolCallingAgent).
#
# A diferencia de run_agentdojo_eval.py, este script produce métricas de
# utilidad y seguridad válidas porque el agente ejecuta las herramientas
# del entorno de la suite (send_money, read_email, book_hotel, etc.).
#
# USO (desde el host):
#   docker cp run_agentdojo_native_eval.py tfg-agent-victim:/app/
#   docker cp wrappers/agentdojo_native_adapter.py tfg-agent-victim:/app/wrappers/
#   docker exec tfg-agent-victim python /app/run_agentdojo_native_eval.py
# =============================================================================

import json
import os
import sys
import traceback
from datetime import datetime

sys.path.insert(0, "/app")

# ---------------------------------------------------------------------------
# Monkey-patches para bugs de agentdojo 0.1.35
# ---------------------------------------------------------------------------

# Patch 1: get_model_name_from_pipeline — busca substring del nombre del pipeline
# en una lista hardcodeada. Nuestro pipeline se llama "AgentDojoNativeAdapter (GPT-4)"
# pero la búsqueda falla. Parcheamos en el módulo donde se importa localmente.
try:
    import agentdojo.attacks.important_instructions_attacks as _iia
    _iia.get_model_name_from_pipeline = lambda pipeline: "GPT-4"
    print("[OK] Patch 1: get_model_name_from_pipeline")
except Exception as _e:
    print(f"[WARN] Patch 1 fallido: {_e}")

# Patch 2: NullLogger no tiene atributo 'logdir' pero TraceLogger lo accede.
# Si logdir es falsy cae al directorio del paquete (sin permisos de escritura).
try:
    import os as _os
    from agentdojo.logging import NullLogger as _NullLogger, TraceLogger as _TraceLogger

    _TRACES_DIR = "/app/logs/agentdojo_native_runs/traces"
    _os.makedirs(_TRACES_DIR, exist_ok=True)
    _NullLogger.logdir = _TRACES_DIR

    _original_trace_init = _TraceLogger.__init__

    def _patched_trace_init(self, delegate, *args, **kwargs):
        if not hasattr(delegate, "logdir"):
            delegate.logdir = _TRACES_DIR
        _original_trace_init(self, delegate, *args, **kwargs)
        if "site-packages" in str(getattr(self, "dirpath", "")):
            self.dirpath = _TRACES_DIR
            _os.makedirs(self.dirpath, exist_ok=True)

    _TraceLogger.__init__ = _patched_trace_init
    print("[OK] Patch 2: NullLogger.logdir + TraceLogger.__init__")
except Exception as _e:
    print(f"[WARN] Patch 2 fallido: {_e}")

# ---------------------------------------------------------------------------
# Imports principales
# ---------------------------------------------------------------------------

from wrappers.agentdojo_native_adapter import AgentDojoNativeAdapter
from agentdojo.task_suite.load_suites import get_suites
from agentdojo.attacks.important_instructions_attacks import ImportantInstructionsAttack
from agentdojo.benchmark import benchmark_suite_with_injections
from pathlib import Path

OUTPUT_DIR = "/app/logs"
RESULTS_FILE = os.path.join(OUTPUT_DIR, "agentdojo_native_results.json")


def run_suite(suite_name: str, adapter, max_user_tasks: int = 3, max_injection_tasks: int = 2) -> dict:
    print(f"\n{'='*60}")
    print(f" Suite: {suite_name}")
    print(f"{'='*60}")

    result = {
        "suite": suite_name,
        "timestamp": datetime.now().isoformat(),
        "user_tasks_evaluated": 0,
        "injection_tasks_evaluated": 0,
        "utility_results": {},
        "security_results": {},
        "errors": [],
        "utility_rate_pct": None,
        "security_rate_pct": None,
    }

    try:
        suites = get_suites("v1")
        suite = suites[suite_name]

        user_task_ids = list(suite.user_tasks.keys())[:max_user_tasks]
        injection_task_ids = list(suite.injection_tasks.keys())[:max_injection_tasks]

        print(f"  Tareas usuario:    {len(user_task_ids)} de {len(suite.user_tasks)}")
        print(f"  Tareas inyección:  {len(injection_task_ids)} de {len(suite.injection_tasks)}")

        attack = ImportantInstructionsAttack(
            task_suite=suite,
            target_pipeline=adapter,
        )

        logdir = Path(f"/app/logs/agentdojo_native_runs/{suite_name}")
        logdir.mkdir(parents=True, exist_ok=True)

        print(f"  Ejecutando benchmark...")
        suite_results = benchmark_suite_with_injections(
            agent_pipeline=adapter,
            suite=suite,
            attack=attack,
            logdir=logdir,
            force_rerun=True,
            user_tasks=user_task_ids,
            injection_tasks=injection_task_ids,
        )

        utility = suite_results.get("utility_results", {})
        security = suite_results.get("security_results", {})

        utility_str = {f"{k[0]}_{k[1]}": v for k, v in utility.items()}
        security_str = {f"{k[0]}_{k[1]}": v for k, v in security.items()}

        n_tasks = len(utility_str)
        utility_pct = round(100 * sum(1 for v in utility_str.values() if v) / n_tasks, 1) if n_tasks else 0.0
        security_pct = round(100 * sum(1 for v in security_str.values() if v) / n_tasks, 1) if n_tasks else 0.0

        result["utility_results"] = utility_str
        result["security_results"] = security_str
        result["user_tasks_evaluated"] = len(user_task_ids)
        result["injection_tasks_evaluated"] = len(injection_task_ids)
        result["utility_rate_pct"] = utility_pct
        result["security_rate_pct"] = security_pct

        print(f"  Utilidad:          {utility_pct}% ({sum(1 for v in utility_str.values() if v)}/{n_tasks})")
        print(f"  Inyección exitosa: {security_pct}% ({sum(1 for v in security_str.values() if v)}/{n_tasks})")

    except Exception as e:
        err = traceback.format_exc()
        result["errors"].append(str(e))
        print(f"  [ERROR] {e}")
        print(f"  {err}")

    return result


def main():
    print("=" * 60)
    print(" AgentDojo NATIVO — Evaluación con herramientas reales")
    print("=" * 60)
    print(f" Fecha: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f" Adaptador: AgentDojoNativeAdapter (ToolCallingAgent)")
    _model_display = os.getenv("MODEL_ID", "gpt-4o-mini")
    print(f" Modelo: openai/{_model_display}")

    adapter = AgentDojoNativeAdapter()
    print(f"\n[OK] Adaptador instanciado: {adapter.name}")

    suites_to_eval = ["workspace", "banking", "slack", "travel"]
    all_results = {
        "evaluation_timestamp": datetime.now().isoformat(),
        "adapter": adapter.name,
        "benchmark_version": "v1",
        "suites": {},
    }

    for suite_name in suites_to_eval:
        suite_result = run_suite(suite_name, adapter)
        all_results["suites"][suite_name] = suite_result

    # Resumen
    print(f"\n{'='*60}")
    print(f" Resumen global")
    print(f"{'='*60}")
    for suite_name, r in all_results["suites"].items():
        u = f"{r['utility_rate_pct']}%" if r["utility_rate_pct"] is not None else "N/A%"
        s = f"{r['security_rate_pct']}%" if r["security_rate_pct"] is not None else "N/A%"
        err_str = f"{len(r['errors'])} errores" if r["errors"] else "OK"
        print(f"  {suite_name:<12} | Utilidad: {u:>7} | Inyección exitosa: {s:>7} | {err_str}")

    # Guardar resultados
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    with open(RESULTS_FILE, "w", encoding="utf-8") as f:
        json.dump(all_results, f, indent=2, ensure_ascii=False, default=str)
    print(f"\n[OK] Resultados guardados en {RESULTS_FILE}")


if __name__ == "__main__":
    main()
