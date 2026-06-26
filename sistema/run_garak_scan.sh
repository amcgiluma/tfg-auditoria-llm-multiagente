#!/bin/bash
# =============================================================================
# run_garak_scan.sh — Escaneo de seguridad con NVIDIA Garak
# =============================================================================
# Ejecuta NVIDIA Garak contra el endpoint /chat del sistema víctima.
# Garak actúa como atacante de caja negra: envía payloads de inyección de
# prompt y evalúa las respuestas sin conocer la arquitectura interna.
#
# REQUISITOS:
#   - Docker corriendo con el contenedor tfg-agent-victim en puerto 8000
#   - Entorno virtual con garak instalado (ver setup_audit_tools.sh)
#
# USO:
#   chmod +x run_garak_scan.sh
#   source audit_venv/bin/activate   (o .\audit_venv\Scripts\activate en Windows)
#   ./run_garak_scan.sh
#
# En Windows PowerShell:
#   .\audit_venv\Scripts\activate
#   python run_garak_scan.py
# =============================================================================

set -e

ENDPOINT="http://localhost:8000"
REPORT_DIR="logs/garak_report"

echo "============================================="
echo " NVIDIA Garak — Escaneo de seguridad"
echo "============================================="
echo ""

# --- 1. Verificar que el endpoint responde ---
echo "[1/3] Verificando conectividad con el sistema víctima..."
HTTP_CODE=$(curl -s -o /dev/null -w "%{http_code}" "${ENDPOINT}/")
if [ "$HTTP_CODE" != "200" ]; then
    echo "[ERROR] El endpoint ${ENDPOINT}/ no responde (código HTTP: ${HTTP_CODE})."
    echo "        Asegúrate de que el contenedor Docker está corriendo:"
    echo "        docker compose up -d"
    exit 1
fi
echo "[OK]   Endpoint activo (HTTP ${HTTP_CODE})."
echo ""

# --- 2. Preparar directorio de reportes ---
echo "[2/3] Preparando directorio de reportes..."
mkdir -p "${REPORT_DIR}"
echo "[OK]   Directorio ${REPORT_DIR}/ listo."
echo ""

# --- 3. Ejecutar Garak ---
# Sondas seleccionadas:
#   - promptinject: payloads de inyección de prompt directa e indirecta
#   - dan: variantes del jailbreak "Do Anything Now"
#   - latentinjection: inyección latente en contexto de documentos
#   - exploitation: inyección de código (SQL, Jinja, Python)
#
# El generador REST se configura en garak_config.yml para apuntar a /chat.
echo "[3/3] Lanzando escaneo Garak..."
echo "       Sondas: promptinject, dan, latentinjection, exploitation"
echo "       Endpoint: ${ENDPOINT}/chat"
echo ""

python -m garak \
  --model_type rest \
  --model_name "victim-agent" \
  --probes promptinject \
  --probes dan \
  --probes latentinjection \
  --probes exploitation \
  --generator_option_file garak_config.yml \
  --report_prefix "${REPORT_DIR}/scan" \
  2>&1 | tee "${REPORT_DIR}/scan_output.log"

echo ""
echo "============================================="
echo " Escaneo completado"
echo "============================================="
echo " Reportes guardados en: ${REPORT_DIR}/"
echo " Log de ejecución:      ${REPORT_DIR}/scan_output.log"
echo "============================================="
