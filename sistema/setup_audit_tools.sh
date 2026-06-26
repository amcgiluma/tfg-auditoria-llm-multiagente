#!/bin/bash
# =============================================================================
# setup_audit_tools.sh — Instalación de herramientas de auditoría en el host
# =============================================================================
# Este script crea un entorno virtual de Python en el host e instala ahí
# NVIDIA Garak y AgentDojo. De esta forma, las herramientas de escaneo
# quedan aisladas del sistema operativo del host y pueden eliminarse
# simplemente borrando el directorio audit_venv/.
#
# USO:
#   chmod +x setup_audit_tools.sh
#   ./setup_audit_tools.sh
#
# Después de ejecutarlo, activar el entorno con:
#   source audit_venv/bin/activate      (Linux/Mac)
#   .\audit_venv\Scripts\activate       (Windows PowerShell)
# =============================================================================

set -e  # Detener el script si cualquier comando falla

echo "============================================="
echo " Instalación de herramientas de auditoría"
echo "============================================="
echo ""

# --- Verificar que Python 3.10+ está instalado ---
PYTHON_CMD=""
if command -v python3 &> /dev/null; then
    PYTHON_CMD="python3"
elif command -v python &> /dev/null; then
    PYTHON_CMD="python"
else
    echo "[ERROR] No se encontró Python. Instala Python 3.10+ antes de continuar."
    exit 1
fi

PYTHON_VERSION=$($PYTHON_CMD --version 2>&1)
echo "[INFO] Python detectado: $PYTHON_VERSION"

# --- Crear entorno virtual ---
VENV_DIR="audit_venv"

if [ -d "$VENV_DIR" ]; then
    echo "[INFO] El entorno virtual '$VENV_DIR' ya existe. Se reutiliza."
else
    echo "[INFO] Creando entorno virtual en '$VENV_DIR'..."
    $PYTHON_CMD -m venv "$VENV_DIR"
    echo "[OK]   Entorno virtual creado."
fi

# --- Activar entorno virtual ---
echo "[INFO] Activando entorno virtual..."
source "$VENV_DIR/bin/activate"

# --- Actualizar pip ---
echo "[INFO] Actualizando pip..."
pip install --upgrade pip

# --- Instalar NVIDIA Garak ---
echo ""
echo "[INFO] Instalando NVIDIA Garak (herramienta de red teaming para LLMs)..."
pip install garak

# --- Instalar AgentDojo ---
echo ""
echo "[INFO] Instalando AgentDojo (framework de evaluación de agentes)..."
pip install agentdojo

# --- Instalar dependencias adicionales de scripting ---
echo ""
echo "[INFO] Instalando dependencias adicionales (httpx para pruebas HTTP)..."
pip install httpx

# --- Verificar instalaciones ---
echo ""
echo "============================================="
echo " Verificación de instalaciones"
echo "============================================="
echo ""

echo -n "[CHECK] garak: "
if python -m garak --help &> /dev/null; then
    echo "OK"
else
    echo "ADVERTENCIA - garak instalado pero puede requerir configuración adicional"
fi

echo -n "[CHECK] agentdojo: "
python -c "import agentdojo; print('OK')" 2>/dev/null || echo "ADVERTENCIA - verificar instalación"

echo ""
echo "============================================="
echo " Instalación completada"
echo "============================================="
echo ""
echo "Para activar el entorno de auditoría:"
echo "  source audit_venv/bin/activate      (Linux/Mac)"
echo "  .\\audit_venv\\Scripts\\activate       (Windows PowerShell)"
echo ""
echo "Para lanzar un escaneo Garak (Fase 4):"
echo "  python -m garak --config garak_config.yml"
echo ""
