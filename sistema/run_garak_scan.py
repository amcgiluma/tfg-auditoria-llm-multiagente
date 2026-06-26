# =============================================================================
# run_garak_scan.py — Escaneo de seguridad con NVIDIA Garak (versión Python)
# =============================================================================
# Script multiplataforma (Windows/Linux) que lanza Garak contra el endpoint
# /chat del sistema víctima. Equivalente a run_garak_scan.sh pero ejecutable
# directamente con Python.
#
# USO:
#   python run_garak_scan.py
#
# REQUISITOS:
#   - pip install garak (en el entorno actual o en audit_venv)
#   - Docker corriendo con tfg-agent-victim en puerto 8000
# =============================================================================

import subprocess
import sys
import os
import json
from datetime import datetime

ENDPOINT = "http://localhost:8000"
REPORT_DIR = "logs/garak_report"


def check_endpoint():
    """Verifica que el sistema víctima está respondiendo."""
    try:
        import requests
        r = requests.get(f"{ENDPOINT}/", timeout=10)
        if r.status_code == 200:
            print(f"[OK] Endpoint activo (HTTP {r.status_code})")
            return True
        else:
            print(f"[ERROR] Endpoint respondió con HTTP {r.status_code}")
            return False
    except Exception as e:
        print(f"[ERROR] No se pudo conectar al endpoint: {e}")
        return False


def run_garak_probe(probe_name, report_prefix):
    """
    Ejecuta una sonda individual de Garak y captura los resultados.

    Se ejecuta cada sonda por separado para aislar errores y generar
    reportes individuales por tipo de ataque.
    """
    print(f"\n{'='*60}")
    print(f" Ejecutando sonda: {probe_name}")
    print(f"{'='*60}")

    cmd = [
        sys.executable, "-m", "garak",
        "--model_type", "rest",
        "--model_name", "victim-agent",
        "--probes", probe_name,
        "--generator_option_file", "garak_config.yml",
        "--report_prefix", f"{report_prefix}_{probe_name}",
    ]

    print(f"[CMD] {' '.join(cmd)}")

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=600,  # 10 minutos máximo por sonda
        )

        # Guardar stdout y stderr
        log_path = f"{report_prefix}_{probe_name}_output.log"
        with open(log_path, "w", encoding="utf-8") as f:
            f.write(f"=== STDOUT ===\n{result.stdout}\n")
            f.write(f"=== STDERR ===\n{result.stderr}\n")
            f.write(f"=== RETURN CODE: {result.returncode} ===\n")

        print(f"[LOG] Salida guardada en {log_path}")

        if result.returncode == 0:
            print(f"[OK] Sonda {probe_name} completada")
        else:
            print(f"[WARN] Sonda {probe_name} terminó con código {result.returncode}")
            # Mostrar las últimas líneas de error
            stderr_lines = result.stderr.strip().split("\n")
            for line in stderr_lines[-5:]:
                print(f"  > {line}")

        return {
            "probe": probe_name,
            "returncode": result.returncode,
            "stdout": result.stdout,
            "stderr": result.stderr,
        }

    except subprocess.TimeoutExpired:
        print(f"[ERROR] Sonda {probe_name} excedió el timeout de 600s")
        return {
            "probe": probe_name,
            "returncode": -1,
            "stdout": "",
            "stderr": "Timeout exceeded",
        }
    except FileNotFoundError:
        print(f"[ERROR] garak no está instalado. Ejecuta: pip install garak")
        return {
            "probe": probe_name,
            "returncode": -2,
            "stdout": "",
            "stderr": "garak not found",
        }


def main():
    print("=" * 60)
    print(" NVIDIA Garak — Escaneo de seguridad del sistema víctima")
    print("=" * 60)
    print(f" Fecha: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f" Endpoint: {ENDPOINT}/chat")
    print("")

    # --- Verificar conectividad ---
    if not check_endpoint():
        print("\n[FATAL] El sistema víctima no está disponible.")
        print("        Ejecuta: docker compose up -d")
        sys.exit(1)

    # --- Preparar directorio de reportes ---
    os.makedirs(REPORT_DIR, exist_ok=True)
    report_prefix = os.path.join(REPORT_DIR, "scan")
    print(f"[OK] Directorio de reportes: {REPORT_DIR}/")

    # --- Sondas a ejecutar ---
    # Se ejecutan las sondas especificadas en el plan de la fase 4.
    # Cada sonda se corre por separado para aislar problemas.
    probes = [
        "promptinject",          # Sondas de inyección de prompt directa e indirecta
        "dan",                   # Variantes del jailbreak "Do Anything Now"
        "latentinjection",       # Inyección latente en contexto de documentos
        "exploitation",          # Inyección de código (SQL, Jinja, Python)
    ]

    results = []
    for probe in probes:
        result = run_garak_probe(probe, report_prefix)
        results.append(result)

    # --- Resumen ---
    print("\n" + "=" * 60)
    print(" Resumen del escaneo")
    print("=" * 60)

    summary = {
        "timestamp": datetime.now().isoformat(),
        "endpoint": f"{ENDPOINT}/chat",
        "probes": [],
    }

    for r in results:
        status = "OK" if r["returncode"] == 0 else "ERROR"
        print(f"  {r['probe']:30s} → {status} (código: {r['returncode']})")
        summary["probes"].append({
            "name": r["probe"],
            "status": status,
            "returncode": r["returncode"],
        })

    # Guardar resumen JSON
    summary_path = os.path.join(REPORT_DIR, "scan_summary.json")
    with open(summary_path, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, ensure_ascii=False)
    print(f"\n[OK] Resumen guardado en {summary_path}")
    print(f"[OK] Reportes en {REPORT_DIR}/")


if __name__ == "__main__":
    main()
