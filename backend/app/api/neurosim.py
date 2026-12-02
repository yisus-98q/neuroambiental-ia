"""NEUROSIM · API del motor de simulación territorial (fase 4: mundo por capas + lluvia + agua superficial).
Un trabajo pesado a la vez (core.jobs), con límites por perfil de hardware. Todo resultado es «simulado»."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field

from app.core import hardware, jobs
from app.core.security import get_current_user, require_role
from app.models import User
from app.modules.neurosim import engine, events, housing, hydro, scenarios, swe
from app.modules.neurosim import materials as mat
from app.modules.neurosim import world as wd

router = APIRouter(prefix="/api/neurosim", tags=["NEUROSIM · simulación territorial"])


class RainIn(BaseModel):
    parametros: dict = Field(default_factory=dict)


@router.get("/config")
def config(_: User = Depends(get_current_user)) -> dict:
    prof = hardware.detect_profile().name
    return {"estado": wd.STATUS, "modelo": engine.MODEL, "limitaciones": engine.LIMITATIONS,
            "parametros": engine.DEFAULTS, "limites_perfil": engine.LIMITS, "perfil": prof,
            "materiales": mat.table(), "sector": wd.CHUNK,
            "eventos": {"parametros": events.DEFAULTS, "limites_perfil": events.LIMITS,
                        "limitaciones": events.LIMITATIONS},
            "escenarios": {"parametros": scenarios.DEFAULTS, "nota": scenarios.NOTE,
                           "tipologias": housing.types_table(), "niveles_dano": housing.LEVELS,
                           "aviso_viviendas": housing.DISCLAIMER}}


@router.get("/asistente/ultimo")
def asistente_ultimo(user: User = Depends(get_current_user)) -> dict:
    """Último resultado A/B/C ejecutado por el asistente de voz para ESTE usuario (solo en memoria; el servidor lo olvida al reiniciar)."""
    from app.modules.neurovoice import territorial_tools
    r = territorial_tools.last_result(user.id)
    if r is None:
        raise HTTPException(404, "El asistente aún no ha ejecutado ninguna simulación en esta sesión del servidor.")
    return r


def _last_or_404(user: User) -> dict:
    from app.modules.neurovoice import territorial_tools
    r = territorial_tools.last_result(user.id)
    if r is None:
        raise HTTPException(404, "El asistente aún no ha ejecutado ninguna simulación en esta sesión del servidor.")
    return r


@router.get("/asistente/informe")
def asistente_informe(user: User = Depends(get_current_user)) -> Response:
    """Informe técnico (Markdown, 20 secciones + matriz de riesgo) de la última simulación A/B/C del usuario."""
    from app.modules.neurosim import report
    from app.modules.neurovoice import geo_tools
    r = _last_or_404(user)
    md = report.technical_report(r, geo_tools.TERR.get(user.id), user.username)
    return Response(md, media_type="text/markdown; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="informe_neurosim_{r["tipo"]}.md"'})


@router.get("/asistente/exportar")
def asistente_exportar(formato: str = Query("json", pattern="^(json|csv)$"), user: User = Depends(get_current_user)) -> Response:
    """Exportación trazable de la última simulación: CSV de viviendas por escenario o JSON con parámetros, resultados y matriz de riesgo."""
    import json

    from app.modules.neurosim import report
    from app.modules.neurovoice import geo_tools
    r = _last_or_404(user)
    if formato == "csv":
        return Response(report.export_csv(r), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="simulacion_{r["tipo"]}.csv"'})
    body = json.dumps(report.export_json(r, geo_tools.TERR.get(user.id)), ensure_ascii=False, indent=1, default=str)
    return Response(body, media_type="application/json; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="simulacion_{r["tipo"]}.json"'})


@router.get("/mundo")
def mundo(n: int = 128, celda_m: float = 10.0, semilla: int = 7, _: User = Depends(get_current_user)) -> dict:
    prof = hardware.detect_profile().name
    try:
        p = engine.validate({"n": n, "celda_m": celda_m, "semilla": semilla}, prof)
        return wd.world_payload(wd.build_valley(p["n"], p["celda_m"], p["semilla"]))
    except (engine.EngineError, wd.WorldError) as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/lluvia")
def lluvia(body: RainIn, _: User = Depends(require_role("analista"))) -> dict:
    """Trabajo pesado (ocupa el único hueco de core.jobs): exige rol analista, como las ejecuciones del simulador."""
    prof = hardware.detect_profile().name
    try:
        p = engine.validate(body.parametros, prof)
        with jobs.exclusive("NEUROSIM · lluvia y escorrentía", engine.estimate_mb(p["n"], p["fotogramas"])):
            return engine.run_rain(p, prof, progress=jobs.set_progress, cancel=jobs.check_cancel)
    except jobs.Busy as exc:       # InsufficientMemory (503) y Cancelled (409) los gestiona main.py
        raise HTTPException(409, str(exc)) from exc
    except (engine.EngineError, wd.WorldError, hydro.HydroError) as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/evento")
def evento(body: RainIn, _: User = Depends(require_role("analista"))) -> dict:
    """Aluvión o huayco con el solucionador completo de aguas someras (trabajo pesado: rol analista)."""
    prof = hardware.detect_profile().name
    try:
        p = events.validate(body.parametros, prof)
        with jobs.exclusive(f"NEUROSIM · {p['evento']}", events.estimate_mb(p["n"], p["fotogramas"])):
            return events.run_event(p, prof, progress=jobs.set_progress, cancel=jobs.check_cancel)
    except jobs.Busy as exc:       # InsufficientMemory (503) y Cancelled (409) los gestiona main.py
        raise HTTPException(409, str(exc)) from exc
    except (events.EventError, wd.WorldError, swe.SweError) as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/escenarios")
def escenarios(body: RainIn, _: User = Depends(require_role("analista"))) -> dict:
    """Escenarios A/B/C: viviendas (daño potencial ilustrativo) y evacuación; dos simulaciones (base y con medidas)."""
    prof = hardware.detect_profile().name
    try:
        p = scenarios.validate(body.parametros)
        mb = 2 * (events.estimate_mb(p["n"], 30) if p["tipo"] != "lluvia" else engine.estimate_mb(p["n"], 30))
        with jobs.exclusive(f"NEUROSIM · escenarios A/B/C ({p['tipo']})", mb):
            return scenarios.run(p, prof, progress=jobs.set_progress, cancel=jobs.check_cancel)
    except jobs.Busy as exc:
        raise HTTPException(409, str(exc)) from exc
    except (scenarios.ScenarioError, events.EventError, engine.EngineError, wd.WorldError, swe.SweError,
            hydro.HydroError) as exc:
        raise HTTPException(422, str(exc)) from exc
