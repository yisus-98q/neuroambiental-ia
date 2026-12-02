"""NEURO AGENT CORE · modelo de lenguaje LIBRE y LOCAL (llama.cpp `llama-server`, API compatible con OpenAI).

- Modelo verificado en el equipo de 4 GB: Qwen2.5-0.5B-Instruct Q4_K_M (Apache 2.0, ~470 MB, CPU). En el equipo de
  16 GB conviene uno mayor (p. ej. Qwen2.5-1.5B/3B-Instruct Q4): solo cambia el .gguf que carga llama-server.
- Corre en un proceso aparte (scripts/iniciar_llm.bat): si no está levantado, el agente sigue funcionando con la red
  local de intenciones (modo alternativo) y lo informa.
- Papel acotado: la red de intenciones y las herramientas registradas siguen decidiendo las ACCIONES; el modelo solo
  CONVERSA cuando ninguna herramienta encaja, con el estado real del sistema como contexto. No ejecuta código ni
  accede a la base de datos. Sus respuestas se marcan como generadas y pueden contener errores.
Variables (.env local): NEURO_LLM_URL (por defecto http://127.0.0.1:8081), NEURO_LLM_ENABLED (1 para usarlo).
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request

TIMEOUT_S = 60
MAX_TOKENS = 110   # respuestas breves: en CPU lenta cada token cuenta
NOTE = "Respuesta generada por un modelo de lenguaje local; puede contener errores. Verifique con los datos del sistema."

SYSTEM = (
    "Eres NEUROVOICE, la asistente de NEUROAMBIENTAL IA, una plataforma experimental de inteligencia ambiental y "
    "territorial para el Perú. Respondes en español claro, breve (máximo 4 frases), con tono cálido y profesional. "
    "Reglas: no inventes datos, cifras, alertas ni resultados; usa solo el CONTEXTO dado. Si no sabes algo o no hay "
    "datos, dilo. Las alertas y predicciones son experimentales, no avisos oficiales. Las simulaciones son sintéticas "
    "y no están validadas en campo. Si la persona quiere una acción (simular, consultar alertas, entrenar, generar un "
    "informe), sugiérele pedirla con palabras directas, por ejemplo «muéstrame las alertas»."
)


def url() -> str:
    return os.environ.get("NEURO_LLM_URL", "http://127.0.0.1:8081").rstrip("/")


def enabled() -> bool:
    return os.environ.get("NEURO_LLM_ENABLED", "0").strip() == "1"


def _req(path: str, body: dict | None = None, timeout: float = TIMEOUT_S) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(url() + path, data=data, headers={"Content-Type": "application/json"},
                               method="POST" if body is not None else "GET")
    with urllib.request.urlopen(r, timeout=timeout) as resp:  # noqa: S310 - solo localhost configurado por el usuario
        return json.loads(resp.read().decode("utf-8"))


def status() -> dict:
    out = {"motor": "llama.cpp (llama-server)", "url": url(), "habilitado": enabled(), "disponible": False,
           "modelo": None, "nota": "Modo alternativo: red local de intenciones."}
    if not enabled():
        out["nota"] = "Desactivado (NEURO_LLM_ENABLED=0). El agente usa la red local de intenciones."
        return out
    try:
        models = _req("/v1/models", timeout=3)
        out["modelo"] = (models.get("data") or [{}])[0].get("id")
        out["disponible"] = True
        out["nota"] = "Conversación libre con el modelo local; las acciones siguen pasando por las herramientas."
    except (urllib.error.URLError, OSError, ValueError, TimeoutError) as exc:
        out["nota"] = f"No responde en {url()} ({type(exc).__name__}). Inicie scripts\\iniciar_llm.bat."
    return out


def chat(question: str, context: str, history: list[dict] | None = None) -> dict:
    """Devuelve {"texto", "ms", "modelo"}; lanza RuntimeError si el servidor no está disponible."""
    msgs = [{"role": "system", "content": SYSTEM + "\n\nCONTEXTO DEL SISTEMA (datos reales):\n" + context[:3000]}]
    for m in (history or [])[-6:]:
        role = "user" if m.get("role") == "usuario" else "assistant"
        msgs.append({"role": role, "content": str(m.get("content", ""))[:600]})
    msgs.append({"role": "user", "content": question[:1000]})
    t0 = time.perf_counter()
    try:
        r = _req("/v1/chat/completions", {"messages": msgs, "max_tokens": MAX_TOKENS, "temperature": 0.3,
                                          "top_p": 0.9, "repeat_penalty": 1.2, "stream": False})
    except (urllib.error.URLError, OSError, ValueError, TimeoutError) as exc:
        raise RuntimeError(f"El modelo local no respondió: {type(exc).__name__}") from exc
    text = (r.get("choices") or [{}])[0].get("message", {}).get("content", "").strip()
    text = re.sub(r"\s+", " ", re.sub(r"[*#`]+", "", text)).strip()     # sin Markdown: se lee en voz alta
    if not text:
        raise RuntimeError("El modelo local devolvió una respuesta vacía.")
    return {"texto": text, "ms": round((time.perf_counter() - t0) * 1000), "modelo": r.get("model")}


def system_context(db, registry) -> str:
    """Estado real y breve para anclar la respuesta (módulos, trabajos, alertas)."""
    from sqlalchemy import func, select

    from app.models import Alert
    from app.models.job import Job
    mods = "; ".join(f"{d.codename} ({d.name}): {getattr(d.status, "value", d.status)}" for d in registry.all())[:1800]
    jobs = dict(db.execute(select(Job.status, func.count()).group_by(Job.status)).all())
    alerts = db.scalar(select(func.count()).select_from(Alert)) or 0
    return f"Módulos: {mods}\nTrabajos del backend por estado: {jobs or 'ninguno'}\nAlertas registradas: {alerts}"
