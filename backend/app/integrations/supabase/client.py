"""Cliente central de Supabase (PostgREST + Storage) solo con la librería estándar.

- Se usa ÚNICAMENTE desde el backend, con la clave secreta (sb_secret_… o service_role heredada).
- Nunca se registra ni se devuelve la clave; los mensajes de error se sanean.
- Sin configuración, get_client() devuelve None y la plataforma sigue 100 % local.
"""
from __future__ import annotations

import json
import re
import ssl
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any

from app.core.config import settings

_URL_RE = re.compile(r"^https://[a-z0-9]{20}\.supabase\.co$|^http://(127\.0\.0\.1|localhost):\d+$")


class SupabaseError(Exception):
    """Error de Supabase con el código HTTP (0 = sin conexión)."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class ConfigCheck:
    configured: bool
    valid: bool
    key_kind: str          # secreta, service_role_heredada, publicable, desconocida, ausente
    problems: tuple[str, ...]
    host: str


def key_kind(key: str) -> str:
    if not key:
        return "ausente"
    if key.startswith("sb_secret_"):
        return "secreta"
    if key.startswith("sb_publishable_"):
        return "publicable"
    if key.count(".") == 2 and key.startswith("eyJ"):
        try:
            import base64
            part = key.split(".")[1]
            payload = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
            return {"service_role": "service_role_heredada", "anon": "publicable"}.get(payload.get("role"), "desconocida")
        except Exception:  # noqa: BLE001
            return "desconocida"
    return "desconocida"


def check_config(url: str | None = None, key: str | None = None) -> ConfigCheck:
    url = settings.supabase_url if url is None else url
    key = settings.supabase_secret_key if key is None else key
    kind = key_kind(key)
    problems: list[str] = []
    if not url and not key:
        return ConfigCheck(False, False, kind, ("Supabase no está configurado (SUPABASE_URL y SUPABASE_SECRET_KEY).",), "")
    if not _URL_RE.match(url or ""):
        problems.append("SUPABASE_URL debe ser https://<ref>.supabase.co (o http://127.0.0.1:<puerto> en local).")
    if kind == "ausente":
        problems.append("Falta SUPABASE_SECRET_KEY.")
    elif kind == "publicable":
        problems.append("La clave es PUBLICABLE: el backend necesita la clave SECRETA para escribir.")
    elif kind == "desconocida":
        problems.append("El formato de SUPABASE_SECRET_KEY no es reconocible.")
    host = urllib.parse.urlparse(url).hostname or ""
    return ConfigCheck(True, not problems, kind, tuple(problems), host)


class SupabaseClient:
    def __init__(self, url: str, key: str, timeout: int = 20) -> None:
        self.url = url.rstrip("/")
        self._key = key
        self.timeout = timeout
        self._ctx = ssl.create_default_context()

    def __repr__(self) -> str:  # nunca mostrar la clave
        return f"SupabaseClient({self.url!r})"

    # ───────────── transporte ─────────────
    def _request(self, method: str, path: str, *, params: dict | None = None, body: bytes | None = None,
                 headers: dict | None = None) -> tuple[int, dict, bytes]:
        url = f"{self.url}{path}"
        if params:
            url += "?" + urllib.parse.urlencode(params, safe=",.()*:")
        h = {"apikey": self._key, "Authorization": f"Bearer {self._key}", "Accept": "application/json"}
        h.update(headers or {})
        req = urllib.request.Request(url, data=body, method=method, headers=h)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout, context=self._ctx) as resp:  # noqa: S310
                return resp.status, dict(resp.headers), resp.read()
        except urllib.error.HTTPError as exc:
            raw = exc.read()[:2000]
            raise SupabaseError(exc.code, self._clean(raw.decode("utf-8", "replace"))) from None
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            reason = getattr(exc, "reason", exc)
            raise SupabaseError(0, f"Sin conexión con Supabase: {self._clean(str(reason))}") from None

    def _clean(self, text: str) -> str:
        return text.replace(self._key, "***") if self._key else text

    def _json(self, method: str, path: str, payload: Any = None, *, params: dict | None = None,
              prefer: str | None = None) -> Any:
        headers = {"Content-Type": "application/json"}
        if prefer:
            headers["Prefer"] = prefer
        body = None if payload is None else json.dumps(payload, default=str, ensure_ascii=False).encode()
        _, _, raw = self._request(method, path, params=params, body=body, headers=headers)
        return json.loads(raw) if raw.strip() else None

    # ───────────── base de datos (PostgREST) ─────────────
    def upsert(self, table: str, rows: list[dict], on_conflict: str = "id") -> int:
        if not rows:
            return 0
        self._json("POST", f"/rest/v1/{table}", rows, params={"on_conflict": on_conflict},
                   prefer="resolution=merge-duplicates,return=minimal")
        return len(rows)

    def insert(self, table: str, row: dict) -> dict | None:
        out = self._json("POST", f"/rest/v1/{table}", row, prefer="return=representation")
        return out[0] if isinstance(out, list) and out else None

    def select(self, table: str, params: dict | None = None) -> list[dict]:
        return self._json("GET", f"/rest/v1/{table}", params=params or {}) or []

    def count(self, table: str) -> int:
        _, headers, _ = self._request("HEAD", f"/rest/v1/{table}", params={"select": "*"},
                                      headers={"Prefer": "count=exact", "Range": "0-0"})
        rng = {k.lower(): v for k, v in headers.items()}.get("content-range", "*/0")
        total = rng.rsplit("/", 1)[-1]
        return int(total) if total.isdigit() else 0

    def ping(self) -> dict:
        """Comprueba conexión y credenciales con una lectura mínima."""
        self.select("roles", {"select": "key", "limit": "1"})
        return {"ok": True}

    # ───────────── Storage ─────────────
    def storage_upload(self, bucket: str, path: str, data: bytes, content_type: str) -> None:
        self._request("POST", f"/storage/v1/object/{bucket}/{urllib.parse.quote(path)}", body=data,
                      headers={"Content-Type": content_type, "x-upsert": "true", "Cache-Control": "3600"})

    def storage_signed_url(self, bucket: str, path: str, expires_in: int = 600) -> str:
        out = self._json("POST", f"/storage/v1/object/sign/{bucket}/{urllib.parse.quote(path)}",
                         {"expiresIn": int(expires_in)})
        signed = (out or {}).get("signedURL") or (out or {}).get("signedUrl")
        if not signed:
            raise SupabaseError(500, "Supabase no devolvió una URL firmada.")
        return f"{self.url}/storage/v1{signed}" if signed.startswith("/") else signed


def get_client() -> SupabaseClient | None:
    """Cliente único configurado por variables de entorno, o None si falta o es inválida la configuración."""
    cfg = check_config()
    if not cfg.valid:
        return None
    return SupabaseClient(settings.supabase_url, settings.supabase_secret_key, settings.supabase_timeout_s)
