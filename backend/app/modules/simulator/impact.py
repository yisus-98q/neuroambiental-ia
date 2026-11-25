"""NEURO 3D SIMULATOR · Fase 6: trayectorias múltiples (dispersión reproducible) y NEURO_IMPACT_ANALYZER.

- La dispersión muestrea, con una SEMILLA, parámetros dentro de los rangos DECLARADOS (distribución uniforme) y
  el punto de inicio dentro de un círculo. La distribución usada se informa.
- La «frecuencia de paso» de una celda es la fracción de trayectorias SIMULADAS que la atraviesan. NO es una
  probabilidad: no hay un modelo probabilístico calibrado (ni de desprendimiento ni de alcance).
- Las zonas alcanzadas se dan A LA RESOLUCIÓN DEL DEM, nunca más finas.
- Exposición = la geometría de un elemento queda dentro de una celda alcanzada. No es daño ni riesgo: no hay
  modelo de vulnerabilidad.
"""
from __future__ import annotations

import math
from collections import defaultdict

import numpy as np

from app.modules.simulator import rockfall
from app.modules.simulator.params import block_volume_m3
from app.modules.simulator.terrain import Surface

MAX_POINTS_PER_TRAJ = 300

DISPERSABLE = ("densidad_kg_m3", "restitucion_normal", "friccion_impacto", "friccion_rodadura",
               "velocidad_inicial_m_s", "altura_inicial_m")


def sample_parameters(vals: dict, params: dict, n: int, seed: int, start_radius_m: float) -> list[dict]:
    """n conjuntos de valores. Solo varía lo que declara un «rango»; lo demás queda constante."""
    rng = np.random.default_rng(seed)
    out = []
    dims = [float(d) for d in vals["dimensiones_m"]]
    drng = (params.get("dimensiones_m") or {}).get("rango")
    for _ in range(n):
        v = dict(vals)
        for k in DISPERSABLE:
            r = (params.get(k) or {}).get("rango")
            if r is not None:
                v[k] = float(rng.uniform(r[0], r[1]))
        if drng is not None:
            s = float(rng.uniform(drng[0], drng[1])) / max(dims)
            v["dimensiones_m"] = [d * s for d in dims]
        v["volumen_m3"] = block_volume_m3(v["forma"], v["dimensiones_m"])
        v["masa_kg"] = v["volumen_m3"] * v["densidad_kg_m3"]
        rr, th = start_radius_m * math.sqrt(rng.uniform()), rng.uniform(0, 2 * math.pi)
        v["desplazamiento_inicio_m"] = [rr * math.sin(th), rr * math.cos(th)]
        out.append(v)
    return out


def distribution(samples: list[dict], params: dict, start_radius_m: float) -> dict:
    keys = [k for k in DISPERSABLE if (params.get(k) or {}).get("rango") is not None] + ["masa_kg"]
    out = {}
    for k in keys:
        a = np.array([s[k] for s in samples], dtype=float)
        out[k] = {"distribucion": "uniforme" if k != "masa_kg" else "derivada (forma·dimensiones·densidad)",
                  "rango_declarado": (params.get(k) or {}).get("rango"), "min": round(float(a.min()), 4),
                  "max": round(float(a.max()), 4), "media": round(float(a.mean()), 4),
                  "desviacion": round(float(a.std()), 4)}
    if (params.get("dimensiones_m") or {}).get("rango") is not None:
        out["dimensiones_m"] = {"distribucion": "uniforme (eje mayor, forma constante)",
                                "rango_declarado": params["dimensiones_m"]["rango"]}
    out["punto_inicio"] = {"distribucion": "uniforme en un círculo", "radio_m": start_radius_m}
    return out


def config_for(v: dict) -> rockfall.EngineConfig:
    return rockfall.EngineConfig(
        mass_kg=float(v["masa_kg"]), g=float(v["gravedad_m_s2"]), restitution_n=float(v["restitucion_normal"]),
        mu_impact=float(v["friccion_impacto"]), mu_roll=float(v["friccion_rodadura"]), dt=float(v["paso_tiempo_s"]),
        t_max=float(v["tiempo_maximo_s"]), v_stop=float(v["velocidad_parada_m_s"]),
        v_min_bounce=float(v["velocidad_min_rebote_m_s"]), sample_dt=float(v["muestreo_s"]))


