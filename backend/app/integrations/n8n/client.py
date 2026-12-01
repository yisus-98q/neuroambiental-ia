"""NEURO N8N CONNECTOR: cliente mínimo de la API pública de n8n (solo librería estándar).

Endpoints usados (documentados por n8n):
- GET  {N8N_URL}/api/v1/workflows?limit=1         (comprobar conexión y credencial; cabecera X-N8N-API-KEY)
- GET  {N8N_URL}/api/v1/executions/{id}           (estado de una ejecución)
- POST {N8N_URL}/webhook/{ruta}                   (disparar un workflow con nodo Webhook en producción)
La integración es OPCIONAL: sin N8N_URL la plataforma y el agente siguen funcionando con sus herramientas internas.
La clave nunca se devuelve ni se registra.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import ssl
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass


class N8nError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class N8nConfig:
    url: str
    api_key: str
    webhook_secret: str
    timeout_s: int

    @property
    def configured(self) -> bool:
        return bool(self.url)

    @property
    def valid_url(self) -> bool:
        return bool(re.match(r"^https?://[^\s/]+(:\d+)?(/[^\s]*)?$", self.url))


def config() -> N8nConfig:
    try:
        timeout = int(os.environ.get("N8N_TIMEOUT_S", "20"))
    except ValueError:
        timeout = 20
    return N8nConfig(os.environ.get("N8N_URL", "").strip().rstrip("/"), os.environ.get("N8N_API_KEY", "").strip(),
                     os.environ.get("N8N_WEBHOOK_SECRET", "").strip(), max(3, min(timeout, 120)))


def sign(secret: str, body: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


class N8nClient:
    def __init__(self, cfg: N8nConfig) -> None:
        self.cfg = cfg
        self._ctx = ssl.create_default_context()

    def __repr__(self) -> str:
        return f"N8nClient({self.cfg.url!r})"

    def _clean(self, text: str) -> str:
        for s in (self.cfg.api_key, self.cfg.webhook_secret):
            if s:
                text = text.replace(s, "***")
        return text

    def _req(self, method: str, url: str, body: bytes | None = None, headers: dict | None = None) -> tuple[int, bytes]:
        req = urllib.request.Request(url, data=body, method=method, headers={"Accept": "application/json", **(headers or {})})
        try:
            with urllib.request.urlopen(req, timeout=self.cfg.timeout_s, context=self._ctx) as r:  # noqa: S310
                return r.status, r.read()
        except urllib.error.HTTPError as exc:
            raise N8nError(exc.code, self._clean(exc.read()[:500].decode("utf-8", "replace"))) from None
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise N8nError(0, f"Sin conexión con n8n: {self._clean(str(getattr(exc, 'reason', exc)))}") from None

    def _api(self, path: str) -> dict:
        if not self.cfg.api_key:
            raise N8nError(401, "Falta N8N_API_KEY para usar la API de n8n.")
        _, raw = self._req("GET", f"{self.cfg.url}/api/v1{path}", headers={"X-N8N-API-KEY": self.cfg.api_key})
        return json.loads(raw or b"{}")

    def ping(self) -> dict:
        data = self._api("/workflows?limit=1")
        return {"ok": True, "workflows_visibles": len(data.get("data", []))}

    def get_execution(self, execution_id: str) -> dict:
        if not re.fullmatch(r"[0-9]{1,20}", execution_id):
            raise N8nError(400, "Identificador de ejecución no válido.")
        d = self._api(f"/executions/{execution_id}")
        return {"id": str(d.get("id")), "estado": d.get("status") or ("success" if d.get("finished") else "running"),
                "inicio": d.get("startedAt"), "fin": d.get("stoppedAt"), "workflow_id": str(d.get("workflowId", ""))}

    def trigger(self, webhook_path: str, payload: dict) -> dict:
        if not re.fullmatch(r"[A-Za-z0-9_\-/]{1,120}", webhook_path):
            raise N8nError(400, "Ruta de webhook no válida.")
        body = json.dumps(payload, ensure_ascii=False, default=str).encode()
        headers = {"Content-Type": "application/json"}
        if self.cfg.webhook_secret:
            headers["X-Neuro-Signature"] = sign(self.cfg.webhook_secret, body)
        status, raw = self._req("POST", f"{self.cfg.url}/webhook/{urllib.parse.quote(webhook_path)}", body, headers)
        try:
            data = json.loads(raw) if raw.strip() else {}
        except ValueError:
            data = {"respuesta": raw[:500].decode("utf-8", "replace")}
        return {"http": status, "respuesta": data}


def get_client() -> N8nClient | None:
    cfg = config()
    if not cfg.configured or not cfg.valid_url:
        return None
    return N8nClient(cfg)
