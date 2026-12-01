"""CLI del NEURO ROCK LAB.

Uso (desde `backend/` para que `app` esté en el PYTHONPATH):
    python -m app.modules.rocklab.cli build-data
    python -m app.modules.rocklab.cli plan --campaign auto1000
    python -m app.modules.rocklab.cli run --campaign auto1000 --per-block 1 --blocks A,B,C,D,E
    python -m app.modules.rocklab.cli status --campaign auto1000
    python -m app.modules.rocklab.cli report --campaign auto1000
    python -m app.modules.rocklab.cli cancel --campaign auto1000
"""
from __future__ import annotations

import argparse
import json
import sys


def _utf8() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def _print(data, as_json: bool = False) -> None:
    if as_json:
        print(json.dumps(data, ensure_ascii=False, indent=2, default=str))
        return
    if isinstance(data, dict):
        for key, value in data.items():
            if isinstance(value, (dict, list)):
                print(f"{key}:")
                print(json.dumps(value, ensure_ascii=False, indent=2, default=str))
            else:
                print(f"{key}: {value}")
    else:
        print(data)


def _blocks(value: str | None) -> tuple[str, ...] | None:
    if not value:
        return None
    items = tuple(x.strip().upper() for x in value.split(",") if x.strip())
    bad = [x for x in items if x not in tuple("ABCDEF")]
    if bad:
        raise SystemExit(f"Bloques inválidos: {bad}. Use A,B,C,D,E,F.")
    return items


def main(argv: list[str] | None = None) -> int:
    _utf8()
    parser = argparse.ArgumentParser(prog="rocklab", description="NEURO ROCK LAB — autoexperimentos GEO")
    sub = parser.add_subparsers(dest="command", required=True)

    p_build = sub.add_parser("build-data", help="Construye los datasets canónicos v1/v2 y sus manifiestos.")
    p_build.add_argument("--uploads", default=None, help="Carpeta de cargas de NEURODATA (por defecto data/uploads).")
    p_build.add_argument("--json", action="store_true")

    p_plan = sub.add_parser("plan", help="Genera y registra un plan de 1.000 o 10.000 experimentos (no entrena).")
    p_plan.add_argument("--campaign", default="auto1000")
    p_plan.add_argument("--name", default=None)
    p_plan.add_argument("--seed", type=int, default=42)
    p_plan.add_argument("--size", type=int, default=1000, choices=(1000, 10000),
                        help="Número de experimentos del plan.")
    p_plan.add_argument("--replace", action="store_true", help="Reconstruye el plan si no hay resultados.")
    p_plan.add_argument("--json", action="store_true")

    p_run = sub.add_parser("run", help="Ejecuta experimentos pendientes de forma secuencial.")
    p_run.add_argument("--campaign", default="auto1000")
    p_run.add_argument("--limit", type=int, default=None, help="Máximo de experimentos en esta ejecución.")
    p_run.add_argument("--per-block", type=int, default=None, help="Toma N experimentos de cada bloque.")
    p_run.add_argument("--blocks", default=None, help="Bloques a ejecutar, p. ej. A,B,C,D,E.")
    p_run.add_argument("--ids", default=None, help="IDs concretos separados por coma (para diagnóstico).")
    p_run.add_argument("--min-free-mb", type=float, default=150.0)
    p_run.add_argument("--retry-failed", action="store_true")
    p_run.add_argument("--resume", action="store_true", help="Alias: `run` ya reanuda los pendientes.")
    p_run.add_argument("--json", action="store_true")

    p_resume = sub.add_parser("resume", help="Reanuda la campaña (equivale a run).")
    p_resume.add_argument("--campaign", default="auto1000")
    p_resume.add_argument("--limit", type=int, default=None)
    p_resume.add_argument("--per-block", type=int, default=None)
    p_resume.add_argument("--blocks", default=None)
    p_resume.add_argument("--ids", default=None)
    p_resume.add_argument("--min-free-mb", type=float, default=150.0)
    p_resume.add_argument("--json", action="store_true")

    p_cancel = sub.add_parser("cancel", help="Solicita cancelar la campaña en curso (bandera cooperativa).")
    p_cancel.add_argument("--campaign", default="auto1000")
    p_cancel.add_argument("--reason", default="Cancelación solicitada por el usuario.")
    p_cancel.add_argument("--json", action="store_true")

    p_status = sub.add_parser("status", help="Muestra el estado de la campaña.")
    p_status.add_argument("--campaign", default="auto1000")
    p_status.add_argument("--json", action="store_true")

    p_report = sub.add_parser("report", help="Genera el informe Markdown/CSV/JSON.")
    p_report.add_argument("--campaign", default="auto1000")
    p_report.add_argument("--out", default=None)
    p_report.add_argument("--json", action="store_true")

    p_doc = sub.add_parser("doctor", help="Comprueba rutas, datasets y memoria.")
    p_doc.add_argument("--json", action="store_true")

    args = parser.parse_args(argv)
    try:
        if args.command == "build-data":
            from .canonical import build_canonical
            result = build_canonical(args.uploads)
            _print(result, args.json)
            return 0
        if args.command == "plan":
            from .experiments.experiment_runner import plan_campaign
            result = plan_campaign(args.campaign, args.name, args.seed, replace=args.replace, size=args.size)
            _print(result, args.json)
            return 0
        if args.command in ("run", "resume"):
            from .experiments.experiment_runner import run_campaign
            ids = tuple(x.strip() for x in (args.ids or "").split(",") if x.strip()) or None
            result = run_campaign(args.campaign, limit=args.limit, per_block=args.per_block,
                                  blocks=_blocks(args.blocks), min_free_mb=args.min_free_mb,
                                  retry_failed=getattr(args, "retry_failed", False), ids=ids)
            _print(result, args.json)
            return 0
        if args.command == "cancel":
            from .experiments.experiment_checkpoint import request_cancel
            request_cancel(args.reason)
            _print({"campaign": args.campaign, "cancel_requested": True,
                    "note": "El runner se detendrá entre experimentos o pliegues."}, args.json)
            return 0
        if args.command == "status":
            from .experiments.experiment_runner import status_campaign
            _print(status_campaign(args.campaign), args.json)
            return 0
        if args.command == "report":
            from .experiments.experiment_report import generate_report
            result = generate_report(args.campaign, args.out)
            _print(result, args.json)
            return 0
        if args.command == "doctor":
            from .experiments.experiment_memory_monitor import snapshot
            from .paths import dataset_path, database_path, rocklab_dir
            from .experiments.experiment_data import load_dataset, dataset_summary
            out = {"rocklab_dir": str(rocklab_dir()), "database": str(database_path()),
                   "hardware": snapshot(), "datasets": {}}
            for version in ("v1", "v2"):
                path = dataset_path(version)
                out["datasets"][version] = ({"path": str(path), "exists": path.is_file()}
                                            if not path.is_file() else
                                            {"path": str(path), **dataset_summary(load_dataset(version), version)})
            _print(out, args.json)
            return 0
    except Exception as exc:  # noqa: BLE001 - la CLI informa y devuelve código 1
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
