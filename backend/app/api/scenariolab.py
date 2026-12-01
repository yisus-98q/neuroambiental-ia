"""NEURO 3D LAB · TERRITORIAL SCENARIO ENGINE: ciudad sintética, fenómenos simplificados y comparador de medidas.
Cálculo ligero (rejilla 64×64, NumPy). Todo es ESCENARIO ILUSTRATIVO · NO CALIBRADO."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.core.security import get_current_user
from app.models import User
from app.modules.neuro3d import hazards as hz

router = APIRouter(prefix="/api/escenarios", tags=["NEURO 3D LAB · escenarios"])


class SimIn(BaseModel):
    fenomeno: str
    parametros: dict = Field(default_factory=dict)
    medidas: list[str] = Field(default_factory=list)
    semilla: int = Field(default=7, ge=0, le=10_000)


class CompareIn(BaseModel):
    fenomeno: str
    parametros: dict = Field(default_factory=dict)
    escenarios: dict[str, list[str]] = Field(min_length=1, max_length=6)
    semilla: int = Field(default=7, ge=0, le=10_000)


@router.get("/config")
def config(_: User = Depends(get_current_user)) -> dict:
    return {"fenomenos": list(hz.PHENOMENA), "medidas": list(hz.MEASURES), "parametros": hz.DEFAULTS,
            "estado": hz.STATUS, "fotogramas": hz.FRAMES}


@router.get("/ciudad")
def ciudad(semilla: int = 7, _: User = Depends(get_current_user)) -> dict:
    if not 0 <= semilla <= 10_000:
        raise HTTPException(422, "Semilla fuera de rango.")
    return hz.city_payload(hz.build_city(semilla))


@router.post("/simular")
def simular(body: SimIn, _: User = Depends(get_current_user)) -> dict:
    try:
        return hz.simulate(body.fenomeno, body.parametros, body.medidas, body.semilla)
    except (hz.HazardError, ValueError, TypeError) as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/comparar")
def comparar(body: CompareIn, _: User = Depends(get_current_user)) -> dict:
    try:
        return hz.compare(body.fenomeno, body.parametros, body.escenarios, body.semilla)
    except (hz.HazardError, ValueError, TypeError) as exc:
        raise HTTPException(422, str(exc)) from exc
