"""NEURO AUTOEXPERIMENT ENGINE: campañas de hasta 1.000 experimentos sobre el motor de entrenamiento existente.

- Una campaña declara un espacio de búsqueda (algoritmos × divisiones × semillas × [ablación de variables]) y se
  expande a un plan explícito y deduplicado. Nunca más de MAX_EXPERIMENTS.
- Ejecución SECUENCIAL: un experimento cada vez, dentro de core.jobs (memoria y cancelación). Cada experimento
  terminado es un Run (run_type="experimento"): es el punto de control; reanudar continúa en `next_index`.
- No se ejecuta nada al crear: iniciar es una acción explícita, limitada por el perfil del equipo.
- Los experimentos NO guardan artefactos de modelo (solo métricas); el mejor se entrena y registra después con el
  flujo normal del Training Center. Una métrica alta no valida un modelo.
"""
from __future__ import annotations

import itertools
import statistics
import time
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import hardware, jobs
from app.database.session import SessionLocal
from app.models import Run, User
from app.models.campaign import ExperimentCampaign
from app.modules.neurotraining import deepnet, trainer
from app.modules.neurotraining.service import _csv_record
from app.neurodata.service import absolute_path

MAX_EXPERIMENTS = 1000
LIMIT_BY_PROFILE = {"ligero": 20, "estandar": 200, "potente": 1000}
PRIMARY = {"clasificacion": ("f1_macro", True), "regresion": ("rmse", False)}   # (métrica, mayor es mejor)


class CampaignError(ValueError):
    pass


def _now() -> datetime:
    return datetime.now(UTC)


def expand(task: str, features: list[str], space: dict) -> list[dict]:
    algos = [a for a in space.get("algorithms", []) if a in trainer.ALGORITHMS.get(task, {})]
    if not algos:
        raise CampaignError(f"Indique al menos un algoritmo válido para {task}: {', '.join(trainer.ALGORITHMS.get(task, {}))}.")
    try:   # parámetros de red por algoritmo: fijos para todos los experimentos de esa red
        nn_params = {a: deepnet.validate_params(a, pr) for a, pr in (space.get("params") or {}).items() if a in algos}
    except deepnet.ParamError as exc:
        raise CampaignError(str(exc)) from exc
    splits = [s for s in space.get("splits", ["aleatorio"]) if s in trainer.SPLITS] or ["aleatorio"]
    seeds = space.get("seeds") or list(range(1, int(space.get("n_seeds", 3)) + 1))
    seeds = sorted({int(s) for s in seeds})
    feature_sets = [list(features)]
    if space.get("ablation") and len(features) > 1:      # estudio de ablación: quitar una variable cada vez
        feature_sets += [[f for f in features if f != drop] for drop in features]
    plan, seen = [], set()
    for algo, split, fs, seed in itertools.product(algos, splits, feature_sets, seeds):
        key = (algo, split, tuple(fs), seed)
        if key in seen:
            continue
        seen.add(key)
        item = {"algorithm": algo, "split": split, "features": fs, "seed": seed,
                "ablation_drop": None if len(fs) == len(features) else next(f for f in features if f not in fs)}
        if nn_params.get(algo):
            item["params"] = nn_params[algo]
        plan.append(item)
    if len(plan) > MAX_EXPERIMENTS:
        raise CampaignError(f"El espacio genera {len(plan)} experimentos; el máximo por campaña es {MAX_EXPERIMENTS}.")
    return plan


def create(db: Session, user: User, *, name: str, dataset_id: str, task: str, target: str, features: list[str],
           space: dict) -> ExperimentCampaign:
    if task not in trainer.ALGORITHMS:
        raise CampaignError("La tarea debe ser «clasificacion» o «regresion».")
    if not features or len(features) > trainer.MAX_FEATURES:
        raise CampaignError(f"Indique entre 1 y {trainer.MAX_FEATURES} variables.")
    rec = _csv_record(db, dataset_id)
    try:   # valida que el objetivo y las variables existan y sean utilizables (sin entrenar nada)
        trainer.load_dataset(absolute_path(rec).read_bytes(), target=target, features=features, task=task)
    except trainer.TrainingError as exc:
        raise CampaignError(str(exc)) from exc
    plan = expand(task, features, space)
    c = ExperimentCampaign(name=name.strip()[:160] or "Campaña", dataset_record_id=rec.id, task=task, target=target,
                           features=features, space=space, plan=plan, status="borrador", created_by=user.id,
                           notes=("Dataset SIMULADO: los resultados no sirven como evidencia de rendimiento real. "
                                  if rec.is_simulated else ""))
    db.add(c)
    db.commit()
    return c