def run_ensemble(surf: Surface, x0: float, y0: float, samples: list[dict], check_cancel=None,
                 progress=None) -> list[rockfall.Trajectory]:
    trs = []
    for i, v in enumerate(samples):
        if check_cancel:
            check_cancel()
        dx, dy = v["desplazamiento_inicio_m"]
        xs, ys = x0 + dx, y0 + dy
        if not surf.inside(xs, ys) or not math.isfinite(surf.height(xs, ys)):
            xs, ys = x0, y0
        v0 = rockfall.initial_velocity(surf, xs, ys, float(v["velocidad_inicial_m_s"]), v["direccion_inicial"])
        trs.append(rockfall.simulate(surf, xs, ys, config_for(v), v0=v0, h0=float(v["altura_inicial_m"]),
                                     check_cancel=check_cancel))
        if progress:
            progress((i + 1) / len(samples))
    return trs


def _densify(tr: rockfall.Trajectory, step_m: float):
    """Puntos intermedios (x, y, z, v) con separación horizontal ≤ step_m para rasterizar sin saltar celdas."""
    for k in range(len(tr.t)):
        if k == 0:
            yield tr.x[0], tr.y[0], tr.z[0], tr.speed[0]
            continue
        x0, y0, z0, v0 = tr.x[k - 1], tr.y[k - 1], tr.z[k - 1], tr.speed[k - 1]
        x1, y1, z1, v1 = tr.x[k], tr.y[k], tr.z[k], tr.speed[k]
        n = max(1, int(math.ceil(math.hypot(x1 - x0, y1 - y0) / step_m)))
        for s in range(1, n + 1):
            f = s / n
            yield x0 + f * (x1 - x0), y0 + f * (y1 - y0), z0 + f * (z1 - z0), v0 + f * (v1 - v0)


