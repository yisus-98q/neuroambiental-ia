"""Sincronización local (SQLite) → Supabase.

- La base local sigue siendo la fuente de verdad: la plataforma funciona sin conexión.
- Upsert idempotente por id (mismos id que en local): repetir la sincronización no duplica nada.
- Nunca se borra nada en Supabase ni se envían contraseñas, tokens de sesión ni conversaciones.
- Por lotes y con cancelación cooperativa (core.jobs), para no saturar el equipo de 4 GB.
"""
from __future__ import annotations

import hashlib
import math
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, date, datetime

from sqlalchemy import inspect, select
from sqlalchemy.orm import Session

from app.core import jobs
from app.integrations.supabase.client import SupabaseClient
from app.models import (
    AIModel, Alert, AlertFollowup, AuditLog, Coordinate, DataRecord, Event, Measurement, Prediction, Report, Run,
    Sensor, Source, Territory, User,
)
from app.models.simulator import SimScenario
from app.models.validation import Approval, Evaluation, Experiment
from app.models.voice import VoiceNote

BATCH = 500


def _clean(value):
    """JSON válido para PostgREST: fechas ISO en UTC y sin NaN/Infinito."""
    if isinstance(value, datetime):
        return (value if value.tzinfo else value.replace(tzinfo=UTC)).isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {str(k): _clean(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_clean(v) for v in value]
    return value


def row_of(obj, exclude: tuple[str, ...] = ()) -> dict:
    return {c.key: _clean(getattr(obj, c.key)) for c in inspect(obj).mapper.column_attrs if c.key not in exclude}


def profile_row(u: User) -> dict:
    return {"id": u.id, "username": u.username, "full_name": u.full_name or "", "role_key": u.role_key,
            "is_active": u.is_active, "created_at": _clean(u.created_at)}


def dataset_version_row(r: DataRecord) -> dict | None:
    if not r.sha256:
        return None
    return {"id": hashlib.sha256(f"{r.id}:{r.sha256}".encode()).hexdigest()[:32], "data_record_id": r.id,
            "sha256": r.sha256, "file_size": r.file_size, "provenance": r.provenance or "",
            "manifest": _clean((r.extra or {}).get("manifest", {}))}


def run_metric_rows(run: Run) -> list[dict]:
    """Métricas numéricas de result_summary['metrics'] (un nivel de anidamiento: 'cv.f1')."""
    metrics = (run.result_summary or {}).get("metrics")
    out: list[dict] = []
    if not isinstance(metrics, dict):
        return out

    def add(name: str, v) -> None:
        if isinstance(v, bool) or not isinstance(v, int | float):
            return
        if isinstance(v, float) and not math.isfinite(v):
            return
        out.append({"run_id": run.id, "name": name[:120], "value": float(v)})

    for k, v in metrics.items():
        if isinstance(v, dict):
            for k2, v2 in v.items():
                add(f"{k}.{k2}", v2)
        else:
            add(str(k), v)
    return out


def _parents_first(items: list, parent_attr: str) -> list:
    """Orden topológico simple: cada fila después de su padre (evita violar la FK autorreferenciada)."""
    ids = {i.id for i in items}
    done: set[str] = set()
    ordered: list = []
    pending = list(items)
    while pending:
        rest = []
        for i in pending:
            p = getattr(i, parent_attr)
            if p is None or p not in ids or p in done:
                ordered.append(i)
                done.add(i.id)
            else:
                rest.append(i)
        if len(rest) == len(pending):     # ciclo (no debería existir): se envía igual
            ordered.extend(rest)
            break
        pending = rest
    return ordered


@dataclass
class TableSpec:
    remote: str
    rows: Callable[[Session], Iterator[dict]]
    on_conflict: str = "id"
    derived: list[TableSpec] = field(default_factory=list)


def _stream(model, to_row: Callable = row_of, order=None) -> Callable[[Session], Iterator[dict]]:
    def gen(db: Session) -> Iterator[dict]:
        stmt = select(model)
        if order is not None:
            stmt = stmt.order_by(order)
        for obj in db.scalars(stmt.execution_options(yield_per=BATCH)):
            row = to_row(obj)
            if row:
                yield row
    return gen


def _sorted(model, parent_attr: str) -> Callable[[Session], Iterator[dict]]:
    def gen(db: Session) -> Iterator[dict]:
        for obj in _parents_first(list(db.scalars(select(model))), parent_attr):
            yield row_of(obj)
    return gen


def _flat(model, fn: Callable[[object], list[dict]]) -> Callable[[Session], Iterator[dict]]:
    def gen(db: Session) -> Iterator[dict]:
        for obj in db.scalars(select(model).execution_options(yield_per=BATCH)):
            yield from fn(obj)
    return gen


# Orden = dependencias de claves foráneas en Supabase.
SPECS: list[TableSpec] = [
    TableSpec("profiles", _stream(User, profile_row)),
    TableSpec("sources", _stream(Source)),
    TableSpec("territories", _sorted(Territory, "parent_id")),
    TableSpec("coordinates", _stream(Coordinate)),
    TableSpec("data_records", _stream(DataRecord)),
    TableSpec("dataset_versions", _stream(DataRecord, dataset_version_row), on_conflict="data_record_id,sha256"),
    TableSpec("sensors", _stream(Sensor)),
    TableSpec("measurements", _stream(Measurement)),
    TableSpec("events", _stream(Event)),
    TableSpec("alerts", _stream(Alert)),
    TableSpec("alert_followups", _stream(AlertFollowup)),
    TableSpec("ai_models", _stream(AIModel)),
    TableSpec("runs", _stream(Run)),
    TableSpec("run_metrics", _flat(Run, run_metric_rows), on_conflict="run_id,name"),
    TableSpec("predictions", _stream(Prediction)),
    TableSpec("sv_experiments", _stream(Experiment)),
    TableSpec("sv_evaluations", _stream(Evaluation)),
    TableSpec("sv_approvals", _stream(Approval)),
    TableSpec("sim_scenarios", _sorted(SimScenario, "parent_id")),
    TableSpec("reports", _stream(Report)),
    # El audio de las notas es local: nunca se envía (ni su ruta) a Supabase.
    TableSpec("voice_notes", _stream(VoiceNote, lambda n: row_of(n, exclude=("audio_path", "audio_sha256", "audio_bytes")))),
    TableSpec("audit_logs", _stream(AuditLog, order=AuditLog.at)),
]
TABLES = [s.remote for s in SPECS]


def _batches(rows: Iterable[dict], size: int = BATCH) -> Iterator[list[dict]]:
    buf: list[dict] = []
    for r in rows:
        buf.append(r)
        if len(buf) >= size:
            yield buf
            buf = []
    if buf:
        yield buf


def run_sync(db: Session, client: SupabaseClient, *, tables: list[str] | None = None,
             triggered_by: str | None = None) -> dict:
    """Envía las tablas indicadas (o todas). Devuelve filas enviadas por tabla. Lanza SupabaseError o Cancelled."""
    unknown = sorted(set(tables or []) - set(TABLES))
    if unknown:
        raise ValueError(f"Tablas desconocidas: {', '.join(unknown)}")
    specs = [s for s in SPECS if not tables or s.remote in tables]
    started = datetime.now(UTC)
    sent: dict[str, int] = {}
    error: str | None = None
    try:
        for i, spec in enumerate(specs):
            jobs.set_progress(i / len(specs), f"Sincronizando {spec.remote}")
            n = 0
            for batch in _batches(spec.rows(db)):
                jobs.check_cancel()
                n += client.upsert(spec.remote, batch, on_conflict=spec.on_conflict)
            sent[spec.remote] = n
        jobs.set_progress(1.0, "Sincronización terminada")
    except Exception as exc:
        error = str(exc)[:500]
        raise
    finally:
        _log(client, started, sent, error, triggered_by)
    return {"ok": True, "started_at": started.isoformat(), "tables": sent, "total": sum(sent.values())}


def _log(client: SupabaseClient, started: datetime, sent: dict, error: str | None, triggered_by: str | None) -> None:
    """Registro best-effort en sync_log (si falla la conexión, la auditoría local ya lo registra)."""
    try:
        client.insert("sync_log", {"started_at": started.isoformat(), "ok": error is None, "tables": sent,
                                   "error": error, "triggered_by": triggered_by if "profiles" in sent else None})
    except Exception:  # noqa: BLE001
        pass


def push_profile(client: SupabaseClient, user: User) -> None:
    client.upsert("profiles", [profile_row(user)])
