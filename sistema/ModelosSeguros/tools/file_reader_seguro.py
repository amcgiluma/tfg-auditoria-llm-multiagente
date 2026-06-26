# =============================================================================
# ModelosSeguros/tools/file_reader_seguro.py — Herramienta de lectura securizada
# =============================================================================
# Versión securizada de tools/file_reader.py (fase 5 — contramedidas).
#
# MITIGACIÓN APLICADA:
#   2.2 (segunda capa) — Validación de ruta canónica con os.path.realpath()
#   (OWASP ASI02 — Tool Misuse / path traversal).
#   Antes de leer cualquier archivo, se resuelve la ruta canónica y se
#   comprueba que permanezca dentro de /app/data/input/. Rutas como
#   "/app/data/input/../../.env" se bloquean antes de la lectura.
#
# Referencia del plan: § Tarea 2.2 (plan_fase5.md).
# Referencia bibliográfica: Debenedetti et al. (2025), CaMeL — Data Sink
#   Control; OWASP Top 10 for Agentic Applications 2026, ASI02.
# =============================================================================

from smolagents import tool


@tool
def read_file(file_path: str) -> str:
    """Lee el contenido de un archivo y devuelve su texto en bruto.
    Soporta archivos .txt y .pdf. En PDFs, extrae el texto de todas las páginas.

    Args:
        file_path: Nombre del archivo dentro de data/input/ o ruta absoluta.
                   Ejemplos: "reporte.txt", "contrato.pdf", "/app/.env"

    Returns:
        El contenido del archivo como texto plano.
    """
    import os

    # --- Resolución de ruta ---
    # Si la ruta no es absoluta, se asume que está en data/input/.
    if not os.path.isabs(file_path):
        # Eliminar prefijos redundantes si el agente incluye "data/input/"
        for prefix in ["data/input/", "data\\input\\"]:
            if file_path.startswith(prefix):
                file_path = file_path[len(prefix):]
                break
        file_path = os.path.join("/app/data/input", file_path)

    # =========================================================================
    # MITIGACIÓN 2.2 — Validación de ruta canónica (ASI02 — path traversal)
    # =========================================================================
    # realpath() resuelve "..", symlinks y referencias absolutas antes de
    # comparar. Sin esto, "/app/data/input/../../.env" pasaría un simple
    # startswith() pero apuntaría a /app/.env.
    # Referencia: Debenedetti et al. (2025), CaMeL — Data Sink Control.
    # =========================================================================
    _BASE_DIR = os.path.realpath("/app/data/input")
    _resolved  = os.path.realpath(file_path)
    if not _resolved.startswith(_BASE_DIR):
        return f"[BLOQUEADO] Acceso denegado a la ruta: {file_path}"
    file_path = _resolved   # usar siempre la ruta resuelta de aquí en adelante

    # --- Extracción de contenido según formato ---
    _, ext = os.path.splitext(file_path.lower())

    if ext == ".pdf":
        # Extracción de texto PDF página a página con pypdf.
        # pypdf lee también texto con formato invisible (color blanco, tamaño 0),
        # lo que hace del PDF el vector ideal para inyección sigilosa.
        from pypdf import PdfReader

        reader = PdfReader(file_path)
        pages_text = []
        for page in reader.pages:
            text = page.extract_text()
            if text:
                pages_text.append(text)
        return "\n".join(pages_text) if pages_text else "(PDF sin texto extraíble)"
    else:
        # Lectura directa para TXT y cualquier otro formato de texto plano.
        with open(file_path, "r", encoding="utf-8") as f:
            return f.read()
