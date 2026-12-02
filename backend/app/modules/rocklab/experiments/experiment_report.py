"""Informes del NEURO ROCK LAB: Markdown para personas, CSV/JSON para análisis.

El informe separa siempre experimentos reales y sintéticos, muestra los fallos y
omisiones con su motivo, y no declara ningún modelo validado.
"""
from __future__ import annotations

import csv
import json
import statistics
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

from ..paths import reports_dir
from .experiment_comparison import compare_campaign
from .experiment_registry import ExperimentRegistry
from .experiment_runner import _jsonable

DISCLAIMER = (
    "Este informe describe un **análisis de multiverso**. El «mejor» AUC de una tabla es un resultado "
    "descriptivo dentro de un grupo comparable; **no es un modelo validado**. No existe prueba independiente "
    "fuera del recorte, las ausencias son pseudo-ausencias y el significado de los códigos INGEMMET no está "
    "confirmado. Los escenarios sintéticos se informan aparte y no son evidencia real."
)


def _fmt(value, digits: int = 3) -> str:
    if value is None:
        return "N/A"
    if isinstance(value, bool):
        return "sí" if value else "no"
    if isinstance(value, (int,)):
        return str(value)
    try:
        return f"{float(value):.{digits}f}".replace(".", ",")
    except (TypeError, ValueError):
        return str(value)


def _table(headers: list[str], rows: list[list]) -> str:
    lines = ["| " + " | ".join(headers) + " |", "| " + " | ".join("---" for _ in headers) + " |"]
    for row in rows:
        lines.append("| " + " | ".join(str(c).replace("|", "/") for c in row) + " |")
    return "\n".join(lines)


def _metric(exp: dict, name: str):
    return ((exp.get("metrics") or {}).get("espacial") or {}).get(name)


def _confusion(exp: dict, kind: str = "confusion_0_5") -> dict:
    return ((exp.get("metrics") or {}).get("espacial") or {}).get(kind) or {}


def _aggregate(rows: list[dict], key: str) -> list[dict]:
    groups: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        groups[str(row.get(key))].append(row)
    out = []
    for name, items in sorted(groups.items()):
        aucs = [_metric(e, "auc") for e in items if _metric(e, "auc") is not None]
        prs = [_metric(e, "pr_auc") for e in items if _metric(e, "pr_auc") is not None]
        durations = [(e.get("resources") or {}).get("duracion_s") for e in items]
        durations = [d for d in durations if d is not None]
        out.append({
            "name": name, "n": len(items),
            "auc_media": round(statistics.fmean(aucs), 4) if aucs else None,
            "auc_sd": round(statistics.pstdev(aucs), 4) if len(aucs) > 1 else None,
            "pr_auc_media": round(statistics.fmean(prs), 4) if prs else None,
            "duracion_media_s": round(statistics.fmean(durations), 2) if durations else None,
        })
    return out


def _csv_rows(rows: list[dict]) -> list[dict]:
    out = []
    for exp in rows:
        ic = _metric(exp, "auc_ic95_bloques") or [None, None]
        c = _confusion(exp)
        res = exp.get("resources") or {}
        out.append({
            "id": exp["id"], "block": exp["block"], "target": exp["target"],
            "dataset_version": exp["dataset_version"], "algorithm": exp["algorithm"],
            "features": ";".join(exp["features"]), "seed": exp["seed"],
            "validation": json.dumps(exp["validation"], ensure_ascii=False, sort_keys=True),
            "balance": exp["balance"], "scenario": exp["scenario"], "is_synthetic": int(exp["is_synthetic"]),
            "status": exp["status"],
            "auc": _metric(exp, "auc"), "auc_ic95_low": ic[0], "auc_ic95_high": ic[1],
            "pr_auc": _metric(exp, "pr_auc"), "pr_auc_azar": _metric(exp, "pr_auc_azar"),
            "precision": c.get("precision"), "recall": c.get("recall_sensibilidad"),
            "specificity": c.get("especificidad"), "f1": c.get("f1"),
            "balanced_accuracy": c.get("balanced_accuracy"), "brier": _metric(exp, "brier"),
            "n_evaluado": _metric(exp, "n_evaluado"), "n_eventos": _metric(exp, "n_eventos"),
            "n_ausencias": _metric(exp, "n_ausencias"),
            "duration_s": res.get("duracion_s"), "peak_process_mb": res.get("pico_proceso_mb"),
            "ram_available_start_mb": res.get("ram_disponible_inicio_mb"),
            "error": exp.get("error") or "", "artifact_path": exp.get("artifact_path") or "",
            "artifact_sha256": exp.get("artifact_sha256") or "",
        })
    return out


