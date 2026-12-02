"""NEURO LAB: espacio integrado de analítica e investigación (Modo Analítica e Investigación).

No duplica módulos: agrega el estado REAL de NEURODATA, entrenamiento, validación, modelos, ejecuciones,
notebooks, Voice Notes y recursos. Todas las rutas de datos exigen rol autorizado + modo activo (servidor).
"""
from __future__ import annotations

import hashlib
import shutil
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import hardware, jobmanager, jobs, research
from app.core.audit import audit
from app.core.config import PROJECT_ROOT
from app.core.security import get_current_user, require_role
from app.database.session import get_db
from app.models import AIModel, DataRecord, Run, User
from app.models.settings import UserSetting
from app.models.validation import Experiment
from app.models.voice import VoiceNote

router = APIRouter(prefix="/api/lab", tags=["NEURO LAB"])
NOTEBOOKS_DIR = PROJECT_ROOT / "notebooks"


class ModeIn(BaseModel):
    research_mode: bool


# ───────────── Activación del modo ─────────────
@router.get("/settings")
def my_settings(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    return {"research_mode": research.is_enabled(db, user), "puede_activar": research.can_research(user),
            "roles_autorizados": list(research.RESEARCH_ROLES)}


@router.post("/settings")
def set_my_settings(body: ModeIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    try:
        research.set_mode(db, user, body.research_mode, by=user)
    except PermissionError as exc:
        audit(db, "modo_investigacion", user_id=user.id, target_type="user", target_id=user.id, success=False,
              details={"solicitado": body.research_mode, "motivo": "rol"})
        raise HTTPException(403, str(exc)) from exc
    audit(db, "modo_investigacion", user_id=user.id, target_type="user", target_id=user.id, commit=False,
          details={"activo": body.research_mode})
    db.commit()
    return my_settings(user, db)


@router.get("/settings/users")
def users_settings(_: User = Depends(require_role("admin")), db: Session = Depends(get_db)) -> list[dict]:
    """Administración: estado del modo para cada usuario."""
    users = db.scalars(select(User).order_by(User.username)).all()
    st = {s.user_id: s for s in db.scalars(select(UserSetting))}
    return [{"id": u.id, "username": u.username, "role_key": u.role_key, "is_active": u.is_active,
             "puede_activar": research.can_research(u),
             "research_mode": bool(st.get(u.id) and st[u.id].research_mode and research.can_research(u)),
             "actualizado": st[u.id].updated_at if u.id in st else None} for u in users]


@router.post("/settings/users/{user_id}")
def set_user_settings(user_id: str, body: ModeIn, admin: User = Depends(require_role("admin")),
                      db: Session = Depends(get_db)) -> dict:
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(404, "Usuario no encontrado.")
    try:
        research.set_mode(db, target, body.research_mode, by=admin)
    except PermissionError as exc:
        raise HTTPException(422, str(exc)) from exc
    audit(db, "modo_investigacion_admin", user_id=admin.id, target_type="user", target_id=target.id, commit=False,
          details={"activo": body.research_mode})
    db.commit()
    return {"id": target.id, "research_mode": body.research_mode}


# ───────────── Vistas de NEURO LAB (requieren el modo) ─────────────
def _dur(r: Run) -> float | None:
    return round((r.finished_at - r.started_at).total_seconds(), 1) if r.finished_at and r.started_at else None


@router.get("/overview")
def overview(user: User = Depends(research.require_research), db: Session = Depends(get_db)) -> dict:
    from app.modules.validation import engine as sve

    data = db.execute(select(DataRecord.is_simulated, func.count()).group_by(DataRecord.is_simulated)).all()
    by_sim = {bool(k): n for k, n in data}
    runs_by_status = dict(db.execute(select(Run.status, func.count()).group_by(Run.status)).all())
    models = dict(db.execute(select(AIModel.status, func.count()).group_by(AIModel.status)).all())
    exps = [sve.state(db, e) for e in db.scalars(select(Experiment))]
    recent = db.scalars(select(Run).order_by(Run.started_at.desc()).limit(10)).all()
    errors = db.scalars(select(Run).where(Run.status == "error").order_by(Run.started_at.desc()).limit(5)).all()
    notes = db.scalar(select(func.count()).select_from(VoiceNote).where(VoiceNote.user_id == user.id)) or 0
    return {
        "datasets": {"total": sum(by_sim.values()), "reales": by_sim.get(False, 0), "simulados": by_sim.get(True, 0)},
        "ejecuciones": {"por_estado": runs_by_status, "total": sum(runs_by_status.values())},
        "trabajo_en_curso": jobs.current(),
        "cola": {"pendientes": 0, "nota": "Un trabajo pesado a la vez (core.jobs). La cola de campañas llega con el Experiment Manager."},
        "modelos": {"por_estado": models, "total": sum(models.values()), "validados": models.get("validado", 0)},
        "validacion": {"experimentos": len(exps), "por_estado": {s: exps.count(s) for s in set(exps)}},
        "voice_notes_propias": notes,
        "recientes": [{"id": r.id, "tipo": r.run_type, "modulo": r.module_key, "estado": r.status,
                       "inicio": r.started_at, "duracion_s": _dur(r)} for r in recent],
        "errores": [{"id": r.id, "tipo": r.run_type, "modulo": r.module_key, "inicio": r.started_at,
                     "detalle": str((r.result_summary or {}).get("error", ""))[:300]} for r in errors],
    }


@router.get("/models")
def model_registry(_: User = Depends(research.require_research), db: Session = Depends(get_db)) -> list[dict]:
    rows = db.scalars(select(AIModel).order_by(AIModel.created_at.desc())).all()
    return [{"id": m.id, "nombre": m.name, "modulo": m.module_key, "algoritmo": m.algorithm, "version": m.version,
             "estado": m.status, "tarea": m.task, "objetivo": m.target, "metricas": m.metrics,
             "entrenado_con_simulados": m.trained_with_simulated, "sha256": m.artifact_sha256,
             "entrenado": m.trained_at, "evidencia_validacion": m.validation_evidence, "creado": m.created_at} for m in rows]


@router.get("/runs")
def run_history(limit: int = 100, module: str | None = None, _: User = Depends(research.require_research),
                db: Session = Depends(get_db)) -> list[dict]:
    stmt = select(Run).order_by(Run.started_at.desc()).limit(max(1, min(limit, 500)))
    if module:
        stmt = stmt.where(Run.module_key == module)
    return [{"id": r.id, "tipo": r.run_type, "modulo": r.module_key, "estado": r.status, "inicio": r.started_at,
             "fin": r.finished_at, "duracion_s": _dur(r), "parametros": r.parameters,
             "recursos": (r.result_summary or {}).get("recursos")} for r in db.scalars(stmt)]


@router.get("/notebooks")
def notebooks(_: User = Depends(research.require_research)) -> dict:
    """Registro de notebooks del proyecto (solo lectura: no se ejecutan desde la web)."""
    items = []
    if NOTEBOOKS_DIR.is_dir():
        for p in sorted(NOTEBOOKS_DIR.glob("*.ipynb")):
            raw = p.read_bytes()
            items.append({"nombre": p.name, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
                          "modificado": datetime.fromtimestamp(p.stat().st_mtime, UTC)})
    return {"carpeta": "notebooks/", "items": items,
            "nota": "Los notebooks son laboratorio experimental: se ejecutan en Jupyter, no desde la plataforma."}


@router.get("/hardware")
def hardware_manager(_: User = Depends(research.require_research)) -> dict:
    disk = shutil.disk_usage(PROJECT_ROOT)
    return {**hardware.snapshot(), "disco_total_gb": round(disk.total / hardware.GB, 1),
            "disco_libre_gb": round(disk.free / hardware.GB, 1), "trabajo_en_curso": jobs.current(),
            "gpu": None, "nota_gpu": "No se asume GPU: los cálculos usan CPU (NumPy/scikit-learn)."}


# ───────────── Experiment Manager (NEURO AUTOEXPERIMENT ENGINE) ─────────────
@router.get("/algorithms")
def algorithms(_: User = Depends(research.require_research)) -> dict:
    """Algoritmos realmente disponibles en este equipo (la red profunda exige PyTorch instalado)."""
    from app.modules.neurotraining import deepnet, trainer
    return {"algoritmos": {t: list(a) for t, a in trainer.ALGORITHMS.items()}, "pytorch": deepnet.HAS_TORCH}


class CampaignIn(BaseModel):
    dominio: str | None = None
    nombre: str
    dataset_id: str
    tarea: str
    objetivo: str
    variables: list[str]
    algoritmos: list[str]
    divisiones: list[str] = ["aleatorio"]
    n_semillas: int = 3
    ablacion: bool = False
    parametros: dict[str, dict] = {}   # {algoritmo_de_red: {parametro: valor}}; se valida al crear


class CampaignAction(BaseModel):
    accion: str  # iniciar, pausar, reanudar, cancelar


def _campaign(db: Session, cid: str):
    from app.models.campaign import ExperimentCampaign
    c = db.get(ExperimentCampaign, cid)
    if c is None:
        raise HTTPException(404, "Campaña no encontrada.")
    return c


@router.get("/campaigns")
def campaigns(_: User = Depends(research.require_research), db: Session = Depends(get_db)) -> list[dict]:
    from app.models.campaign import ExperimentCampaign
    from app.modules.neurotraining import campaigns as cmp
    cmp.recover(db)
    return [cmp.public(c) for c in db.scalars(select(ExperimentCampaign).order_by(ExperimentCampaign.created_at.desc()))]


@router.post("/campaigns", status_code=201)
def create_campaign(body: CampaignIn, user: User = Depends(research.require_research), db: Session = Depends(get_db)) -> dict:
    from app.modules.neurotraining import campaigns as cmp
    if not 1 <= body.n_semillas <= 50:
        raise HTTPException(422, "El número de semillas debe estar entre 1 y 50.")
    try:
        c = cmp.create(db, user, name=body.nombre, dataset_id=body.dataset_id, task=body.tarea, target=body.objetivo,
                       features=body.variables, space={"algorithms": body.algoritmos, "splits": body.divisiones,
                                                       "n_seeds": body.n_semillas, "ablation": body.ablacion,
                                                       "domain": body.dominio, "params": body.parametros})
    except (cmp.CampaignError, ValueError) as exc:
        raise HTTPException(422, str(exc)) from exc
    audit(db, "campana_crear", user_id=user.id, target_type="campaign", target_id=c.id, details={"experimentos": len(c.plan)})
    return cmp.public(c)


@router.get("/campaigns/{cid}")
def campaign_detail(cid: str, _: User = Depends(research.require_research), db: Session = Depends(get_db)) -> dict:
    from app.modules.neurotraining import campaigns as cmp
    c = _campaign(db, cid)
    return {**cmp.public(c), "plan_muestra": c.plan[:20], "comparacion": cmp.compare(db, c), "trabajo": jobs.current()}


@router.post("/campaigns/{cid}/action")
def campaign_action(cid: str, body: CampaignAction, user: User = Depends(research.require_research),
                    db: Session = Depends(get_db)) -> dict:
    from app.modules.neurotraining import campaigns as cmp
    if body.accion not in ("iniciar", "pausar", "reanudar", "cancelar"):
        raise HTTPException(422, "Acción desconocida.")
    c = _campaign(db, cid)
    try:
        cmp.set_status(db, c, body.accion)
    except cmp.CampaignError as exc:
        raise HTTPException(409, str(exc)) from exc
    audit(db, f"campana_{body.accion}", user_id=user.id, target_type="campaign", target_id=c.id,
          details={"siguiente": c.next_index, "total": len(c.plan)})
    out = cmp.public(c)
    if c.status == "en_cola":     # la ejecuta el Job Manager del backend: sigue aunque se cierre el navegador
        job, _ = jobmanager.submit(db, "campaña", config={"campaign_id": c.id}, dedup_key=f"campaña:{c.id}",
                                   user_id=user.id)
        out["trabajo_id"] = job.id
    return out


# ───────────── Training Core por dominio y Dataset Lab ─────────────
@router.get("/domains")
def domains(_: User = Depends(research.require_research)) -> list[dict]:
    from app.modules.neurotraining import domains as dm
    return dm.public()


@router.get("/datasets")
def dataset_registry(_: User = Depends(research.require_research), db: Session = Depends(get_db)) -> dict:
    """Registro de datasets con procedencia, licencia, SHA-256, calidad y separación real/simulado."""
    from app.models import Source
    srcs = {s.id: s for s in db.scalars(select(Source))}
    rows = db.scalars(select(DataRecord).order_by(DataRecord.received_at.desc()).limit(500)).all()
    return {
        "datasets": [{"id": r.id, "titulo": r.title, "tipo": r.data_type, "simulado": r.is_simulated,
                      "validacion": r.validation_status, "calidad": r.quality, "sha256": r.sha256, "bytes": r.file_size,
                      "recibido": r.received_at, "observado": r.observed_at, "fuente_id": r.source_id,
                      "fuente": srcs[r.source_id].name if r.source_id in srcs else None} for r in rows],
        "fuentes": [{"id": s.id, "nombre": s.name, "tipo": s.kind, "licencia": s.license, "terminos_revisados": s.terms_reviewed,
                     "url": s.url, "notas": s.notes} for s in srcs.values()],
    }


class LicenseIn(BaseModel):
    licencia: str
    terminos_revisados: bool
    notas: str = ""


@router.post("/sources/{source_id}/license")
def review_license(source_id: str, body: LicenseIn, admin: User = Depends(require_role("admin")),
                   db: Session = Depends(get_db)) -> dict:
    """Revisión de licencia de una fuente (solo administrador; auditada). Habilita o bloquea usos como subir a Storage."""
    from app.models import Source
    s = db.get(Source, source_id)
    if s is None:
        raise HTTPException(404, "Fuente no encontrada.")
    if not body.licencia.strip() or len(body.licencia) > 128:
        raise HTTPException(422, "Indique la licencia (máx. 128 caracteres).")
    before = {"licencia": s.license, "revisada": s.terms_reviewed}
    s.license, s.terms_reviewed = body.licencia.strip(), body.terminos_revisados
    if body.notas.strip():
        s.notes = (s.notes + "\n" if s.notes else "") + body.notas.strip()[:1000]
    audit(db, "licencia_revisar", user_id=admin.id, target_type="source", target_id=s.id, commit=False,
          details={"antes": before, "despues": {"licencia": s.license, "revisada": s.terms_reviewed}})
    db.commit()
    return {"id": s.id, "licencia": s.license, "terminos_revisados": s.terms_reviewed}
