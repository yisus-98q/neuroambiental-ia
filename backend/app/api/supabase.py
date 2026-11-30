"""API de la integración con Supabase: estado, sincronización y Storage. La clave nunca sale del backend."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core import jobs
from app.core.audit import audit
from app.core.security import require_role
from app.database.session import get_db
from app.integrations.supabase import client as sb
from app.integrations.supabase import storage as sb_storage
from app.integrations.supabase import sync as sb_sync
from app.models import DataRecord, User

router = APIRouter(prefix="/api/supabase", tags=["Supabase"])
_LAST: dict = {}   # último resultado de sincronización en este proceso (también queda en sync_log y auditoría)


def _client_or_503() -> sb.SupabaseClient:
    c = sb.get_client()
    if c is None:
        cfg = sb.check_config()
        raise HTTPException(503, " ".join(cfg.problems) or "Supabase no está configurado.")
    return c


def _remote_error(exc: sb.SupabaseError) -> HTTPException:
    if exc.status == 0:
        return HTTPException(503, str(exc))
    if exc.status in (401, 403):
        return HTTPException(502, "Supabase rechazó las credenciales del backend (revise SUPABASE_SECRET_KEY).")
    return HTTPException(502, f"Supabase respondió {exc.status}: {str(exc)[:300]}")


@router.get("/status")
def status(_: User = Depends(require_role("analista"))) -> dict:
    """Configuración, conectividad y última sincronización. Nunca devuelve la clave."""
    cfg = sb.check_config()
    out = {"configurado": cfg.configured, "config_valida": cfg.valid, "host": cfg.host, "tipo_clave": cfg.key_kind,
           "problemas": list(cfg.problems), "conectado": False, "error": None, "ultima_sincronizacion": None,
           "sincronizacion_local": _LAST or None, "tablas": sb_sync.TABLES, "buckets": list(sb_storage.BUCKETS)}
    c = sb.get_client()
    if c is None:
        return out
    try:
        c.ping()
        out["conectado"] = True
        last = c.select("sync_log", {"select": "started_at,finished_at,ok,tables,error", "order": "started_at.desc",
                                     "limit": "1"})
        out["ultima_sincronizacion"] = last[0] if last else None
    except sb.SupabaseError as exc:
        out["error"] = _remote_error(exc).detail
    return out


class SyncIn(BaseModel):
    tables: list[str] | None = Field(default=None, description="Vacío = todas las tablas")


@router.post("/sync")
def sync(body: SyncIn | None = None, user: User = Depends(require_role("admin")),
         db: Session = Depends(get_db)) -> dict:
    """Réplica local → Supabase (upsert idempotente, sin borrar nada). Un trabajo a la vez, cancelable."""
    c = _client_or_503()
    tables = (body.tables if body else None) or None
    try:
        with jobs.exclusive("Sincronización con Supabase", estimate_mb=60):
            result = sb_sync.run_sync(db, c, tables=tables, triggered_by=user.id)
    except jobs.Busy as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except sb.SupabaseError as exc:
        audit(db, "supabase_sync", user_id=user.id, success=False, details={"error": str(exc)[:300]})
        _LAST.clear()
        _LAST.update({"ok": False, "error": str(exc)[:300]})
        raise _remote_error(exc) from exc
    audit(db, "supabase_sync", user_id=user.id, details={"tables": result["tables"], "total": result["total"]})
    _LAST.clear()
    _LAST.update(result)
    return result


@router.post("/storage/data-records/{record_id}")
def upload_record(record_id: str, user: User = Depends(require_role("analista")), db: Session = Depends(get_db)) -> dict:
    """Sube el archivo de un registro de NEURODATA a su bucket privado (solo si la licencia lo permite)."""
    record = db.get(DataRecord, record_id)
    if record is None:
        raise HTTPException(404, "Registro no encontrado.")
    c = _client_or_503()
    try:
        artifact = sb_storage.upload_record(c, record, user)
    except sb_storage.StorageRefused as exc:
        audit(db, "supabase_storage_subida", user_id=user.id, target_type="data_record", target_id=record_id,
              success=False, details={"motivo": str(exc)})
        raise HTTPException(409, str(exc)) from exc
    except sb.SupabaseError as exc:
        raise _remote_error(exc) from exc
    audit(db, "supabase_storage_subida", user_id=user.id, target_type="data_record", target_id=record_id,
          details={"bucket": artifact["bucket"], "path": artifact["path"], "sha256": artifact["sha256"]})
    return artifact


class SignIn(BaseModel):
    bucket: str
    path: str = Field(min_length=3, max_length=512)
    expires_in: int = Field(default=600, ge=60, le=3600)


@router.post("/storage/signed-url")
def signed_url(body: SignIn, user: User = Depends(require_role("analista")), db: Session = Depends(get_db)) -> dict:
    c = _client_or_503()
    try:
        url = sb_storage.signed_url(c, body.bucket, body.path, body.expires_in)
    except sb_storage.StorageRefused as exc:
        raise HTTPException(404, str(exc)) from exc
    except sb.SupabaseError as exc:
        raise _remote_error(exc) from exc
    audit(db, "supabase_storage_descarga", user_id=user.id, target_type="artifact", target_id=body.path[:64],
          details={"bucket": body.bucket})
    return {"url": url, "expira_en_s": body.expires_in}
