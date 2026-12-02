"""API de NEURO 3D SIMULATOR (misión 2.2). Lector: consulta; analista: crea escenarios, descarga obstáculos y
ejecuta simulaciones permitidas por su perfil de hardware. Todas las acciones relevantes quedan auditadas."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.core.lazy import lazy
from app.core.security import get_current_user, require_role
from app.database.session import get_db
from app.models import User

service = lazy("app.modules.simulator.service")
params = lazy("app.modules.simulator.params")
terrain = lazy("app.modules.simulator.terrain")
obstacles = lazy("app.modules.simulator.obstacles")
remote = lazy("app.modules.environmental.remote")
fracturing = lazy("app.modules.simulator.fracturing")
rockfall = lazy("app.modules.simulator.rockfall")

router = APIRouter(prefix="/api/simulator", tags=["NEURO 3D SIMULATOR"])


def _handle(fn):
    from app.core import jobs
    try:
        return fn()
    except service.NotFound as exc:
        raise HTTPException(404, str(exc)) from exc
    except jobs.Busy as exc:
        raise HTTPException(409, str(exc)) from exc
    except (service.SimError, params.ParamError, terrain.TerrainError, obstacles.ObstacleError, ValueError) as exc:
        raise HTTPException(422, str(exc)) from exc
    except (obstacles.RemoteFailure, remote.RemoteError) as exc:
        raise HTTPException(502, f"Servicio remoto no disponible: {exc}") from exc


class Start(BaseModel):
    lon: float = Field(ge=-180, le=180)
    lat: float = Field(ge=-90, le=90)
    radio_m: float = Field(default=0.0, ge=0, le=500)


class TerrainCheckIn(BaseModel):
    record_id: str
    lon: float = Field(ge=-180, le=180)
    lat: float = Field(ge=-90, le=90)
    half_size_m: float = Field(default=3000, ge=300, le=8000)


class BBoxIn(BaseModel):
    bbox: list[float] = Field(min_length=4, max_length=4)
    sources: list[Literal["osm", "worldcover"]] = Field(default_factory=lambda: ["osm", "worldcover"], min_length=1)


class DownloadIn(BBoxIn):
    confirmed_mb: float = Field(ge=0, description="Tamaño estimado que el usuario vio y acepta (MB)")


class Barrier(BaseModel):
    nombre: str = Field(default="Barrera hipotética", max_length=80)
    coordinates: list[list[float]] = Field(min_length=2, max_length=50)
    altura_m: float = Field(ge=0.5, le=20)


class ScenarioIn(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    dem_record_id: str
    start: Start
    window_half_m: float = Field(default=3000, ge=300, le=8000)
    mode: Literal["cientifico", "demostracion"]
    parameters: dict = Field(default_factory=dict)
    numeric: dict = Field(default_factory=dict)
    n_trajectories: int = Field(default=50, ge=1, le=5000)
    seed: int = Field(default=42, ge=0, le=2**31 - 1)
    obstacle_record_ids: list[str] = Field(default_factory=list, max_length=10)
    barriers: list[Barrier] = Field(default_factory=list, max_length=10)
    simulated_objects: list[dict] = Field(default_factory=list, max_length=50)
    kind: Literal["A", "B", "C", "D"] | None = None

    @field_validator("simulated_objects")
    @classmethod
    def _sim_labeled(cls, v: list[dict]):
        for f in v:
            if not (f.get("properties") or {}).get("simulado"):
                raise ValueError("Todo objeto de prueba debe llevar properties.simulado = true (SIMULADO).")
        return v

    def body(self) -> dict:
        d = self.model_dump()
        d["start"] = self.start.model_dump()
        d["barriers"] = [b.model_dump() for b in self.barriers]
        return d


class DuplicateIn(BaseModel):
    name: str | None = Field(default=None, max_length=160)
    parameters: dict | None = None
    numeric: dict | None = None
    n_trajectories: int | None = Field(default=None, ge=1, le=5000)
    seed: int | None = Field(default=None, ge=0, le=2**31 - 1)
    start: Start | None = None
    obstacle_record_ids: list[str] | None = None
    barriers: list[Barrier] | None = None
    kind: Literal["A", "B", "C", "D"] | None = None

    def changes(self) -> dict:
        d = self.model_dump(exclude_none=True)
        if self.barriers is not None:
            d["barriers"] = [b.model_dump() for b in self.barriers]
        return d


class AbcdIn(BaseModel):
    base: ScenarioIn
    vegetation_record_ids: list[str] = Field(default_factory=list)
    building_record_ids: list[str] = Field(default_factory=list)
    barriers: list[Barrier] = Field(min_length=1, max_length=10)


@router.get("/status")
def status(_: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    return service.status(db)


@router.get("/parameters/preset")
def preset(_: User = Depends(get_current_user)) -> dict:
    return {**params.literature_preset(), "unidades": {k: v[0] for k, v in {**params.PHYSICAL, **params.NUMERIC}.items()},
            "rangos_fisicos": {k: [v[1], v[2]] for k, v in {**params.PHYSICAL, **params.NUMERIC}.items()},
            "descripciones": {k: v[3] for k, v in {**params.PHYSICAL, **params.NUMERIC}.items()},
            "formas": list(params.SHAPES), "tipos_fuente": list(params.SOURCE_TYPES), "motor": params.ENGINE_VERSION}


@router.post("/parameters/validate")
def validate_params(body: dict, _: User = Depends(get_current_user)) -> dict:
    return _handle(lambda: params.validate(body.get("parameters"), body.get("numeric"), body.get("mode", "cientifico")))


@router.post("/terrain/check")
def terrain_check(body: TerrainCheckIn, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    return _handle(lambda: service.terrain_check(db, body.record_id, body.lon, body.lat, body.half_size_m))


@router.post("/obstacles/estimate")
def obstacle_estimate(body: BBoxIn, _: User = Depends(require_role("analista"))) -> dict:
    return _handle(lambda: service.obstacle_estimate(body.bbox, body.sources))


@router.post("/obstacles/download", status_code=201)
def obstacle_download(body: DownloadIn, user: User = Depends(require_role("analista")),
                      db: Session = Depends(get_db)) -> list[dict]:
    recs = _handle(lambda: service.download_obstacles(db, user, body.bbox, body.sources, body.confirmed_mb))
    return [{"id": r.id, "title": r.title, "sha256": r.sha256, "file_size": r.file_size, "extra": r.extra} for r in recs]


@router.get("/obstacles/records")
def obstacle_records(_: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[dict]:
    return [{"id": r.id, "title": r.title, "bbox": r.bbox, "sha256": r.sha256, "received_at": r.received_at,
             "kind": (r.extra or {}).get("kind"), "licencia": (r.extra or {}).get("licencia"),
             "atribucion": (r.extra or {}).get("atribucion"), "por_tipo": (r.extra or {}).get("por_tipo")}
            for r in service.obstacle_records(db)]


@router.get("/obstacles/features")
def obstacle_features(record_ids: str, bbox: str, limit: int = Query(5000, ge=1, le=20000),
                      _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    try:
        bb = [float(v) for v in bbox.split(",")]
        assert len(bb) == 4
    except (ValueError, AssertionError) as exc:
        raise HTTPException(422, "bbox debe ser «minLon,minLat,maxLon,maxLat».") from exc
    ids = [i for i in record_ids.split(",") if i]
    return _handle(lambda: service.obstacles_view(db, ids, bb, limit))


@router.get("/scenarios")
def scenarios(_: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[dict]:
    return service.list_scenarios(db)


@router.post("/scenarios", status_code=201)
def create(body: ScenarioIn, user: User = Depends(require_role("analista")), db: Session = Depends(get_db)) -> dict:
    return service._scenario_out(_handle(lambda: service.create_scenario(db, user, body.body())))


@router.post("/scenarios/abcd", status_code=201)
def create_abcd(body: AbcdIn, user: User = Depends(require_role("analista")), db: Session = Depends(get_db)) -> list[dict]:
    scs = _handle(lambda: service.create_abcd(db, user, body.base.body(), body.vegetation_record_ids,
                                              body.building_record_ids, [b.model_dump() for b in body.barriers]))
    return [service._scenario_out(s) for s in scs]


@router.get("/scenarios/{sid}")
def scenario(sid: str, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    return service._scenario_out(_handle(lambda: service.get_scenario(db, sid)))


@router.get("/scenarios/{sid}/history")
def scenario_history(sid: str, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[dict]:
    sc = _handle(lambda: service.get_scenario(db, sid))
    return service.history(db, sc.family_id)


@router.post("/scenarios/{sid}/duplicate", status_code=201)
def duplicate(sid: str, body: DuplicateIn, user: User = Depends(require_role("analista")),
              db: Session = Depends(get_db)) -> dict:
    return service._scenario_out(_handle(lambda: service.duplicate(db, user, sid, body.changes())))


@router.post("/scenarios/{sid}/run", status_code=201)
def run(sid: str, user: User = Depends(require_role("analista")), db: Session = Depends(get_db)) -> dict:
    return _handle(lambda: service.run_scenario(db, user, sid))


@router.get("/runs")
def runs(_: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[dict]:
    return service.list_runs(db)


@router.get("/runs/{run_id}")
def get_run(run_id: str, max_trajectories: int = Query(50, ge=0, le=5000), _: User = Depends(get_current_user),
            db: Session = Depends(get_db)) -> dict:
    return _handle(lambda: service.get_run(db, run_id, max_trajectories))


@router.post("/runs/{run_id}/reproduce", status_code=201)
def reproduce(run_id: str, user: User = Depends(require_role("analista")), db: Session = Depends(get_db)) -> dict:
    return _handle(lambda: service.reproduce(db, user, run_id))


@router.get("/runs/{run_id}/report")
def report(run_id: str, format: Literal["md", "json"] = "md", user: User = Depends(get_current_user),
           db: Session = Depends(get_db)):
    out = _handle(lambda: service.report(db, user if user.role_key != "lector" else None, run_id, format))
    if format == "md":
        return PlainTextResponse(out, media_type="text/markdown; charset=utf-8",
                                 headers={"Content-Disposition": f'attachment; filename="rockfall_{run_id[:8]}.md"'})
    return out


@router.get("/compare")
def compare(a: str, b: str, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict:
    return _handle(lambda: service.compare(db, a, b))


class FractureIn(BaseModel):
    """Ensayo sobre una ladera SINTÉTICA plana (no un territorio real)."""
    pendiente_deg: float = Field(default=32.0, ge=5, le=60)
    altura_caida_m: float = Field(default=40.0, ge=0, le=200)
    masa_kg: float = Field(default=2000.0, ge=10, le=200_000)
    restitucion_normal: float = Field(default=0.4, ge=0.05, le=0.9)
    umbral_j_kg: float = Field(default=150.0, gt=0, le=10_000)
    fragmentos_min: int = Field(default=2, ge=2, le=12)
    fragmentos_max: int = Field(default=5, ge=2, le=12)
    perdida_fractura: float = Field(default=0.3, ge=0, lt=1)
    max_generaciones: int = Field(default=2, ge=0, le=4)
    semilla: int = Field(default=42, ge=0, le=1_000_000)


@router.post("/fracturamiento")
def fracture_trial(body: FractureIn, _: User = Depends(require_role("analista"))) -> dict:
    """FRACTURING NEURAL ROCKFALL sobre ladera sintética: trayectorias de cada pieza, fracturas y zona de depósito."""
    from app.core import jobs
    surf = terrain.plane_surface(120, 120, 5.0, slope_deg=body.pendiente_deg, z0=1000.0)
    cfg = rockfall.EngineConfig(mass_kg=body.masa_kg, g=9.81, restitution_n=body.restitucion_normal, mu_impact=0.2,
                                mu_roll=0.45, dt=0.01, t_max=60.0, v_stop=0.05, v_min_bounce=0.5, sample_dt=0.1)
    fc = fracturing.FractureConfig(umbral_j_kg=body.umbral_j_kg, fragmentos_min=body.fragmentos_min,
                                   fragmentos_max=body.fragmentos_max, perdida_fractura=body.perdida_fractura,
                                   max_generaciones=body.max_generaciones, semilla=body.semilla)
    try:
        with jobs.exclusive("FRACTURING NEURAL ROCKFALL (sintético)", estimate_mb=60):
            out = fracturing.simulate(surf, 300.0, 560.0, cfg, fc, h0=body.altura_caida_m, check_cancel=jobs.check_cancel)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except jobs.Busy as exc:
        raise HTTPException(409, str(exc)) from exc
    return out | {"terreno": {"tipo": "ladera sintética plana", "pendiente_deg": body.pendiente_deg,
                              "celda_m": 5.0, "tamano_m": [600, 600]}, "entrada": body.model_dump()}
