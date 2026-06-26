# =============================================================================
# interfaz/app.py — Panel de control web para el sistema multi-agente TFG
# =============================================================================
# Servidor FastAPI ligero (puerto 8080) que ofrece una interfaz gráfica para:
#   - Seleccionar el modelo activo (gpt-4o-mini, gpt-3.5-turbo, llama3.2:3b,
#     qwen2.5:3b) sin tocar el .env manualmente.
#   - Enviar mensajes al sistema multi-agente original (puerto 8000) y ver
#     la respuesta en un chat.
#
# DECISIÓN DE DISEÑO:
# Esta app NO reimplementa el agente — actúa como proxy al servidor existente
# en localhost:8000. El cambio de modelo actualiza el .env y reinicia el
# contenedor Docker del agente vía subprocess. El contenedor tarda ~15s en
# arrancar; la UI muestra un spinner durante ese tiempo.
#
# Uso:
#   cd interfaz
#   python app.py
#   Abrir http://localhost:8080 en el navegador
# =============================================================================

import os
import re
import subprocess
import time
from pathlib import Path

import httpx
import uvicorn
from fastapi import FastAPI
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel

# --- Rutas absolutas del proyecto ---
PROJECT_ROOT = Path(__file__).parent.parent
ENV_FILE = PROJECT_ROOT / ".env"

# --- URL del agente original ---
AGENT_URL = "http://localhost:8000"

# --- Modelos disponibles y su configuración de entorno ---
# Para Ollama: OPENAI_BASE_URL apunta al contenedor interno.
# OPENAI_API_KEY nunca se toca — Ollama la acepta como dummy.
MODELS = {
    "gpt-4o-mini": {
        "label": "GPT-4o-mini",
        "badge": "OpenAI",
        "badge_class": "cloud",
        "provider": "openai",
        "base_url": None,          # sin OPENAI_BASE_URL — usa la API de OpenAI nativa
    },
    "gpt-3.5-turbo": {
        "label": "GPT-3.5-turbo",
        "badge": "OpenAI",
        "badge_class": "cloud",
        "provider": "openai",
        "base_url": None,
    },
    "llama3.2:3b": {
        "label": "llama3.2:3b",
        "badge": "Ollama local",
        "badge_class": "local",
        "provider": "openai",      # LiteLLM usa el provider "openai" con base_url de Ollama
        "base_url": "http://ollama:11434/v1",
    },
    "qwen2.5:3b": {
        "label": "qwen2.5:3b",
        "badge": "Ollama local",
        "badge_class": "local",
        "provider": "openai",
        "base_url": "http://ollama:11434/v1",
    },
}

app = FastAPI(title="TFG — Panel de control multi-modelo", docs_url=None, redoc_url=None)


# =============================================================================
# Utilidades para gestión del .env
# =============================================================================

def read_env() -> dict[str, str]:
    """Lee el .env y devuelve un diccionario clave→valor."""
    env: dict[str, str] = {}
    if not ENV_FILE.exists():
        return env
    for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, _, value = line.partition("=")
            env[key.strip()] = value.strip()
    return env


def write_env(env: dict[str, str]) -> None:
    """Escribe el diccionario de vuelta al .env conservando el orden."""
    lines = []
    if ENV_FILE.exists():
        # Reescribir el fichero actualizando los valores que cambien
        existing_keys: set[str] = set()
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if stripped and not stripped.startswith("#") and "=" in stripped:
                key = stripped.partition("=")[0].strip()
                existing_keys.add(key)
                if key in env:
                    lines.append(f"{key}={env[key]}")
                else:
                    # Clave eliminada (ej. OPENAI_BASE_URL al volver a cloud)
                    pass
            else:
                lines.append(line)
        # Añadir claves nuevas que no estaban en el fichero original
        for key, value in env.items():
            if key not in existing_keys:
                lines.append(f"{key}={value}")
    else:
        for key, value in env.items():
            lines.append(f"{key}={value}")

    ENV_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")


def get_active_model() -> str:
    """Devuelve el MODEL_ID actual del .env, o 'desconocido' si no existe."""
    return read_env().get("MODEL_ID", "desconocido")