def recover(db: Session) -> None:
    """Una campaña «ejecutando/en_cola» sin trabajo activo en el Job Manager pasa a «pausada» (se reanuda a mano).
    Las que sí tienen trabajo las retoma el Job Manager desde su punto de control al arrancar el servidor."""
    from app.models.job import ACTIVE_STATES, Job
    active = {k.split(":", 1)[1] for k in db.scalars(select(Job.dedup_key).where(
        Job.kind == "campaña", Job.status.in_(ACTIVE_STATES))) if k}
    for c in db.scalars(select(ExperimentCampaign).where(ExperimentCampaign.status.in_(("ejecutando", "en_cola")))):
        if c.id not in active:
            c.status = "pausada"
    db.commit()


def close_orphans(db: Session, campaign_id: str) -> int:
    """Un experimento que quedó «en_proceso» porque el servidor se detuvo se marca interrumpido. Su índice no
    avanzó, así que se repite una sola vez: no se duplican experimentos terminados."""
    n = 0
    for r in db.scalars(select(Run).where(Run.run_type == "experimento", Run.status == "en_proceso")):
        if (r.parameters or {}).get("campaign_id") == campaign_id:
            r.status, r.finished_at = "error", _now()
            r.result_summary = {"error": "Interrumpido: el servidor se detuvo durante el experimento.", "interrumpido": True}
            n += 1
    db.commit()
    return n


def check_can_start(c: ExperimentCampaign) -> str:
    prof = hardware.detect_profile()
    limit = LIMIT_BY_PROFILE.get(prof.name, 20)
    pending = len(c.plan) - c.next_index
    if pending > limit:
        raise CampaignError(f"El perfil «{prof.name}» admite como máximo {limit} experimentos por inicio y quedan "
                            f"{pending}. Ejecute la campaña en el equipo principal (perfil potente: hasta 1.000).")
    if not prof.training_allowed and any(p["algorithm"] in deepnet.NN_ALGORITHMS for p in c.plan[c.next_index:]):
        raise CampaignError("El perfil «ligero» no entrena redes neuronales (mlp): ejecútela en el equipo principal.")
    return prof.name


def set_status(db: Session, c: ExperimentCampaign, action: str) -> ExperimentCampaign:
    allowed = {"iniciar": ("borrador", "pausada"), "pausar": ("ejecutando", "en_cola"),
               "reanudar": ("pausada",), "cancelar": ("borrador", "en_cola", "ejecutando", "pausada")}
    if c.status not in allowed[action]:
        raise CampaignError(f"No se puede {action} una campaña en estado «{c.status}».")
    if action in ("iniciar", "reanudar"):
        c.profile = check_can_start(c)
        c.status = "en_cola"
        c.started_at = c.started_at or _now()
    elif action == "pausar":
        c.status = "pausada"          # el experimento en curso termina; no se inicia el siguiente
    else:
        c.status = "cancelada"
        c.finished_at = _now()
    db.commit()
    return c


# ───────────── Ejecución secuencial ─────────────
def run_one(db: Session, c: ExperimentCampaign, cache: dict) -> None:
    i = c.next_index
    cfg = c.plan[i]
    run = Run(run_type="experimento", module_key="neurotraining", status="en_proceso",
              parameters={"campaign_id": c.id, "index": i, "task": c.task, "target": c.target, **cfg,
                          "dataset": c.dataset_record_id})
    db.add(run)
    db.commit()
    try:
        with jobs.exclusive(f"Campaña «{c.name}» · experimento {i + 1}/{len(c.plan)}", estimate_mb=200), jobs.resources() as res:
            jobs.set_progress(i / max(1, len(c.plan)), f"{cfg['algorithm']} · {cfg['split']} · semilla {cfg['seed']}")
            key = tuple(cfg["features"])
            if key not in cache:
                rec = _csv_record(db, c.dataset_record_id)
                cache.clear()
                cache[key] = trainer.load_dataset(absolute_path(rec).read_bytes(), target=c.target,
                                                  features=cfg["features"], task=c.task)
            fitted, metrics = trainer.train(cache[key], task=c.task, algorithm=cfg["algorithm"], seed=cfg["seed"],
                                            split=cfg["split"], params=cfg.get("params"))
            del fitted
        run.status, run.result_summary = "ok", {"metrics": {k: v for k, v in metrics.items()
                                                            if isinstance(v, (int, float)) and not isinstance(v, bool)},
                                                "recursos": res}
        c.done += 1
    except jobs.Busy:
        db.delete(run)
        db.commit()
        raise
    except Exception as exc:  # noqa: BLE001 - un experimento fallido se registra y la campaña continúa
        run.status, run.result_summary = "error", {"error": str(exc)[:400]}
        c.failed += 1
    run.finished_at = _now()
    c.next_index = i + 1
    if c.next_index >= len(c.plan):
        c.status, c.finished_at = "completada", _now()
    db.commit()