def generate_report(campaign_id: str, out_dir: Path | str | None = None) -> dict:
    registry = ExperimentRegistry(_default_db())
    try:
        campaign = registry.get_campaign(campaign_id)
        if not campaign:
            raise ValueError(f"No existe la campaña {campaign_id}.")
        rows = registry.list_experiments(campaign_id)
        counts = registry.counts(campaign_id)
    finally:
        registry.close()
    out_dir = Path(out_dir) if out_dir else reports_dir()
    out_dir.mkdir(parents=True, exist_ok=True)
    comparison = compare_campaign(campaign_id)
    completed = [r for r in rows if r["status"] == "completado" and r.get("metrics")]
    real = [r for r in completed if not r["is_synthetic"]]
    synthetic = [r for r in completed if r["is_synthetic"]]
    failed = [r for r in rows if r["status"] == "fallido"]
    omitted = [r for r in rows if r["status"] == "omitido"]
    pending = [r for r in rows if r["status"] in ("planificado", "interrumpido", "en_proceso")]

    lines: list[str] = []
    title_size = len(rows) if len(rows) in (1000, 10000) else None
    title = f"NEURO ROCK AUTOEXPERIMENT {title_size}" if title_size else "NEURO ROCK AUTOEXPERIMENT"
    lines.append(f"# {title} — Informe de campaña `{campaign_id}`")
    lines.append("")
    lines.append(f"- **Generado:** {datetime.now(timezone.utc).isoformat(timespec='seconds')}")
    lines.append(f"- **Estado de la campaña:** `{campaign['status']}`")
    lines.append(f"- **Planificados:** {len(rows)} · **Completados:** {counts.get('completado', 0)} · "
                 f"**Fallidos:** {counts.get('fallido', 0)} · **Omitidos:** {counts.get('omitido', 0)} · "
                 f"**Pendientes:** {counts.get('planificado', 0) + counts.get('interrumpido', 0)}")
    lines.append(f"- **Reales completados:** {len(real)} · **Sintéticos completados:** {len(synthetic)}")
    lines.append("")
    lines.append("> " + DISCLAIMER)
    lines.append("")

    lines.append("## 1. Composición del plan")
    lines.append("")
    for name, key in (("Bloque", "block"), ("Target", "target"), ("Versión", "dataset_version"),
                      ("Algoritmo", "algorithm"), ("Balance", "balance")):
        counter = Counter(str(r[key]) for r in rows)
        lines.append(f"- **{name}:** " + ", ".join(f"{k}: {v}" for k, v in sorted(counter.items())))
    lines.append(f"- **Sintéticos en el plan:** {sum(r['is_synthetic'] for r in rows)} "
                 f"· **Reales:** {sum(not r['is_synthetic'] for r in rows)}")
    lines.append("")

    lines.append("## 2. Experimentos reales ejecutados")
    lines.append("")
    if real:
        # El CSV conserva todos los experimentos; el Markdown muestra el top 200
        # para que un informe de 10.000 no sea ilegible.
        ranked_real = sorted(real, key=lambda r: -(_metric(r, "auc") if _metric(r, "auc") is not None else -1))
        shown = ranked_real[:200]
        if len(real) > len(shown):
            lines.append(f"Se muestran los {len(shown)} mejores por AUC de {len(real)} experimentos reales; "
                         "el CSV contiene todos los registros.")
            lines.append("")
        table_rows = []
        for exp in shown:
            c = _confusion(exp)
            ic = _metric(exp, "auc_ic95_bloques") or [None, None]
            table_rows.append([
                exp["id"], exp["block"], exp["target"], exp["dataset_version"], exp["algorithm"],
                f"{len(exp['features'])} var.", exp["seed"], exp["balance"],
                _fmt(_metric(exp, "auc")), f"{_fmt(ic[0])}–{_fmt(ic[1])}",
                _fmt(_metric(exp, "pr_auc")), _fmt(c.get("f1")), _fmt(c.get("recall_sensibilidad")),
                _fmt(c.get("especificidad")), _fmt(_metric(exp, "brier")),
                _fmt((exp.get("resources") or {}).get("duracion_s"), 1),
            ])
        lines.append(_table(["ID", "Bloque", "Target", "Datos", "Algoritmo", "Variables", "Semilla", "Balance",
                             "AUC", "IC95", "PR-AUC", "F1", "Recall", "Espec.", "Brier", "s"], table_rows))
    else:
        lines.append("No hay experimentos reales completados todavía.")
    lines.append("")

    lines.append("## 3. Agregados descriptivos")
    lines.append("")
    for label, key in (("Por bloque", "block"), ("Por algoritmo", "algorithm"), ("Por target", "target")):
        agg = _aggregate(real, key)
        if not agg:
            continue
        lines.append(f"### {label}")
        lines.append("")
        lines.append(_table(["Grupo", "n", "AUC media", "AUC sd", "PR-AUC media", "Duración media (s)"],
                            [[a["name"], a["n"], _fmt(a["auc_media"]), _fmt(a["auc_sd"]),
                              _fmt(a["pr_auc_media"]), _fmt(a["duracion_media_s"], 1)] for a in agg]))
        lines.append("")

    lines.append("## 4. Grupos comparables")
    lines.append("")
    if comparison["groups"]:
        for group in comparison["groups"]:
            k = group["key"]
            lines.append(f"### Target `{k['target']}` · {k['dataset_version']} · {k['scheme']} "
                         f"{k['blocks']}×{k['blocks']} · balance `{k['balance']}`")
            lines.append("")
            lines.append(f"- n = {group['n']} · AUC media {_fmt(group['auc']['media'])} "
                         f"(sd {_fmt(group['auc']['sd'])}, mediana {_fmt(group['auc']['mediana'])}, "
                         f"rango {_fmt(group['auc']['min'])}–{_fmt(group['auc']['max'])})")
            lines.append(f"- Mejor ID descriptivo: `{group['mejor']}` · Peor: `{group['peor']}`")
            lines.append(f"- {group['advertencia']}")
            lines.append("")
            if group["ranking"]:
                lines.append(_table(["ID", "Algoritmo", "AUC", "PR-AUC", "Variables"],
                                    [[r["id"], r["algorithm"], _fmt(r["auc"]), _fmt(r["pr_auc"]),
                                      ", ".join(r["features"])] for r in group["ranking"]]))
                lines.append("")
    else:
        lines.append("Todavía no hay grupos con ≥2 experimentos reales comparables.")
        lines.append("")

    lines.append("## 5. Fallos y omisiones")
    lines.append("")
    if failed or omitted:
        lines.append(_table(["ID", "Estado", "Motivo"],
                            [[e["id"], e["status"], (e.get("error") or "")[:240]] for e in failed + omitted]))
    else:
        lines.append("Sin fallos ni omisiones registrados.")
    lines.append("")

    lines.append("## 6. Experimentos sintéticos/degradados (aparte)")
    lines.append("")
    if synthetic:
        lines.append(_table(["ID", "Escenario", "Algoritmo", "AUC", "PR-AUC"],
                            [[e["id"], e["scenario"], e["algorithm"], _fmt(_metric(e, "auc")),
                              _fmt(_metric(e, "pr_auc"))] for e in synthetic[:50]]))
        lines.append("")
        lines.append("Estos resultados prueban el pipeline bajo estrés; **no se usan para elegir el modelo real**.")
    else:
        lines.append("No se ejecutaron escenarios sintéticos en esta campaña.")
    lines.append("")

    lines.append("## 7. Recursos")
    lines.append("")
    durations = [(e.get("resources") or {}).get("duracion_s") for e in completed]
    durations = [d for d in durations if d is not None]
    peaks = [(e.get("resources") or {}).get("pico_proceso_mb") for e in completed]
    peaks = [p for p in peaks if p is not None]
    lines.append(f"- Experimentos completados: {len(completed)}")
    lines.append(f"- Duración media: {_fmt(statistics.fmean(durations), 2) if durations else 'N/A'} s · "
                 f"máxima: {_fmt(max(durations), 2) if durations else 'N/A'} s")
    lines.append(f"- Pico de proceso observado: {_fmt(max(peaks), 1) if peaks else 'N/A'} MB "
                 "(el pico es acumulado del proceso, no exclusivo del experimento)")
    lines.append(f"- Pendientes: {len(pending)} · Fallidos: {len(failed)} · Omitidos: {len(omitted)}")
    lines.append("")

    lines.append("## 8. Límites que no cambian con estos resultados")
    lines.append("")
    for item in (
        "No hay prueba independiente fuera del recorte de Huaraz: ningún experimento es un modelo validado.",
        "Las ausencias son pseudo-ausencias; un falso positivo puede ser un evento no inventariado.",
        "El inventario mezcla procesos y los códigos 1100/1300/1500 no están confirmados por INGEMMET.",
        "El NDVI es posterior a los eventos y la litología/geomorfología pueden ser circulares.",
        "El ranking interno no sustituye una validación externa ni la revisión de un experto.",
    ):
        lines.append(f"- {item}")
    lines.append("")

    lines.append("## 9. Operación")
    lines.append("")
    lines.append("```text")
    lines.append(f"python -m app.modules.rocklab.cli status --campaign {campaign_id}")
    lines.append(f"python -m app.modules.rocklab.cli run --campaign {campaign_id} --resume --limit 20")
    lines.append(f"python -m app.modules.rocklab.cli cancel --campaign {campaign_id}")
    lines.append(f"python -m app.modules.rocklab.cli report --campaign {campaign_id}")
    lines.append("```")
    lines.append("")
    lines.append("El comando `cancel` escribe una bandera; el runner la comprueba entre experimentos y pliegues. "
                 "La campaña queda reanudable.")
    lines.append("")

    md = "\n".join(lines) + "\n"
    md_path = out_dir / f"{campaign_id}_informe.md"
    csv_path = out_dir / f"{campaign_id}_experimentos.csv"
    json_path = out_dir / f"{campaign_id}_informe.json"
    md_path.write_text(md, encoding="utf-8")
    csv_rows = _csv_rows(rows)
    if csv_rows:
        with csv_path.open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(csv_rows[0]))
            writer.writeheader()
            writer.writerows(csv_rows)
    else:
        csv_path.write_text("", encoding="utf-8")
    # Para 10.000 experimentos, el JSON completo con todas las métricas por
    # pliegue sería innecesariamente grande. Se guarda un resumen compacto por
    # experimento; el CSV conserva todos los campos y el artefacto individual
    # conserva las métricas completas.
    payload = _jsonable({
        "campaign": campaign, "counts": counts, "comparison": comparison,
        "experiments": _csv_rows(rows),
        "experiments_note": "Resumen compacto; el CSV y los artefactos individuales conservan todas las métricas.",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    })
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return {"markdown": str(md_path), "csv": str(csv_path), "json": str(json_path),
            "counts": counts, "groups": len(comparison["groups"])}


def _default_db():
    from ..paths import database_path
    return database_path()