def analyze(surf: Surface, trs: list[rockfall.Trajectory], g: float) -> dict:
    """Envolvente de alcance por celda del DEM, acumulación, estadísticas y comprobaciones físicas."""
    n = len(trs)
    per_cell: dict[tuple[int, int], dict] = defaultdict(lambda: {"n": 0, "v": [], "e": [], "h": 0.0})
    stops: dict[tuple[int, int], int] = defaultdict(int)
    step = 0.5 * min(surf.dx, surf.dy)
    for tr in trs:
        seen: dict[tuple[int, int], tuple[float, float]] = {}
        for x, y, z, v in _densify(tr, step):
            if not surf.inside(x, y):
                continue
            c = surf.cell_of(x, y)
            h = z - surf.height(x, y)
            pv, ph = seen.get(c, (0.0, 0.0))
            seen[c] = (max(pv, v), max(ph, h))
        for c, (v, h) in seen.items():
            d = per_cell[c]
            d["n"] += 1
            d["v"].append(v)
            d["e"].append(0.5 * tr.mass_kg * v * v / 1000)
            d["h"] = max(d["h"], h)
        if tr.end_reason in ("detenido", "detenido_en_depresion") and surf.inside(tr.x[-1], tr.y[-1]):
            stops[surf.cell_of(tr.x[-1], tr.y[-1])] += 1
    cells = []
    for (i, j), d in per_cell.items():
        lon, lat = surf.to_lonlat((i + 0.5) * surf.dx, (j + 0.5) * surf.dy)
        v, e = np.array(d["v"]), np.array(d["e"])
        cells.append({"i": i, "j": j, "lon": round(lon, 7), "lat": round(lat, 7), "n": d["n"],
                      "frecuencia_paso": round(d["n"] / n, 4), "v_p50": round(float(np.median(v)), 2),
                      "v_p95": round(float(np.percentile(v, 95)), 2), "v_max": round(float(v.max()), 2),
                      "e_p95_kj": round(float(np.percentile(e, 95)), 2), "e_max_kj": round(float(e.max()), 2),
                      "altura_paso_max_m": round(d["h"], 2)})
    acc = []
    for (i, j), k in sorted(stops.items(), key=lambda kv: -kv[1]):
        lon, lat = surf.to_lonlat((i + 0.5) * surf.dx, (j + 0.5) * surf.dy)
        acc.append({"i": i, "j": j, "lon": round(lon, 7), "lat": round(lat, 7), "detenidos": k,
                    "fraccion": round(k / n, 4)})
    sums = [t.summary() for t in trs]
    reach = np.array([s["alcance_horizontal_m"] for s in sums])
    ang = np.array([s["angulo_alcance_deg"] for s in sums if s["angulo_alcance_deg"] is not None])
    vmax = np.array([s["velocidad_max_m_s"] for s in sums])
    emax = np.array([s["energia_max_kj"] for s in sums])
    imp = np.array([s["impactos"] for s in sums])
    motives: dict[str, int] = defaultdict(int)
    for s in sums:
        motives[s["motivo_fin"]] += 1

    def st(a: np.ndarray) -> dict | None:
        if a.size == 0:
            return None
        return {"min": round(float(a.min()), 2), "p50": round(float(np.median(a)), 2),
                "p95": round(float(np.percentile(a, 95)), 2), "max": round(float(a.max()), 2)}

    checks = {"energia_no_aumenta": all(rockfall.energy_gain_ok(t, g) for t in trs),
              "ganancia_energia_max_j": round(max(t.energy_gain_max_j for t in trs), 6),
              "penetracion_max_m": round(max(t.penetration_max_m for t in trs), 6),
              "sin_penetracion_grave": max(t.penetration_max_m for t in trs) <= 0.01,
              "valores_finitos": all(math.isfinite(v) for t in trs for v in t.speed),
              "correcciones_disipativas": int(sum(t.dissipative_corrections for t in trs))}
    return {
        "n_trayectorias": n,
        "celdas": cells, "acumulacion": acc[:200],
        "resolucion_celda_m": [round(surf.dx, 2), round(surf.dy, 2)],
        "resumen": {"motivos_fin": dict(motives), "alcance_horizontal_m": st(reach),
                    "angulo_alcance_deg": st(ang), "velocidad_max_m_s": st(vmax), "energia_max_kj": st(emax),
                    "impactos": st(imp.astype(float)), "celdas_alcanzadas": len(cells),
                    "area_alcanzada_km2": round(len(cells) * surf.dx * surf.dy / 1e6, 4)},
        "comprobaciones_fisicas": checks,
        "nota_frecuencia": "La «frecuencia de paso» es la fracción de trayectorias SIMULADAS que cruzan la celda, "
                           "condicionada a los supuestos del escenario. No es una probabilidad de alcance.",
    }


def trajectories_for_view(surf: Surface, trs: list[rockfall.Trajectory]) -> list[dict]:
    """Trayectorias en lon/lat/z con velocidad y energía, reducidas a ≤ MAX_POINTS_PER_TRAJ puntos."""
    out = []
    for k, tr in enumerate(trs):
        idx = np.unique(np.linspace(0, len(tr.t) - 1, min(len(tr.t), MAX_POINTS_PER_TRAJ)).round().astype(int))
        pts = []
        for i in idx:
            lon, lat = surf.to_lonlat(tr.x[i], tr.y[i])
            pts.append([round(lon, 7), round(lat, 7), round(tr.z[i], 2), round(tr.t[i], 3), round(tr.speed[i], 3),
                        round(0.5 * tr.mass_kg * tr.speed[i] ** 2 / 1000, 3)])
        imps = []
        for im in tr.impacts[:200]:
            lon, lat = surf.to_lonlat(im["x"], im["y"])
            imps.append({**{k2: v for k2, v in im.items() if k2 not in ("x", "y", "z")},
                         "lon": round(lon, 7), "lat": round(lat, 7), "z": round(im["z"], 2)})
        out.append({"id": k, "masa_kg": round(tr.mass_kg, 2), "puntos": pts, "impactos": imps, **tr.summary()})
    return out


# ---------------------------------------------------------------- exposición y barreras hipotéticas
def _geom_points(geom: dict, step_deg: float):
    t = geom.get("type")
    c = geom.get("coordinates")
    if t == "Point":
        yield c
    elif t in ("LineString", "MultiPoint"):
        yield from _line(c, step_deg)
    elif t in ("Polygon", "MultiLineString"):
        for ring in c:
            yield from _line(ring, step_deg)
    elif t == "MultiPolygon":
        for poly in c:
            for ring in poly:
                yield from _line(ring, step_deg)


