"""Ciclo de vida honesto de un modelo: planificado → entrenado → validado (o retirado)."""
from __future__ import annotations

from collections import Counter
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import jobs
from app.core.audit import audit
from app.core.config import settings
from app.models import AIModel, DataRecord, Prediction, Run, User
from app.models.common import utcnow
from app.modules.neurotraining import trainer
from app.neurodata.service import absolute_path

MIN_EVIDENCE_CHARS = 40
NOT_VALIDATED = ("Modelo NO validado: sus resultados son experimentales y no deben usarse para decisiones "
                 "sin revisión experta.")


class ModelStateError(ValueError):
    pass


def _csv_record(db: Session, record_id: str) -> DataRecord:
    rec = db.get(DataRecord, record_id)
    if rec is None or rec.data_type != "csv" or rec.validation_status != "valido" or not rec.file_path:
        raise ModelStateError("El conjunto de datos debe ser un CSV válido registrado en NEURODATA.")
    return rec


def _artifact_path(model: AIModel) -> tuple[Path, str]:
    rel = Path("models") / model.id / f"v{model.version}.joblib"
    return settings.uploads_dir / rel, rel.as_posix()


def _bump(version: str) -> str:
    try:
        major, minor, patch = (int(x) for x in version.split("."))
    except ValueError:
        return "1.0.0"
    return f"{major + 1}.0.0" if (major, minor, patch) == (0, 0, 0) else f"{major}.{minor + 1}.0"


def train_model(db: Session, user: User, model: AIModel, *, dataset_id: str, task: str, target: str,
                features: list[str], algorithm: str, seed: int = 42, split: str = "aleatorio",
                blocks: int = 4, params: dict | None = None) -> AIModel:
    if model.status not in ("planificado", "entrenado"):
        raise ModelStateError(f"No se puede entrenar un modelo en estado «{model.status}».")
    dataset = _csv_record(db, dataset_id)
    with jobs.exclusive():
        # Con el candado tomado, cualquier entrenamiento «en_proceso» quedó huérfano (servidor detenido).
        for stale in db.scalars(select(Run).where(Run.run_type == "entrenamiento", Run.status == "en_proceso")):
            stale.status, stale.finished_at = "error", utcnow()
            stale.result_summary = {"error": "Interrumpido: el servidor se detuvo durante el entrenamiento."}
        run = Run(run_type="entrenamiento", module_key=model.module_key, model_id=model.id, status="en_proceso",
                  parameters={"dataset": dataset_id, "task": task, "target": target, "features": features,
                              "algorithm": algorithm, "trained_by": user.id, "seed": seed, "split": split,
                              "blocks": blocks, "dataset_sha256": dataset.sha256, "params": params or {}})
        db.add(run)
        db.commit()
        try:
            ds = trainer.load_dataset(absolute_path(dataset).read_bytes(), target=target, features=features, task=task)
            fitted, metrics = trainer.train(ds, task=task, algorithm=algorithm, seed=seed, split=split,
                                            blocks=blocks, params=params)
            metrics["dataset_sha256"] = dataset.sha256
            model.version = _bump(model.version)
            path, rel = _artifact_path(model)
            sha = trainer.save_artifact(fitted, path)
            del fitted
            if ds.classes:
                metrics["classes"] = ds.classes
            model.task, model.target, model.features, model.algorithm = task, target, features, algorithm
            model.dataset_record_id, model.trained_with_simulated = dataset.id, dataset.is_simulated
            model.artifact_path, model.artifact_sha256, model.trained_at = rel, sha, utcnow()
            model.metrics, model.status = metrics, "entrenado"
            model.validation_evidence, model.validated_by = "", None
            run.status, run.finished_at, run.result_summary = "ok", utcnow(), {"version": model.version, **metrics}
            audit(db, "entrenar_modelo", user_id=user.id, target_type="ai_model", target_id=model.id,
                  details={"version": model.version, "simulado": dataset.is_simulated}, commit=False)
            db.commit()
            return model
        except Exception as exc:
            db.rollback()
            run = db.get(Run, run.id)
            run.status, run.finished_at, run.result_summary = "error", utcnow(), {"error": str(exc)[:500]}
            db.commit()
            raise


