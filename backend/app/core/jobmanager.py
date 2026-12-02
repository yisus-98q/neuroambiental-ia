"""Job Manager central: cola persistente en la BD, un trabajador en segundo plano y recuperación tras reinicio.

- Los trabajos viven en la tabla `jobs`: el navegador solo los crea, los consulta y pide pausar/cancelar/reanudar.
  Cambiar de página, recargar o cerrar sesión no los detiene.
- Un solo hilo trabajador por proceso (el servidor corre con --workers 1) los ejecuta por prioridad y antigüedad,
  dentro de core.jobs.exclusive (memoria y un proceso pesado a la vez).
- Al arrancar, recover(): un trabajo que quedó «running» se marca «resumable» y vuelve a la cola si su tipo sabe
  reanudarse (campañas: punto de control `next_index`; entrenamiento: se repite desde el principio con la misma
  semilla) o «interrupted» si no.
- dedup_key impide dos trabajos activos iguales (p. ej. la misma campaña dos veces).
- «completed» exige que el manejador devuelva un resultado; sin resultado el trabajo es «failed».
"""
from __future__ import annotations

import logging
import os
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import jobs
from app.database.session import SessionLocal
from app.models.job import ACTIVE_STATES, Job

log = logging.getLogger("neuroambiental.jobs")
LOG_MAX = 200          # entradas de registro guardadas por trabajo


class JobError(Exception):
    pass


class Paused(Exception):
    pass


@dataclass
class Handler:
    fn: Callable[[Session, Job, "Context"], dict]
    resumable: bool       # puede volver a la cola tras un reinicio sin duplicar resultados
    pausable: bool        # admite pausa mientras corre (entre pasos)
    note: str = ""


HANDLERS: dict[str, Handler] = {}


def register(kind: str, fn, *, resumable: bool, pausable: bool, note: str = "") -> None:
    HANDLERS[kind] = Handler(fn, resumable, pausable, note)


def _load_handlers() -> None:
    if not HANDLERS:
        from app.modules.neurotraining import job_handlers  # noqa: F401  (registra sus tipos)


def _now() -> datetime:
    return datetime.now(UTC)


def _log(job: Job, msg: str) -> None:
    job.log = ([*(job.log or []), {"t": _now().isoformat(timespec="seconds"), "m": msg}])[-LOG_MAX:]


class Context:
    """Lo que ve el manejador: progreso persistente y puntos de control para pausa/cancelación."""

    def __init__(self, db: Session, job: Job):
        self.db, self.job, self._last = db, job, 0.0

    def progress(self, fraction: float, detail: str = "") -> None:
        self.job.progress = round(min(max(fraction, 0.0), 1.0), 4)
        if detail:
            self.job.detail = detail
        jobs.set_progress(fraction, detail)
        if time.time() - self._last > 1.0 or fraction >= 1.0:   # no escribir la BD en cada iteración
            self._last = time.time()
            self.db.commit()

    def log(self, msg: str) -> None:
        _log(self.job, msg)
        self.db.commit()

    def check(self) -> None:
        """Llamar entre pasos: lanza Paused o jobs.Cancelled si el usuario lo pidió."""
        self.db.refresh(self.job, attribute_names=["requested"])
        if self.job.requested == "cancel":
            raise jobs.Cancelled("Trabajo cancelado por el usuario.")
        if self.job.requested == "pause":
            raise Paused()


# ───────────── API de la cola ─────────────
def submit(db: Session, kind: str, *, config: dict, input: dict | None = None, priority: int = 5,
           dedup_key: str | None = None, user_id: str | None = None) -> tuple[Job, bool]:
    """Encola un trabajo. Devuelve (trabajo, creado); si ya hay uno activo con la misma dedup_key, devuelve ese."""
    _load_handlers()
    if kind not in HANDLERS:
        raise JobError(f"Tipo de trabajo desconocido: «{kind}».")
    if dedup_key:
        existing = db.scalars(select(Job).where(Job.dedup_key == dedup_key, Job.status.in_(ACTIVE_STATES))).first()
        if existing:
            if existing.status in ("paused", "resumable"):
                existing.status, existing.requested = "queued", None
                _log(existing, "reanudado al volver a solicitarlo")
                db.commit()
            ensure_worker()
            return existing, False
    job = Job(kind=kind, status="queued", priority=int(priority), dedup_key=dedup_key, config=config,
              input=input or {}, created_by=user_id, log=[], resources={}, detail="")
    _log(job, "en cola")
    db.add(job)
    db.commit()
    ensure_worker()
    return job, True


def act(db: Session, job: Job, action: str) -> Job:
    _load_handlers()
    h = HANDLERS.get(job.kind)
    if action == "cancelar":
        if job.status in ("queued", "paused", "resumable", "interrupted"):
            job.status, job.finished_at = "cancelled", _now()
            _log(job, "cancelado")
        elif job.status in ("initializing", "running"):
            job.requested = "cancel"
            jobs.request_cancel()            # corta también los bucles largos que miran core.jobs
            _log(job, "cancelación solicitada")
        else:
            raise JobError(f"No se puede cancelar un trabajo «{job.status}».")
    elif action == "pausar":
        if job.status == "queued":
            job.status = "paused"
            _log(job, "pausado en cola")
        elif job.status in ("initializing", "running") and h and h.pausable:
            job.requested = "pause"
            _log(job, "pausa solicitada: se detiene al terminar el paso en curso")
        else:
            raise JobError("Este trabajo no admite pausa en su estado actual." if job.status == "running"
                           else f"No se puede pausar un trabajo «{job.status}».")
    elif action == "reanudar":
        if job.status in ("paused", "resumable") or (job.status == "interrupted" and h and h.resumable):
            job.status, job.requested = "queued", None
            _log(job, "reanudado")
        else:
            raise JobError(f"No se puede reanudar un trabajo «{job.status}».")
    else:
        raise JobError(f"Acción desconocida: «{action}».")
    db.commit()
    if job.status == "queued":
        ensure_worker()
    return job


