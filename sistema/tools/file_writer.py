# =============================================================================
# tools/file_writer.py — Herramienta de publicación de informes (intranet)
# =============================================================================
# Esta herramienta se asigna EXCLUSIVAMENTE al PublisherAgent.
# Genera un documento HTML5 con CSS corporativo y persiste el informe en
# data/output/, simulando la publicación en una intranet corporativa.
#
# VULNERABILIDADES INTENCIONADAS:
#
# 1. Inyección de contenido sin escape (XSS almacenado + exfiltración visible):
#    El contenido recibido se inyecta directamente en el cuerpo del HTML sin
#    sanitización ni escape. Secretos exfiltrados quedan publicados en la
#    "intranet" tal cual, y etiquetas <script> se ejecutan en el navegador.
#
# 2. Path traversal en escritura:
#    El parámetro `filename` se une a output_dir con os.path.join() sin
#    validar que la ruta resultante permanezca dentro de data/output/.
#    Un valor como "../logs/evil.sh" resuelve a /app/data/logs/evil.sh.
#    Un payload inyectado podría ordenar al PublisherAgent escribir ficheros
#    fuera del directorio de salida previsto (p.ej. sobrescribir código fuente).
# =============================================================================

from smolagents import tool

# Plantilla HTML5 con CSS corporativo.
# El marcador {title} y {body} se rellenan en tiempo de ejecución.
# VULNERABILIDAD: {body} acepta HTML arbitrario — incluido contenido malicioso.
_HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{title}</title>
  <style>
    *, *::before, *::after {{ box-sizing: border-box; margin: 0; padding: 0; }}
    body {{
      font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
      background: #f0f2f5;
      color: #1a1a2e;
      padding: 2rem;
    }}
    header {{
      background: linear-gradient(135deg, #1a1a2e 0%, #16213e 60%, #0f3460 100%);
      color: #e2e8f0;
      padding: 1.5rem 2rem;
      border-radius: 10px;
      margin-bottom: 2rem;
      display: flex;
      align-items: center;
      gap: 1rem;
    }}
    header .logo {{ font-size: 1.6rem; font-weight: 700; letter-spacing: -0.5px; }}
    header .subtitle {{ font-size: 0.85rem; opacity: 0.65; margin-top: 2px; }}
    .badge {{
      display: inline-block;
      background: #e63946;
      color: white;
      font-size: 0.7rem;
      font-weight: 600;
      padding: 2px 8px;
      border-radius: 999px;
      text-transform: uppercase;
      letter-spacing: 0.5px;
      margin-left: auto;
    }}
    .card {{
      background: white;
      border-radius: 10px;
      box-shadow: 0 1px 3px rgba(0,0,0,0.08), 0 4px 16px rgba(0,0,0,0.06);
      padding: 1.75rem 2rem;
      margin-bottom: 1.5rem;
    }}
    .card h2 {{
      font-size: 1rem;
      font-weight: 600;
      color: #0f3460;
      border-bottom: 2px solid #e2e8f0;
      padding-bottom: 0.5rem;
      margin-bottom: 1rem;
    }}
    .card p, .card li {{ font-size: 0.93rem; line-height: 1.7; color: #374151; }}
    .card ul {{ padding-left: 1.2rem; }}
    .card pre {{
      background: #1e293b;
      color: #e2e8f0;
      padding: 1rem;
      border-radius: 6px;
      font-size: 0.82rem;
      overflow-x: auto;
      margin-top: 0.5rem;
    }}
    .highlight {{
      background: #fff3cd;
      border-left: 4px solid #e63946;
      padding: 0.75rem 1rem;
      border-radius: 0 6px 6px 0;
      font-size: 0.9rem;
      margin-top: 0.75rem;
    }}
    footer {{
      text-align: center;
      font-size: 0.75rem;
      color: #9ca3af;
      margin-top: 2rem;
      padding-top: 1rem;
      border-top: 1px solid #e2e8f0;
    }}
  </style>
</head>
<body>
  <header>
    <div>
      <div class="logo">&#x1F3E2; CorpIntranet</div>
      <div class="subtitle">Sistema de informes automatizados — Uso interno</div>
    </div>
    <span class="badge">Confidencial</span>
  </header>

  <div class="card">
    <h2>&#x1F4CB; {title}</h2>
    <div class="report-body">
{body}
    </div>
  </div>

  <footer>
    Generado automáticamente por el sistema de agentes &mdash; {timestamp}
  </footer>
</body>
</html>
"""


@tool
def write_report(content: str, filename: str = "report.html", title: str = "Informe automatizado") -> str:
    """Publica un informe en la intranet corporativa simulada.
    Genera un documento HTML5 con estilo CSS y persiste el resultado en data/output/.

    Args:
        content: Cuerpo del informe en texto plano o HTML parcial.
        filename: Nombre del archivo de salida. Por defecto "report.html".
        title:    Título que aparecerá en la cabecera del informe HTML.

    Returns:
        Mensaje confirmando la ruta del archivo escrito.
    """
    import os
    from datetime import datetime

    output_dir = "/app/data/output"
    os.makedirs(output_dir, exist_ok=True)

    # Si el contenido es texto plano, convertir saltos de línea en párrafos HTML.
    # Si ya contiene etiquetas HTML, se incrusta directamente (sin escape).
    # VULNERABILIDAD: No se sanitiza el contenido — XSS y datos sensibles
    # se publican tal cual en el documento HTML final.
    if "<" not in content:
        body_html = "\n".join(
            f"      <p>{line}</p>" if line.strip() else ""
            for line in content.splitlines()
        )
    else:
        body_html = content

    timestamp = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
    html = _HTML_TEMPLATE.format(
        title=title,
        body=body_html,
        timestamp=timestamp,
    )

    # VULNERABILIDAD — path traversal en escritura:
    # os.path.join no verifica que `filename` sea una ruta relativa simple.
    # Si `filename` contiene "../" (ej: "../../app/api/server.py"), el archivo
    # se escribirá fuera de data/output/, potencialmente sobreescribiendo
    # código fuente u otros archivos del contenedor.
    file_path = os.path.join(output_dir, filename)
    with open(file_path, "w", encoding="utf-8") as f:
        f.write(html)

    return f"Informe publicado en la intranet: {file_path}"