def _last_trainer(db: Session, model: AIModel) -> str | None:
    run = db.scalar(select(Run).where(Run.model_id == model.id, Run.run_type == "entrenamiento", Run.status == "ok")
                    .order_by(Run.started_at.desc()).limit(1))
    return (run.parameters or {}).get("trained_by") if run else None


def validate_model(db: Session, admin: User, model: AIModel, evidence: str, *, version: str, artifact_sha256: str) -> AIModel:
    if model.status != "entrenado":
        raise ModelStateError("Solo un modelo «entrenado» puede validarse.")
    # La aprobación queda atada a la versión exacta que el administrador revisó.
    if version != model.version or artifact_sha256 != model.artifact_sha256:
        raise ModelStateError("El modelo cambió (otra versión o artefacto) desde que lo revisó. Vuelva a revisarlo.")
    # Separación de funciones: quien entrenó no puede aprobar su propio modelo.
    if _last_trainer(db, model) == admin.id:
        raise ModelStateError("Quien entrenó el modelo no puede validarlo: debe hacerlo otro administrador.")
    if model.trained_with_simulated:
        raise ModelStateError("Un modelo entrenado con datos simulados nunca puede marcarse como validado.")
    m = model.metrics or {}
    if m.get("random_split_insufficient"):
        raise ModelStateError("El conjunto de datos es geoespacial y las métricas provienen de un corte aleatorio del "
                              "mismo CSV: no son evidencia suficiente. Hace falta una validación espacial con prueba "
                              "independiente: use el SCIENTIFIC VALIDATION ENGINE (/api/validation), que exige criterios previos, una región de prueba sellada y doble aprobación.")
    if model.task == "clasificacion" and m.get("accuracy", 0) <= m.get("baseline_majority", 1):
        raise ModelStateError("El modelo no supera la línea base (predecir siempre la clase mayoritaria): "
                              "no puede validarse.")
    if model.task == "regresion" and m.get("mae", float("inf")) >= m.get("baseline_mae_mean", 0):
        raise ModelStateError("El modelo no supera la línea base (predecir siempre la media): no puede validarse.")
    if len(evidence.strip()) < MIN_EVIDENCE_CHARS:
        raise ModelStateError(f"Describa la evidencia de validación (mín. {MIN_EVIDENCE_CHARS} caracteres): "
                              "datos independientes usados, métricas obtenidas y quién revisó.")
    model.status, model.validation_evidence, model.validated_by = "validado", evidence.strip(), admin.id
    audit(db, "validar_modelo", user_id=admin.id, target_type="ai_model", target_id=model.id, commit=False)
    db.commit()
    return model


def retire_model(db: Session, admin: User, model: AIModel) -> AIModel:
    if model.status == "retirado":
        raise ModelStateError("El modelo ya está retirado.")
    model.status = "retirado"
    audit(db, "retirar_modelo", user_id=admin.id, target_type="ai_model", target_id=model.id, commit=False)
    db.commit()
    return model


def predict(db: Session, user: User, model: AIModel, dataset_id: str) -> dict:
    if model.status not in ("entrenado", "validado") or not model.artifact_path or not model.artifact_sha256:
        raise ModelStateError("El modelo debe estar entrenado para predecir.")
    dataset = _csv_record(db, dataset_id)
    fitted = trainer.load_artifact(settings.uploads_dir / model.artifact_path, model.artifact_sha256,
                                   settings.uploads_dir)
    rows, skipped = trainer.predict_rows(fitted, absolute_path(dataset).read_bytes(), model.features, model.task)
    if model.task == "clasificacion":
        summary = {"counts": dict(Counter(str(r["prediction"]) for r in rows))}
    else:
        vals = [float(r["prediction"]) for r in rows]
        summary = {"mean": round(sum(vals) / len(vals), 4) if vals else None, "n": len(vals)}
    validated = model.status == "validado"
    uncertainty = ("Modelo validado; aun así las predicciones tienen error (ver métricas de prueba)."
                   if validated else NOT_VALIDATED)
    if model.trained_with_simulated:
        uncertainty += " Entrenado con datos SIMULADOS: solo sirve para probar el sistema."
    if dataset.is_simulated:
        uncertainty += " Los datos de ENTRADA son SIMULADOS: las predicciones no describen ningún lugar real."
    if model.task == "clasificacion":
        uncertainty += " La probabilidad mostrada es la del modelo y NO está calibrada."
    pred = Prediction(model_id=model.id, target=model.target or "", uncertainty=uncertainty, is_validated=validated,
                      value={"dataset": dataset_id, "n": len(rows), "skipped": skipped, "summary": summary,
                             "sample": rows[:100], "input_simulated": dataset.is_simulated})
    db.add(pred)
    db.flush()
    audit(db, "predecir", user_id=user.id, target_type="prediction", target_id=pred.id, commit=False)
    db.commit()
    return {"prediction_id": pred.id, "model_status": model.status, "n": len(rows), "skipped": skipped,
            "summary": summary, "rows": rows, "uncertainty": uncertainty, "is_validated": validated,
            "input_simulated": dataset.is_simulated, "model_trained_with_simulated": model.trained_with_simulated}


