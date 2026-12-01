"""Supervisor de campañas largas del NEURO ROCK LAB.

Ejecuta tandas en procesos separados para que la memoria se libere entre tandas.
El registro SQLite conserva el avance: si el equipo o el servidor se reinician,
basta con volver a lanzar este script y continúa desde el último experimento
terminado. No ejecuta dos tandas a la vez: el runner usa un candado de campaña.

Uso (desde la raíz del proyecto):
    python scripts\\rocklab_supervisor.py --campaign auto10000 --chunk 200 --min-free-mb 0
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
CANCEL_FLAG = ROOT / "data" / "rocklab" / "cancel.flag"


def run_chunk(campaign: str, chunk: int, min_free_mb: float) -> tuple[dict | None, str | None]:
    cmd = [
        sys.executable, "-m", "app.modules.rocklab.cli", "run",
        "--campaign", campaign, "--limit", str(chunk),
        "--min-free-mb", str(min_free_mb), "--json",
    ]
    proc = subprocess.run(cmd, cwd=BACKEND, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        return None, (proc.stderr or proc.stdout).strip()[:2000]
    try:
        return json.loads(proc.stdout), None
    except json.JSONDecodeError:
        return None, f"salida no JSON: {proc.stdout[:2000]}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ejecuta una campaña del NEURO ROCK LAB por tandas.")
    parser.add_argument("--campaign", default="auto10000")
    parser.add_argument("--chunk", type=int, default=200, help="Experimentos por tanda.")
    parser.add_argument("--min-free-mb", type=float, default=0.0,
                        help="Margen de RAM libre; 0 usa solo la estimación del algoritmo.")
    parser.add_argument("--sleep", type=float, default=60.0,
                        help="Segundos de espera tras una pausa de memoria o un error.")
    parser.add_argument("--max-chunks", type=int, default=0,
                        help="Número máximo de tandas (0 = hasta terminar).")
    parser.add_argument("--report", action="store_true",
                        help="Genera el informe Markdown/CSV/JSON al terminar la campaña.")
    args = parser.parse_args(argv)

    chunks = 0
    while True:
        if CANCEL_FLAG.exists():
            print("Cancelación solicitada; supervisor detenido.", flush=True)
            return 0
        data, error = run_chunk(args.campaign, args.chunk, args.min_free_mb)
        if data is None:
            print(f"Error en la tanda: {error}. Reintentando en {args.sleep:.0f} s...", flush=True)
            time.sleep(args.sleep)
            continue
        counts = data.get("counts", {})
        pending = sum(counts.get(key, 0) for key in ("planificado", "interrumpido", "en_proceso"))
        print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] executed={data.get('executed')} "
              f"status={data.get('status')} pendientes={pending} counts={counts}", flush=True)
        chunks += 1
        if pending == 0:
            print("CAMPAÑA TERMINADA", flush=True)
            if args.report:
                print("Generando informe final...", flush=True)
                report = subprocess.run(
                    [sys.executable, "-m", "app.modules.rocklab.cli", "report",
                     "--campaign", args.campaign],
                    cwd=BACKEND, text=True, encoding="utf-8", errors="replace")
                if report.returncode != 0:
                    print("El informe falló; se puede regenerar con `report`.", flush=True)
            return 0
        if args.max_chunks and chunks >= args.max_chunks:
            print("Límite de tandas alcanzado; la campaña queda reanudable.", flush=True)
            return 0
        if data.get("status") == "pausada_memoria" or data.get("executed", 0) == 0:
            print(f"Sin progreso; esperando {args.sleep:.0f} s...", flush=True)
            time.sleep(args.sleep)


if __name__ == "__main__":
    raise SystemExit(main())