def run_campaign(campaign_id: str, max_steps: int | None = None) -> None:
    """Bucle del trabajador: ejecuta experimentos mientras la campaña siga en cola/ejecución."""
    cache: dict = {}
    steps = 0
    with SessionLocal() as db:
        while max_steps is None or steps < max_steps:
            c = db.get(ExperimentCampaign, campaign_id)
            db.refresh(c)
            if c.status not in ("en_cola", "ejecutando") or c.next_index >= len(c.plan):
                break
            c.status = "ejecutando"
            db.commit()
            try:
                run_one(db, c, cache)
            except jobs.Busy:
                time.sleep(5)          # otro trabajo pesado en curso: se espera, no cuenta como fallo
                continue
            steps += 1


# ───────────── Comparación y recomendaciones ─────────────
def compare(db: Session, c: ExperimentCampaign) -> dict:
    metric, higher = PRIMARY[c.task]
    runs = db.scalars(select(Run).where(Run.run_type == "experimento")
                      .where(Run.parameters["campaign_id"].as_string() == c.id)).all()
    groups: dict[tuple, list[float]] = {}
    errors: dict[str, int] = {}
    for r in runs:
        p = r.parameters or {}
        if r.status == "ok":
            v = ((r.result_summary or {}).get("metrics") or {}).get(metric)
            if isinstance(v, (int, float)):
                groups.setdefault((p.get("algorithm"), p.get("split"), p.get("ablation_drop")), []).append(float(v))
        elif r.status == "error":
            msg = str((r.result_summary or {}).get("error", ""))[:160]
            errors[msg] = errors.get(msg, 0) + 1
    rows = []
    for (algo, split, drop), vals in groups.items():
        rows.append({"algoritmo": algo, "division": split, "sin_variable": drop, "n": len(vals),
                     "media": round(statistics.fmean(vals), 4),
                     "desv": round(statistics.stdev(vals), 4) if len(vals) > 1 else None})
    rows.sort(key=lambda r: r["media"], reverse=higher)
    warnings, recs = [], []
    by_split = {}
    for r in rows:
        if r["sin_variable"] is None:
            by_split.setdefault(r["algoritmo"], {})[r["division"]] = r["media"]
    for algo, d in by_split.items():
        if "aleatorio" in d and "espacial" in d:
            gap = (d["aleatorio"] - d["espacial"]) if higher else (d["espacial"] - d["aleatorio"])
            if gap > 0.05:
                warnings.append(f"{algo}: la división aleatoria rinde {gap:.2f} más que la espacial → probable fuga "
                                "espacial; tome la espacial como referencia.")
    for r in rows:
        if r["desv"] is not None and r["desv"] > 0.05:
            warnings.append(f"{r['algoritmo']} ({r['division']}): resultados inestables entre semillas (desv. {r['desv']}).")
    if rows:
        best = rows[0]
        if best["n"] < 5:
            recs.append(f"Repetir la mejor configuración ({best['algoritmo']}, {best['division']}) con al menos 5 semillas.")
        if not (c.space or {}).get("ablation") and len(c.features) > 1:
            recs.append("Añadir un estudio de ablación para ver qué variables aportan realmente.")
        if "espacial" not in {r["division"] for r in rows}:
            recs.append("Incluir la división espacial: con datos georreferenciados la aleatoria sobreestima el rendimiento.")
    if errors:
        recs.append("Revisar los experimentos fallidos: pueden indicar problemas de datos (clases, filas, columnas).")
    return {"metrica": metric, "mayor_es_mejor": higher, "filas": rows, "fallidos": errors, "advertencias": warnings,
            "recomendaciones": recs, "nota": "Métricas sobre la partición de prueba de cada experimento. "
            "No equivalen a validación científica ni a desempeño en otras regiones."}


def public(c: ExperimentCampaign) -> dict:
    return {"id": c.id, "nombre": c.name, "estado": c.status, "tarea": c.task, "objetivo": c.target,
            "variables": c.features, "espacio": c.space, "total": len(c.plan), "hechos": c.done, "fallidos": c.failed,
            "siguiente": c.next_index, "perfil": c.profile, "notas": c.notes, "creada": c.created_at,
            "inicio": c.started_at, "fin": c.finished_at, "dataset": c.dataset_record_id,
            "limite_perfil_actual": LIMIT_BY_PROFILE.get(hardware.detect_profile().name, 20)}
