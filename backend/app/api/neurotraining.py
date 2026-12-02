from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import jobs
from app.core.audit import audit
from app.core.security import get_current_user, require_role
from app.database.session import get_db
from app.models import AIModel, Prediction, Run, User
from app.core.lazy import lazy

# Carga diferida: scikit-learn/scipy solo se importan al entrenar o predecir.
service = lazy("app.modules.neurotraining.service")
trainer = lazy("app.modules.neurotraining.trainer")
MAX_FEATURES = 30  # igual que trainer.MAX_FEATURES (el servicio lo vuelve a validar)
from app.neurocore.registry import registry
from app.schemas import AIModelIn, AIModelOut

router = APIRouter(prefix="/api/neurotraining", tags=["NEUROTRAINING"])


class TrainIn(BaseModel):
    dataset_record_id: str = Field(min_length=32, max_length=32)
    task: Literal["clasificacion", "regresion"]
    target: str = Field(min_length=1, max_length=128)
    features: list[str] = Field(min_length=1, max_length=MAX_FEATURES)
    algorithm: Literal["random_forest", "regresion_logistica", "ridge", "hist_gradient_boosting", "mlp",
                       "red_profunda"]
    parametros: dict = Field(default_factory=dict)   # solo redes (mlp, red_profunda); se validan con rangos
    seed: int = Field(default=42, ge=0, le=1_000_000)
    split: Literal["aleatorio", "espacial"] = "aleatorio"
    blocks: int = Field(default=4, ge=2, le=10)


class ValidateIn(BaseModel):
    evidence: str = Field(min_length=1, max_length=5000)
    # La versión y la huella que el administrador revisó: si el modelo cambió, se rechaza.
    version: str = Field(min_length=1, max_length=32)
    artifact_sha256: str = Field(min_length=64, max_length=64)


class PredictIn(BaseModel):
    dataset_record_id: str = Field(min_length=32, max_length=32)


def _get(db: Session, model_id: str) -> AIModel:
    m = db.get(AIModel, model_id)
    if m is None:
        raise HTTPException(404, "Modelo no encontrado.")
    return m


def _handle(fn):
    try:
        return fn()
    except jobs.Busy as exc:
        raise HTTPException(409, str(exc)) from exc
    except (trainer.TrainingError, service.ModelStateError) as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/models", response_model=list[AIModelOut])
def list_models(_: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[AIModel]:
    return list(db.scalars(select(AIModel).order_by(AIModel.created_at.desc())))


@router.get("/models/{model_id}", response_model=AIModelOut)
def get_model(model_id: str, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> AIModel:
    return _get(db, model_id)


@router.post("/models", response_model=AIModelOut, status_code=201)
def register_model(body: AIModelIn, user: User = Depends(require_role("analista")),
                   db: Session = Depends(get_db)) -> AIModel:
    if registry.get(body.module_key) is None:
        raise HTTPException(422, f"Módulo desconocido: {body.module_key}")
    # Un modelo nuevo SIEMPRE nace como 'planificado'. Solo el entrenamiento real lo cambia.
    model = AIModel(**body.model_dump(), status="planificado")
    db.add(model)
    db.flush()
    audit(db, "registrar_modelo", user_id=user.id, target_type="ai_model", target_id=model.id, commit=False)
    db.commit()
    return model


@router.post("/models/{model_id}/train", response_model=AIModelOut)
def train(model_id: str, body: TrainIn, user: User = Depends(require_role("analista")),
          db: Session = Depends(get_db)) -> AIModel:
    model = _get(db, model_id)
    return _handle(lambda: service.train_model(db, user, model, dataset_id=body.dataset_record_id, task=body.task,
                                               target=body.target, features=body.features,
                                               algorithm=body.algorithm, seed=body.seed, split=body.split,
                                               blocks=body.blocks, params=body.parametros))


@router.post("/models/{model_id}/validate", response_model=AIModelOut)
def validate(model_id: str, body: ValidateIn, admin: User = Depends(require_role("admin")),
             db: Session = Depends(get_db)) -> AIModel:
    model = _get(db, model_id)
    return _handle(lambda: service.validate_model(db, admin, model, body.evidence, version=body.version,
                                                  artifact_sha256=body.artifact_sha256))


@router.post("/models/{model_id}/retire", response_model=AIModelOut)
def retire(model_id: str, admin: User = Depends(require_role("admin")), db: Session = Depends(get_db)) -> AIModel:
    model = _get(db, model_id)
    return _handle(lambda: service.retire_model(db, admin, model))


@router.post("/models/{model_id}/predict")
def predict(model_id: str, body: PredictIn, user: User = Depends(require_role("analista")),
            db: Session = Depends(get_db)) -> dict:
    model = _get(db, model_id)
    return _handle(lambda: service.predict(db, user, model, body.dataset_record_id))


@router.get("/predictions")
def predictions(_: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[dict]:
    rows = db.scalars(select(Prediction).order_by(Prediction.created_at.desc()).limit(50))
    return [{"id": p.id, "model_id": p.model_id, "target": p.target, "created_at": p.created_at,
             "is_validated": p.is_validated, "uncertainty": p.uncertainty,
             "summary": p.value.get("summary"), "n": p.value.get("n")} for p in rows]


@router.get("/runs")
def list_runs(_: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[dict]:
    rows = db.scalars(select(Run).order_by(Run.started_at.desc()).limit(100))
    return [{"id": r.id, "run_type": r.run_type, "module_key": r.module_key, "status": r.status,
             "started_at": r.started_at, "finished_at": r.finished_at, "result_summary": r.result_summary}
            for r in rows]



@router.post("/models/{model_id}/reproduce")
def reproduce(model_id: str, user: User = Depends(require_role("analista")), db: Session = Depends(get_db)) -> dict:
    """Reentrena en memoria con la misma semilla y datos y compara las métricas (no guarda nada)."""
    return _handle(lambda: service.reproduce(db, user, _get(db, model_id)))


@router.get("/models/{model_id}/export")
def export_model(model_id: str, _: User = Depends(require_role("analista")), db: Session = Depends(get_db)):
    """ZIP con el artefacto .joblib y su ficha (model_card.json) para llevarlo a otro equipo."""
    import io
    import json
    import zipfile

    from fastapi.responses import Response

    from app.core.config import settings
    model = _get(db, model_id)
    if not model.artifact_path or not model.artifact_sha256:
        raise HTTPException(422, "El modelo no tiene artefacto entrenado.")
    path = settings.uploads_dir / model.artifact_path
    if not path.is_file() or trainer.sha256_file(path) != model.artifact_sha256:
        raise HTTPException(422, "El artefacto no existe o fue modificado (SHA-256 distinto).")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(path, arcname=f"{model.id}_v{model.version}.joblib")
        z.writestr("model_card.json", json.dumps(service.model_card(model), ensure_ascii=False, indent=2, default=str))
    return Response(buf.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="modelo_{model.id}_v{model.version}.zip"'})
