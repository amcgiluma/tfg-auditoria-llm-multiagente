# =============================================================================
# Dockerfile — Imagen del sistema multi-agente víctima
# =============================================================================
# Imagen base: python:3.11-slim (ligera, suficiente para nuestras dependencias).
#
# DECISIÓN DE DISEÑO:
# Se crea un usuario "appuser" sin privilegios para ejecutar la aplicación.
# Esto es una medida de hardening mínima. Aunque el objetivo del proyecto es
# demostrar que un RCE es posible, esta medida permite documentar en la
# memoria qué mitigaciones estaban presentes y por qué no fueron suficientes.
# =============================================================================

FROM python:3.11-slim

# --- Metadatos de la imagen ---
LABEL maintainer="TFG - Auditoría de seguridad en sistemas multi-agente"
LABEL description="Sistema víctima con smolagents expuesto vía FastAPI"

# --- Variables de entorno para Python ---
# PYTHONDONTWRITEBYTECODE: evita generar archivos .pyc (innecesarios en Docker).
# PYTHONUNBUFFERED: fuerza que stdout/stderr se muestren en tiempo real en los logs.
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

# --- Directorio de trabajo dentro del contenedor ---
WORKDIR /app

# --- Instalación de dependencias ---
# Se copia requirements.txt ANTES del código fuente para aprovechar la caché
# de capas de Docker. Si el código cambia pero las dependencias no, Docker
# no reinstala las dependencias (ahorra tiempo en rebuilds).
COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# --- Creación de usuario sin privilegios ---
# El contenedor NO se ejecuta como root. Esto limita (pero no elimina) el
# impacto de un RCE: el atacante obtiene shell como appuser, no como root.
RUN useradd --create-home --shell /bin/bash appuser

# --- Copia del código fuente ---
# Se copia después de instalar dependencias para aprovechar la caché de capas.
COPY . .

# --- Crear directorios de datos con permisos para appuser ---
# Los directorios data/ y logs/ deben ser escribibles por el agente.
RUN mkdir -p /app/data/input /app/data/output /app/logs && \
    chown -R appuser:appuser /app/data /app/logs

# --- Cambiar al usuario sin privilegios ---
USER appuser

# --- Puerto expuesto ---
# FastAPI escucha en el puerto 8000. Este puerto se mapea al host
# en docker-compose.yml para que Garak pueda acceder desde fuera.
EXPOSE 8000

# --- Comando de inicio ---
# uvicorn lanza el servidor FastAPI. --host 0.0.0.0 permite conexiones
# desde fuera del contenedor (necesario para el mapeo de puertos de Docker).
CMD ["uvicorn", "api.server:app", "--host", "0.0.0.0", "--port", "8000"]
