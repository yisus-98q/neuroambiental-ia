"""Tipos de trabajo del Job Manager para NEURO TRAINING CORE (reutilizan el entrenamiento y las campañas existentes)."""
from __future__ import annotations

from sqlalchemy import select

from app.core import jobmanager
from app.models import AIModel, Run, User
from app.models.campaign import ExperimentCampaign
from app.modules.neurotraining import campaigns, service


def _training(db, job, ctx) -> dict:
    c = job.config
    model = db.get(AIModel, c["model_id"]) if c.get("model_id") else None
    user = db.get(User, job.created_by) if job.created_by else None
    if model is None or user is None:
        raise jobmanager.JobError("El modelo o el usuario del trabajo ya no existen.")
    ctx.progress(0.05, f"Entrenando {c['algorithm']} sobre «{c['target']}»")
    service.train_model(db, user, model, dataset_id=c["dataset_id"], task=c["task"], target=c["target"],
                        features=c["features"], algorithm=c["algorithm"], seed=c.get("seed", 42),
                        split=c.get("split", "aleatorio"), blocks=c.get("blocks", 4), params=c.get("params"))
    db.refresh(model)
    run = db.scalars(select(Run).where(Run.model_id == model.id, Run.run_type == "entrenamiento")
                     .order_by(Run.started_at.desc())).first()
    if run is None or run.status != "ok":
        raise jobmanager.JobError("El entrenamiento no dejó una ejecución correcta registrada.")
    return {"model_id": model.id, "estado_modelo": model.status, "run_id": run.id,
            "metricas": (run.result_summary or {}).get("metrics", {})}


def _campaign(db, job, ctx) -> dict:
    cid = job.config["campaign_id"]
    c = db.get(ExperimentCampaign, cid)
    if c is None:
        raise jobmanager.JobError("La campaña ya no existe.")
    campaigns.close_orphans(db, cid)
    if c.status in ("pausada", "borrador"):
        c.status = "en_cola"
        db.commit()
    total = len(c.plan)
    while True:
        db.refresh(c)
        ctx.progress(c.next_index / max(1, total), f"Experimento {min(c.next_index + 1, total)}/{total} · "
                                                   f"{c.done} correctos, {c.failed} con error")
        if c.status == "pausada":
            raise jobmanager.Paused()
        if c.status == "cancelada":
            raise jobmanager.jobs.Cancelled("Campaña cancelada.")
        if c.status == "completada" or c.next_index >= total:
            break
        try:
            ctx.check()
        except jobmanager.Paused:
            c.status = "pausada"         # el punto de control es next_index: reanudar sigue desde ahí
            db.commit()
            raise
        except jobmanager.jobs.Cancelled:
            campaigns.set_status(db, c, "cancelar")
            raise
        campaigns.run_campaign(cid, max_steps=1)
    return {"campaign_id": cid, "experimentos": total, "correctos": c.done, "con_error": c.failed}


jobmanager.register("entrenamiento", _training, resumable=True, pausable=False,
                    note="El entrenamiento se repite desde el principio con la misma semilla y división.")
jobmanager.register("campaña", _campaign, resumable=True, pausable=True,
                    note="La campaña sigue desde su punto de control (next_index); no repite experimentos terminados.")