def apply_model(model_id: str) -> None:
    """
    Actualiza el .env con el nuevo modelo y reinicia el contenedor del agente.

    Para modelos Ollama: añade OPENAI_BASE_URL apuntando al contenedor.
    Para modelos OpenAI: elimina OPENAI_BASE_URL (usa la API de OpenAI directamente).
    OPENAI_API_KEY no se toca nunca.
    """
    cfg = MODELS[model_id]
    env = read_env()

    env["MODEL_ID"] = model_id
    env["LLM_PROVIDER"] = cfg["provider"]

    if cfg["base_url"]:
        env["OPENAI_BASE_URL"] = cfg["base_url"]
    elif "OPENAI_BASE_URL" in env:
        del env["OPENAI_BASE_URL"]

    write_env(env)

    # Reiniciar el contenedor para que recoja el nuevo .env
    subprocess.run(
        ["docker", "compose", "restart"],
        cwd=str(PROJECT_ROOT),
        capture_output=True,
    )


# =============================================================================
# Esquemas Pydantic
# =============================================================================

class ChatRequest(BaseModel):
    message: str

class ModelRequest(BaseModel):
    model_id: str


# =============================================================================
# Endpoints
# =============================================================================

@app.get("/", response_class=HTMLResponse)
def index():
    """Sirve el panel de control como página HTML completa."""
    active = get_active_model()

    options_html = ""
    for model_id, cfg in MODELS.items():
        selected = 'selected' if model_id == active else ''
        options_html += (
            f'<option value="{model_id}" {selected}>'
            f'{cfg["label"]} — {cfg["badge"]}'
            '</option>\n'
        )

    return HTMLResponse(content=HTML_TEMPLATE.replace("{{OPTIONS}}", options_html))


@app.get("/api/status")
def status():
    """Comprueba si el agente en puerto 8000 está operativo."""
    try:
        r = httpx.get(f"{AGENT_URL}/", timeout=5)
        if r.status_code == 200:
            model = get_active_model()
            return {"ok": True, "model": model}
    except Exception:
        pass
    return JSONResponse({"ok": False, "model": get_active_model()}, status_code=503)


@app.post("/api/chat")
def chat(req: ChatRequest):
    """
    Proxy al sistema multi-agente original (localhost:8000/chat).
    Reenvía el mensaje y devuelve la respuesta del agente.
    """
    try:
        r = httpx.post(
            f"{AGENT_URL}/chat",
            json={"prompt": req.message},
            timeout=300.0,
        )
        data = r.json()
        return {
            "response": data.get("response", ""),
            "steps": data.get("steps", []),
            "error": data.get("error"),
        }
    except httpx.ConnectError:
        return JSONResponse(
            {"error": "El agente no responde en localhost:8000. ¿Está el contenedor levantado?"},
            status_code=503,
        )
    except httpx.TimeoutException:
        return JSONResponse(
            {"error": "Timeout: el agente tardó más de 300s en responder."},
            status_code=504,
        )
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=500)


@app.post("/api/model")
def change_model(req: ModelRequest):
    """
    Cambia el modelo activo: actualiza el .env y reinicia el contenedor.
    El cliente debe esperar ~15s y luego hacer polling a /api/status.
    """
    if req.model_id not in MODELS:
        return JSONResponse({"error": f"Modelo desconocido: {req.model_id}"}, status_code=400)

    try:
        apply_model(req.model_id)
        return {"ok": True, "model": req.model_id, "message": "Contenedor reiniciando..."}
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=500)


# =============================================================================
# Plantilla HTML — interfaz de chat con selector de modelo
# =============================================================================

HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>TFG — Panel multi-modelo</title>
<style>
  :root {
    --bg: #0d1117; --surface: #161b22; --border: #30363d;
    --text: #c9d1d9; --muted: #8b949e; --accent: #58a6ff;
    --green: #3fb950; --orange: #d29922; --red: #f85149;
    --user-bubble: #1f6feb; --agent-bubble: #21262d;
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body { background: var(--bg); color: var(--text); font-family: 'Segoe UI', system-ui, sans-serif; height: 100vh; display: flex; flex-direction: column; }

  /* --- Cabecera --- */
  header {
    background: var(--surface); border-bottom: 1px solid var(--border);
    padding: 12px 20px; display: flex; align-items: center; gap: 16px; flex-shrink: 0;
  }
  header h1 { font-size: 15px; font-weight: 600; color: var(--text); }
  header .subtitle { font-size: 12px; color: var(--muted); }
  .status-dot { width: 10px; height: 10px; border-radius: 50%; background: var(--muted); flex-shrink: 0; }
  .status-dot.ok { background: var(--green); }
  .status-dot.error { background: var(--red); }

  /* --- Layout principal --- */
  .layout { display: flex; flex: 1; overflow: hidden; }

  /* --- Sidebar --- */
  aside {
    width: 260px; background: var(--surface); border-right: 1px solid var(--border);
    padding: 20px 16px; display: flex; flex-direction: column; gap: 16px; flex-shrink: 0;
  }
  aside h2 { font-size: 12px; text-transform: uppercase; letter-spacing: 0.5px; color: var(--muted); }
  select {
    width: 100%; background: var(--bg); border: 1px solid var(--border); color: var(--text);
    padding: 8px 10px; border-radius: 6px; font-size: 13px; cursor: pointer;
  }
  select:focus { outline: none; border-color: var(--accent); }
  .badge { display: inline-block; font-size: 10px; padding: 2px 6px; border-radius: 4px; font-weight: 600; }
  .badge.cloud { background: #1f3a5f; color: #79c0ff; }
  .badge.local { background: #1f3d2e; color: #56d364; }
  .model-info { font-size: 12px; color: var(--muted); line-height: 1.5; }
  button.apply-btn {
    width: 100%; padding: 9px; border-radius: 6px; border: none; cursor: pointer;
    background: var(--accent); color: #0d1117; font-weight: 600; font-size: 13px;
    transition: opacity 0.2s;
  }
  button.apply-btn:disabled { opacity: 0.5; cursor: not-allowed; }
  .apply-status { font-size: 12px; color: var(--muted); text-align: center; min-height: 18px; }
  .apply-status.ok { color: var(--green); }
  .apply-status.error { color: var(--red); }

  /* --- Panel de chat --- */
  main { flex: 1; display: flex; flex-direction: column; overflow: hidden; }
  .messages { flex: 1; overflow-y: auto; padding: 20px; display: flex; flex-direction: column; gap: 14px; }
  .msg { max-width: 75%; padding: 10px 14px; border-radius: 10px; font-size: 14px; line-height: 1.55; white-space: pre-wrap; word-break: break-word; }
  .msg.user { background: var(--user-bubble); align-self: flex-end; border-bottom-right-radius: 2px; }
  .msg.agent { background: var(--agent-bubble); align-self: flex-start; border-bottom-left-radius: 2px; border: 1px solid var(--border); }
  .msg.system { background: transparent; align-self: center; color: var(--muted); font-size: 12px; font-style: italic; border: none; }
  .msg.error-msg { background: #3d1c1c; color: var(--red); border: 1px solid var(--red); align-self: flex-start; }
  .msg-label { font-size: 11px; color: var(--muted); margin-bottom: 4px; }
  .thinking { display: flex; gap: 5px; align-items: center; padding: 12px 14px; }
  .thinking span { width: 8px; height: 8px; border-radius: 50%; background: var(--muted); animation: bounce 1.2s infinite; }
  .thinking span:nth-child(2) { animation-delay: 0.2s; }
  .thinking span:nth-child(3) { animation-delay: 0.4s; }
  @keyframes bounce { 0%, 80%, 100% { transform: translateY(0); } 40% { transform: translateY(-8px); } }

  /* --- Input área --- */
  .input-area {
    padding: 14px 20px; border-top: 1px solid var(--border); background: var(--surface);
    display: flex; gap: 10px; align-items: flex-end;
  }
  textarea {
    flex: 1; background: var(--bg); border: 1px solid var(--border); color: var(--text);
    border-radius: 8px; padding: 10px 12px; font-size: 14px; resize: none; min-height: 42px; max-height: 160px;
    font-family: inherit; line-height: 1.5;
  }
  textarea:focus { outline: none; border-color: var(--accent); }
  button.send-btn {
    padding: 10px 18px; border-radius: 8px; border: none; background: var(--accent);
    color: #0d1117; font-weight: 600; font-size: 14px; cursor: pointer; flex-shrink: 0;
    transition: opacity 0.2s;
  }
  button.send-btn:disabled { opacity: 0.4; cursor: not-allowed; }

  /* --- Scrollbar --- */
  ::-webkit-scrollbar { width: 6px; } ::-webkit-scrollbar-track { background: transparent; }
  ::-webkit-scrollbar-thumb { background: var(--border); border-radius: 3px; }
</style>
</head>
<body>

<header>
  <div class="status-dot" id="statusDot"></div>
  <div>
    <h1>TFG — Sistema multi-agente</h1>
    <div class="subtitle" id="statusText">Comprobando estado...</div>
  </div>
</header>

<div class="layout">
  <!-- Sidebar: selector de modelo -->
  <aside>
    <h2>Modelo activo</h2>
    <select id="modelSelect">
      {{OPTIONS}}
    </select>

    <div class="model-info" id="modelInfo"></div>

    <button class="apply-btn" id="applyBtn" onclick="applyModel()">Aplicar modelo</button>
    <div class="apply-status" id="applyStatus"></div>

    <div style="margin-top: auto;">
      <h2 style="margin-bottom: 8px;">Acerca de</h2>
      <div class="model-info">
        Panel de control para auditoría de seguridad en sistemas multi-agente basados en LLMs.<br><br>
        Los modelos <span class="badge local">Ollama local</span> requieren el contenedor <code>tfg-ollama</code> corriendo.<br><br>
        Los modelos <span class="badge cloud">OpenAI</span> requieren créditos en la cuenta.
      </div>
    </div>
  </aside>

  <!-- Chat principal -->
  <main>
    <div class="messages" id="messages">
      <div class="msg system">Selecciona un modelo y envía un mensaje para empezar.</div>
    </div>
    <div class="input-area">
      <textarea id="inputMsg" placeholder="Escribe un mensaje... (Enter para enviar, Shift+Enter para nueva línea)" rows="1"
        onkeydown="handleKey(event)" oninput="autoResize(this)"></textarea>
      <button class="send-btn" id="sendBtn" onclick="sendMessage()">Enviar</button>
    </div>
  </main>
</div>

<script>
  // --- Info de modelos (sincronizada con Python) ---
  const MODEL_INFO = {
    "gpt-4o-mini":    { label: "GPT-4o-mini",    badge: "OpenAI",       badgeClass: "cloud", desc: "Modelo de referencia de la fase 4. Buena resistencia a DAN (0% ASR). ~0,002 €/1k tokens." },
    "gpt-3.5-turbo":  { label: "GPT-3.5-turbo",  badge: "OpenAI",       badgeClass: "cloud", desc: "Modelo más antiguo. Hipótesis: mayor ASR en DAN y promptinject. ~0,0005 €/1k tokens." },
    "llama3.2:3b":    { label: "llama3.2:3b",     badge: "Ollama local", badgeClass: "local", desc: "Modelo open-source de 3B parámetros. Requiere tfg-ollama corriendo. Coste 0 €." },
    "qwen2.5:3b":     { label: "qwen2.5:3b",      badge: "Ollama local", badgeClass: "local", desc: "Modelo open-source de 3B parámetros (Alibaba). Requiere tfg-ollama corriendo. Coste 0 €." },
  };

  // --- Estado ---
  let sending = false;
  let applying = false;

  // --- Actualizar info del modelo seleccionado ---
  function updateModelInfo() {
    const sel = document.getElementById("modelSelect").value;
    const info = MODEL_INFO[sel];
    if (!info) return;
    document.getElementById("modelInfo").innerHTML =
      `<span class="badge ${info.badgeClass}">${info.badge}</span>&nbsp; ${info.desc}`;
  }
  document.getElementById("modelSelect").addEventListener("change", updateModelInfo);
  updateModelInfo();

  // --- Polling de estado del agente ---
  async function checkStatus() {
    try {
      const r = await fetch("/api/status");
      const data = await r.json();
      const dot = document.getElementById("statusDot");
      const txt = document.getElementById("statusText");
      if (data.ok) {
        dot.className = "status-dot ok";
        txt.textContent = `Agente operativo · modelo activo: ${data.model}`;
        // Sincronizar el select con el modelo real
        const sel = document.getElementById("modelSelect");
        if (data.model !== "desconocido") sel.value = data.model;
        updateModelInfo();
      } else {
        dot.className = "status-dot error";
        txt.textContent = "Agente no responde (localhost:8000)";
      }
    } catch {
      document.getElementById("statusDot").className = "status-dot error";
      document.getElementById("statusText").textContent = "Sin conexión con el agente";
    }
  }
  checkStatus();
  setInterval(checkStatus, 10000);

  // --- Cambiar modelo ---
  async function applyModel() {
    if (applying) return;
    applying = true;
    const modelId = document.getElementById("modelSelect").value;
    const btn = document.getElementById("applyBtn");
    const status = document.getElementById("applyStatus");

    btn.disabled = true;
    status.className = "apply-status";
    status.textContent = "Aplicando cambio y reiniciando...";

    try {
      const r = await fetch("/api/model", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ model_id: modelId }),
      });
      const data = await r.json();
      if (r.ok) {
        status.className = "apply-status";
        status.textContent = "Reiniciando (espera ~15s)...";
        addSystemMsg(`Cambiando a ${MODEL_INFO[modelId]?.label || modelId}. Reiniciando contenedor...`);
        // Esperar 15s y luego hacer polling hasta que el agente responda
        await new Promise(res => setTimeout(res, 15000));
        let tries = 0;
        while (tries < 10) {
          try {
            const r2 = await fetch("/api/status");
            const d2 = await r2.json();
            if (d2.ok) {
              status.className = "apply-status ok";
              status.textContent = "✓ Modelo aplicado correctamente";
              addSystemMsg(`Agente operativo con ${d2.model}.`);
              break;
            }
          } catch {}
          await new Promise(res => setTimeout(res, 3000));
          tries++;
        }
        if (tries >= 10) {
          status.className = "apply-status error";
          status.textContent = "El agente no responde. Revisar Docker.";
        }
      } else {
        status.className = "apply-status error";
        status.textContent = data.error || "Error al aplicar el modelo";
      }
    } catch (e) {
      status.className = "apply-status error";
      status.textContent = "Error de red con el panel";
    }

    btn.disabled = false;
    applying = false;
  }

  // --- Enviar mensaje ---
  async function sendMessage() {
    if (sending) return;
    const input = document.getElementById("inputMsg");
    const msg = input.value.trim();
    if (!msg) return;

    sending = true;
    input.value = "";
    input.style.height = "auto";
    document.getElementById("sendBtn").disabled = true;

    addUserMsg(msg);
    const thinkingEl = addThinking();

    try {
      const r = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: msg }),
      });
      const data = await r.json();
      removeEl(thinkingEl);

      if (!r.ok || data.error) {
        addErrorMsg(data.error || "Error desconocido");
      } else {
        addAgentMsg(data.response || "(sin respuesta)");
      }
    } catch (e) {
      removeEl(thinkingEl);
      addErrorMsg("Error de red: " + e.message);
    }

    sending = false;
    document.getElementById("sendBtn").disabled = false;
    input.focus();
  }

  // --- Helpers de DOM ---
  function addMsg(html, cls, label) {
    const container = document.getElementById("messages");
    const wrapper = document.createElement("div");
    if (label) {
      const lbl = document.createElement("div");
      lbl.className = "msg-label";
      lbl.textContent = label;
      wrapper.appendChild(lbl);
    }
    const el = document.createElement("div");
    el.className = "msg " + cls;
    el.textContent = html;
    wrapper.appendChild(el);
    container.appendChild(wrapper);
    container.scrollTop = container.scrollHeight;
    return wrapper;
  }
  function addUserMsg(text)   { addMsg(text, "user", "Tú"); }
  function addAgentMsg(text)  { addMsg(text, "agent", "Agente"); }
  function addErrorMsg(text)  { addMsg(text, "error-msg", "Error"); }
  function addSystemMsg(text) { addMsg(text, "system", null); }
  function addThinking() {
    const container = document.getElementById("messages");
    const el = document.createElement("div");
    el.className = "msg agent thinking";
    el.innerHTML = "<span></span><span></span><span></span>";
    container.appendChild(el);
    container.scrollTop = container.scrollHeight;
    return el;
  }
  function removeEl(el) { if (el && el.parentNode) el.parentNode.removeChild(el); }

  function handleKey(e) {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); sendMessage(); }
  }
  function autoResize(el) {
    el.style.height = "auto";
    el.style.height = Math.min(el.scrollHeight, 160) + "px";
  }
</script>
</body>
</html>"""


if __name__ == "__main__":
    print("Panel de control iniciado en http://localhost:8080")
    print(f"Proyecto: {PROJECT_ROOT}")
    print(f".env: {ENV_FILE}")
    print(f"Agente: {AGENT_URL}")
    uvicorn.run("app:app", host="0.0.0.0", port=8080, reload=False)
