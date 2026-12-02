"""Job Manager: el navegador crea trabajos, consulta su estado y pide acciones; la ejecución vive en el backend."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.neurotraining import TrainIn
from app.core import jobmanager, jobs
from app.core.audit import audit
from app.core.security import get_current_user, require_role
from app.database.session import get_db
from app.models import AIModel, User
from app.models.job import Job

router = APIRouter(prefix="/api/jobs", tags=["Job Manager"])


class ActionIn(BaseModel):
    accion: Literal["pausar", "reanudar", "cancelar"]


def _get(db: Session, job_id: str) -> Job:
    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(404, "Trabajo no encontrado.")
    return job


@router.get("/estado")
def status(_: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    """Resumen para el dashboard: conteo por estado, trabajo en curso y si el trabajador está vivo."""
    counts = dict(db.execute(select(Job.status, func.count()).group_by(Job.status)).all())
    running = db.scalars(select(Job).where(Job.status.in_(("initializing", "running")))).all()
    return {"por_estado": counts, "en_cola": counts.get("queued", 0),
            "activos": [jobmanager.public(j) | {"registro": j.log[-5:]} for j in running],
            "trabajador_activo": jobmanager.worker_alive(), "proceso_actual": jobs.current()}


@router.get("")
def list_jobs(limit: int = 50, kind: str | None = None, _: User = Depends(get_current_user),
              db: Session = Depends(get_db)) -> list[dict]:
    q = select(Job).order_by(Job.created_at.desc()).limit(min(max(limit, 1), 200))
    if kind:
        q = q.where(Job.kind == kind)
    return [jobmanager.public(j) for j in db.scalars(q)]


@router.get("/{job_id}")
def get_job(job_id: str, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    return jobmanager.public(_get(db, job_id))


@router.post("/{job_id}/accion")
def action(job_id: str, body: ActionIn, user: User = Depends(require_role("analista")),
           db: Session = Depends(get_db)) -> dict:
    job = _get(db, job_id)
    try:
        jobmanager.act(db, job, body.accion)
    except jobmanager.JobError as exc:
        raise HTTPException(409, str(exc)) from exc
    audit(db, f"trabajo_{body.accion}", user_id=user.id, target_type="job", target_id=job.id, details={"tipo": job.kind})
    return jobmanager.public(job)


@router.post("/entrenamiento/{model_id}", status_code=202)
def submit_training(model_id: str, body: TrainIn, user: User = Depends(require_role("analista")),
                    db: Session = Depends(get_db)) -> dict:
    """Encola un entrenamiento: responde enseguida y el backend lo ejecuta aunque se cierre la página."""
    model = db.get(AIModel, model_id)
    if model is None:
        raise HTTPException(404, "Modelo no encontrado.")
    if model.status not in ("planificado", "entrenado"):
        raise HTTPException(409, f"No se puede entrenar un modelo en estado «{model.status}».")
    cfg = {"model_id": model.id, "dataset_id": body.dataset_record_id, "task": body.task, "target": body.target,
           "features": body.features, "algorithm": body.algorithm, "seed": body.seed, "split": body.split,
           "blocks": body.blocks, "params": body.parametros}
    job, created = jobmanager.submit(db, "entrenamiento", config=cfg, dedup_key=f"entrenamiento:{model.id}",
                                     user_id=user.id)
    if created:
        audit(db, "trabajo_crear", user_id=user.id, target_type="job", target_id=job.id, details={"tipo": job.kind})
    return jobmanager.public(job) | {"nuevo": created}