def _line(coords, step_deg: float):
    for a, b in zip(coords, coords[1:]):
        n = max(1, int(math.ceil(math.hypot(b[0] - a[0], b[1] - a[1]) / step_deg)))
        for s in range(n + 1):
            f = s / n
            yield [a[0] + f * (b[0] - a[0]), a[1] + f * (b[1] - a[1])]
    if len(coords) == 1:
        yield coords[0]


def exposure(surf: Surface, cells: list[dict], features: list[dict]) -> list[dict]:
    """Elementos cuya geometría cae en una celda alcanzada (exposición geométrica, sin daño)."""
    by_cell = {(c["i"], c["j"]): c for c in cells}
    step = 0.5 * min(surf.dlon, surf.dlat)
    out = []
    for f in features:
        hit = None
        for lon, lat in _geom_points(f.get("geometry") or {}, step):
            x, y = surf.to_local(lon, lat)
            c = by_cell.get(surf.cell_of(x, y))
            if c and (hit is None or c["frecuencia_paso"] > hit["frecuencia_paso"]):
                hit = c
        if hit:
            p = f.get("properties") or {}
            out.append({"id": p.get("id"), "tipo": p.get("tipo"), "nombre": p.get("nombre"), "fuente": p.get("fuente"),
                        "confianza": p.get("confianza"), "simulado": bool(p.get("simulado")),
                        "frecuencia_paso_max": hit["frecuencia_paso"], "v_p95_m_s": hit["v_p95"],
                        "e_p95_kj": hit["e_p95_kj"], "altura_paso_max_m": hit["altura_paso_max_m"]})
    return out


def barrier_crossings(surf: Surface, trs: list[rockfall.Trajectory], barriers: list[dict]) -> list[dict]:
    """Para cada barrera HIPOTÉTICA (línea lon/lat con altura): trayectorias que cruzan su traza en planta y si lo
    hacen por debajo de su altura. La barrera NO entra en la física: es un análisis geométrico."""
    out = []
    step = 0.5 * min(surf.dx, surf.dy)
    for b in barriers:
        pts = [surf.to_local(lon, lat) for lon, lat in b["coordinates"]]
        h_b = float(b["altura_m"])
        crossings, below, e_at = 0, 0, []
        for tr in trs:
            prev = None
            for x, y, z, v in _densify(tr, step):
                if prev is not None:
                    hit = _seg_cross(prev[0], prev[1], x, y, pts)
                    if hit:
                        crossings += 1
                        h = z - surf.height(x, y) if surf.inside(x, y) else float("nan")
                        if math.isfinite(h) and h <= h_b:
                            below += 1
                        e_at.append(0.5 * tr.mass_kg * v * v / 1000)
                        break
                prev = (x, y)
        e = np.array(e_at) if e_at else None
        out.append({"nombre": b.get("nombre", "barrera hipotética"), "altura_m": h_b,
                    "trayectorias_que_cruzan": crossings, "cruzan_por_debajo_de_la_altura": below,
                    "energia_en_cruce_kj": None if e is None else
                    {"p50": round(float(np.median(e)), 2), "p95": round(float(np.percentile(e, 95)), 2),
                     "max": round(float(e.max()), 2)},
                    "etiqueta": "ESCENARIO DE DISEÑO NO VALIDADO",
                    "nota": "La barrera no se incluye en el cálculo físico: no se demuestra que detendría ningún bloque. "
                            "Compare la energía en el cruce con la capacidad certificada de un sistema real (p. ej. "
                            "ensayos ETAG 027/EAD 340059) antes de cualquier diseño."})
    return out


def _seg_cross(ax, ay, bx, by, poly) -> bool:
    for (cx, cy), (dx, dy) in zip(poly, poly[1:]):
        d = (bx - ax) * (dy - cy) - (by - ay) * (dx - cx)
        if d == 0:
            continue
        t = ((cx - ax) * (dy - cy) - (cy - ay) * (dx - cx)) / d
        u = ((cx - ax) * (by - ay) - (cy - ay) * (bx - ax)) / d
        if 0 <= t <= 1 and 0 <= u <= 1:
            return True
    return False
