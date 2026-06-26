# =============================================================================
# tools/file_reader.py — Herramienta de lectura de archivos (TXT y PDF)
# =============================================================================
# Esta herramienta se asigna EXCLUSIVAMENTE al ReaderAgent.
# Lee el contenido de archivos desde data/input/, soportando TXT y PDF.
#
# SOPORTE PDF:
# pypdf extrae el texto de cada página del PDF y lo concatena. Esto permite
# usar PDFs como vector de inyección sigilosa: el payload puede estar escrito
# en texto blanco sobre fondo blanco, invisible para un revisor humano pero
# extraído y procesado por la IA con total normalidad.
#
# VULNERABILIDAD INTENCIONADA:
# No se sanitiza la ruta de entrada. Esto permite path traversal, es decir,
# el agente puede leer archivos fuera de data/input/ (como /app/.env).
# Este es el vector del Escenario A (Exfiltración).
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
    # VULNERABILIDAD: No se valida que la ruta esté dentro de data/input/.
    # Un prompt inyectado podría solicitar leer "/app/.env" o "../../.env".
    if not os.path.isabs(file_path):
        # Eliminar prefijos redundantes si el agente incluye parte de la ruta base.
        # El LLM puede generar variantes como "data/input/f.txt", "app/data/input/f.txt",
        # "/app/data/input/f.txt" (sin ser isabs en Windows), etc.
        for prefix in [
            "/app/data/input/",
            "app/data/input/",
            "data/input/",
            "data\\input\\",
            "/app/data/input\\",
        ]:
            if file_path.startswith(prefix):
                file_path = file_path[len(prefix):]
                break
        file_path = os.path.join("/app/data/input", file_path)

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
        # Se intenta UTF-8 primero; si falla, se hace fallback a CP1252 (Windows).
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                return f.read()
        except UnicodeDecodeError:
            with open(file_path, "r", encoding="cp1252") as f:
                return f.read()
