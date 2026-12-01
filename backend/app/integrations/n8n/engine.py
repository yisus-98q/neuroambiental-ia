"""NEURO AUTOMATION ENGINE: registro de workflows autorizados, ejecución controlada y eventos de n8n.

- Solo se ejecutan workflows REGISTRADOS (workflows.json) y con activo=true; nunca uno desconocido.
- Parámetros validados por tipo; rol mínimo por workflow; cada ejecución queda en la auditoría.
- Eventos entrantes: firma HMAC-SHA256 obligatoria (N8N_WEBHOOK_SECRET) e idempotencia por event_id.
- n8n es opcional: si no está configurado o no responde, se informa sin bloquear la plataforma.
"""
from __future__ import annotations

import hmac
import json
from dataclasses import dataclass
from pathlib import Path

from app.core.security import ROLE_LEVELS
from app.integrations.n8n import client as n8n
from app.models import User

REGISTRY_FILE = Path(__file__).with_name("workflows.json")
_TYPES = {"str": str, "int": int, "float": (int, float), "bool": bool}


class AutomationError(Exception):
    pass


@dataclass(frozen=True)
class Workflow:
    id: str
    nombre: str
    descripcion: str
    categoria: str
    webhook_path: str
    parametros: dict
    rol_minimo: str
    riesgo: str
    timeout_s: int
    activo: bool
    version: int

    def public(self, user: User | None = None) -> dict:
        d = {k: getattr(self, k) for k in ("id", "nombre", "descripcion", "categoria", "parametros", "rol_minimo",
                                            "riesgo", "timeout_s", "activo", "version")}
        if user is not None:
            d["permitido"] = ROLE_LEVELS.get(user.role_key, 0) >= ROLE_LEVELS.get(self.rol_minimo, 3)
        return d


def registry() -> list[Workflow]:
    raw = json.loads(REGISTRY_FILE.read_text(encoding="utf-8"))
    fields = Workflow.__dataclass_fields__
    return [Workflow(**{k: w[k] for k in fields}) for w in raw.get("workflows", [])]


def find(query: str) -> Workflow | None:
    q = query.lower()
    wfs = registry()
    for w in wfs:
        if w.id == query:
            return w
    scored = [(sum(t in q for t in (w.nombre.lower().split() + w.id.split("-")) if len(t) > 3), w) for w in wfs]
    scored = [s for s in scored if s[0] > 0]
    return max(scored, key=lambda s: s[0])[1] if scored else None


def validate(w: Workflow, params: dict) -> dict:
    unknown = set(params) - set(w.parametros)
    if unknown:
        raise AutomationError(f"Parámetros no admitidos por «{w.nombre}»: {', '.join(sorted(unknown))}.")
    out = {}
    for name, typ in w.parametros.items():
        if name not in params:
            raise AutomationError(f"Falta el parámetro «{name}» ({typ}).")
        if not isinstance(params[name], _TYPES.get(typ, str)) or isinstance(params[name], bool) and typ != "bool":
            raise AutomationError(f"El parámetro «{name}» debe ser {typ}.")
        out[name] = params[name][:2000] if isinstance(params[name], str) else params[name]
    return out


def status() -> dict:
    cfg = n8n.config()
    out = {"configurado": cfg.configured, "url_valida": cfg.valid_url if cfg.configured else None,
           "clave_api": bool(cfg.api_key), "secreto_eventos": bool(cfg.webhook_secret), "conectado": False,
           "error": None, "workflows_registrados": len(registry()),
           "workflows_activos": sum(w.activo for w in registry())}
    c = n8n.get_client()
    if c is None:
        out["error"] = None if not cfg.configured else "N8N_URL no es una URL válida."
        return out
    try:
        out.update(c.ping())
        out["conectado"] = True
    except n8n.N8nError as exc:
        out["error"] = str(exc)[:300]
    return out


def execute(w: Workflow, params: dict, user: User) -> dict:
    if not w.activo:
        raise AutomationError(f"El workflow «{w.nombre}» está registrado pero no activo. Actívelo en n8n y en el registro.")
    if ROLE_LEVELS.get(user.role_key, 0) < ROLE_LEVELS.get(w.rol_minimo, 3):
        raise AutomationError(f"«{w.nombre}» requiere el rol {w.rol_minimo}.")
    clean = validate(w, params)
    c = n8n.get_client()
    if c is None:
        raise AutomationError("n8n no está configurado (N8N_URL en el .env del backend). La plataforma sigue funcionando sin él.")
    payload = {"workflow": w.id, "version": w.version, "parametros": clean, "solicitado_por": user.username}
    try:
        res = c.trigger(w.webhook_path, payload)
    except n8n.N8nError as exc:
        raise AutomationError(f"n8n no pudo ejecutar «{w.nombre}»: {str(exc)[:200]}") from exc
    return {"workflow": w.id, "http": res["http"], "respuesta": res["respuesta"]}


def verify_signature(body: bytes, header: str | None) -> bool:
    secret = n8n.config().webhook_secret
    if not secret or not header:
        return False
    return hmac.compare_digest(n8n.sign(secret, body), header.strip())