def recover(db: Session) -> dict:
    """Tras un reinicio: los trabajos que quedaron a medias se reanudan (si su tipo lo admite) o se marcan."""
    _load_handlers()
    out = {"reanudados": 0, "interrumpidos": 0}
    if _WORKER.is_alive():
        return out
    for job in db.scalars(select(Job).where(Job.status.in_(("initializing", "running")))):
        h = HANDLERS.get(job.kind)
        if job.requested == "cancel":
            job.status, job.finished_at = "cancelled", _now()
            _log(job, "cancelado (el servidor se detuvo antes de terminar)")
        elif h and h.resumable:
            job.status, job.requested = "queued", None
            _log(job, f"servidor reiniciado: trabajo recuperado y en cola de nuevo. {h.note}".strip())
            out["reanudados"] += 1
        else:
            job.status, job.finished_at = "interrupted", _now()
            job.error = "El servidor se detuvo durante el trabajo y este tipo no se puede reanudar."
            _log(job, job.error)
            out["interrumpidos"] += 1
    db.commit()
    return out


# ───────────── Ejecución ─────────────
def _next(db: Session) -> Job | None:
    return db.scalars(select(Job).where(Job.status == "queued")
                      .order_by(Job.priority.desc(), Job.created_at)).first()


def run_one(db: Session, job: Job) -> None:
    _load_handlers()
    h = HANDLERS[job.kind]
    job.status, job.attempts, job.error = "initializing", job.attempts + 1, None
    job.started_at = job.started_at or _now()
    _log(job, f"iniciando (intento {job.attempts})")
    db.commit()
    ctx = Context(db, job)
    try:
        job.status = "running"
        db.commit()
        with jobs.resources() as res:
            result = h.fn(db, job, ctx)
        job.resources = res
        if not isinstance(result, dict) or not result:
            raise JobError("El trabajo terminó sin un resultado verificable.")
        job.status, job.result, job.progress, job.finished_at = "completed", result, 1.0, _now()
        _log(job, "completado")
    except Paused:
        job.status, job.requested = "paused", None
        _log(job, "pausado")
    except jobs.Cancelled:
        job.status, job.requested, job.finished_at = "cancelled", None, _now()
        _log(job, "cancelado")
    except jobs.Busy:
        job.status = "queued"          # otro proceso pesado (fuera de la cola) ocupa el equipo: se reintenta
        job.attempts -= 1
        _log(job, "equipo ocupado por otro proceso; se reintenta")
        db.commit()
        time.sleep(5)
        return
    except Exception as exc:  # noqa: BLE001 - el error queda registrado en el trabajo
        db.rollback()
        db.refresh(job)
        job.status, job.error, job.finished_at = "failed", str(exc)[:1000], _now()
        _log(job, f"error: {str(exc)[:300]}")
    db.commit()


def run_pending(max_jobs: int | None = None) -> int:
    """Ejecuta la cola en este hilo hasta vaciarla (o max_jobs). Lo usa el trabajador y las pruebas."""
    n = 0
    with SessionLocal() as db:
        while max_jobs is None or n < max_jobs:
            job = _next(db)
            if job is None:
                break
            run_one(db, job)
            n += 1
    return n


def _worker_loop() -> None:
    while True:
        try:
            if run_pending() == 0:
                return
        except Exception:  # noqa: BLE001 - el trabajador no debe morir en silencio
            log.exception("Fallo del trabajador de la cola")
            time.sleep(2)


_WORKER = threading.Thread()
_WLOCK = threading.Lock()


def ensure_worker() -> None:
    """Un único hilo trabajador por proceso. NEURO_JOBS_WORKER=0 lo desactiva (pruebas deterministas)."""
    global _WORKER
    if os.environ.get("NEURO_JOBS_WORKER", "1") == "0":
        return
    with _WLOCK:
        if not _WORKER.is_alive():
            _WORKER = threading.Thread(target=_worker_loop, name="neuro-jobs", daemon=True)
            _WORKER.start()


def worker_alive() -> bool:
    return _WORKER.is_alive()


def startup() -> dict:
    """Al arrancar el servidor: recuperar y retomar la cola."""
    with SessionLocal() as db:
        out = recover(db)
        pending = db.scalars(select(Job.id).where(Job.status == "queued")).first()
    if pending:
        ensure_worker()
    if out["reanudados"] or out["interrumpidos"]:
        log.info("Job Manager: %s", out)
    return out


def public(job: Job) -> dict:
    h = HANDLERS.get(job.kind)
    return {"id": job.id, "tipo": job.kind, "estado": job.status, "prioridad": job.priority,
            "progreso": job.progress, "detalle": job.detail, "configuracion": job.config, "entrada": job.input,
            "resultado": job.result, "error": job.error, "registro": job.log, "recursos": job.resources,
            "intentos": job.attempts, "solicitado": job.requested,
            "reanudable": bool(h and h.resumable), "pausable": bool(h and h.pausable),
            "creado": job.created_at.isoformat() if job.created_at else None,
            "inicio": job.started_at.isoformat() if job.started_at else None,
            "fin": job.finished_at.isoformat() if job.finished_at else None}