REPRO_KEYS = ("accuracy", "f1_macro", "roc_auc", "brier_score", "mae", "rmse", "r2")


def reproduce(db: Session, user: User, model: AIModel) -> dict:
    """Vuelve a entrenar EN MEMORIA con los mismos datos, semilla y parámetros, y compara las métricas.
    No guarda ni reemplaza el artefacto (no sobrescribe modelos)."""
    run = db.scalar(select(Run).where(Run.model_id == model.id, Run.run_type == "entrenamiento", Run.status == "ok")
                    .order_by(Run.started_at.desc()).limit(1))
    if run is None:
        raise ModelStateError("El modelo no tiene un entrenamiento registrado que reproducir.")
    p = run.parameters or {}
    dataset = _csv_record(db, p["dataset"])
    if p.get("dataset_sha256") and dataset.sha256 != p["dataset_sha256"]:
        raise ModelStateError("El dataset cambió desde el entrenamiento (SHA-256 distinto): no es reproducible.")
    with jobs.exclusive("reproduccion"):
        ds = trainer.load_dataset(absolute_path(dataset).read_bytes(), target=p["target"], features=p["features"],
                                  task=p["task"])
        _, metrics = trainer.train(ds, task=p["task"], algorithm=p["algorithm"], seed=p.get("seed", 42),
                                   split=p.get("split", "aleatorio"), blocks=p.get("blocks", 4),
                                   params=p.get("params"))
    orig = model.metrics or {}
    diffs = {k: {"original": orig.get(k), "reproducido": metrics.get(k)} for k in REPRO_KEYS
             if k in orig or k in metrics}
    same = all(v["original"] == v["reproducido"] for v in diffs.values())
    audit(db, "reproducir_modelo", user_id=user.id, target_type="ai_model", target_id=model.id,
          details={"reproducible": same}, commit=True)
    return {"model_id": model.id, "version": model.version, "reproducible": same, "metricas": diffs,
            "semilla": p.get("seed", 42), "division": p.get("split", "aleatorio")}


def model_card(model: AIModel) -> dict:
    """Ficha del modelo para exportarlo (p. ej. al equipo de 4 GB): qué es, con qué datos y qué tan fiable es."""
    m = model.metrics or {}
    return {"ficha_version": 1, "id": model.id, "nombre": model.name, "modulo": model.module_key,
            "version": model.version, "estado": model.status, "tarea": model.task, "objetivo": model.target,
            "variables": model.features, "algoritmo": model.algorithm, "artefacto_sha256": model.artifact_sha256,
            "entrenado_con_simulados": model.trained_with_simulated, "dataset_id": model.dataset_record_id,
            "dataset_sha256": m.get("dataset_sha256"), "division": m.get("division"), "semilla": m.get("semilla"),
            "hiperparametros": m.get("hiperparametros"), "versiones": m.get("versiones"),
            "metricas": {k: m.get(k) for k in (*REPRO_KEYS, "baseline_majority", "baseline_mae_mean", "n_train",
                                               "n_test") if k in m},
            "evaluado_en": m.get("evaluated_on"), "advertencias": m.get("warnings", []),
            "uso": "Cargar solo verificando el SHA-256. Un modelo no «validado» es experimental."}
