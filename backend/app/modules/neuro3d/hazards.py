"""NEURO 3D LAB · TERRITORIAL SCENARIO ENGINE: ciudad sintética y fenómenos simplificados (rejilla 64×64).

ESTADO CIENTÍFICO: ESCENARIO ILUSTRATIVO · NO CALIBRADO. Todo es sintético y reproducible por semilla.
- Los modelos son aproximaciones declaradas (masa concentrada por celda, autómata celular de flujo, llenado
  «bathtub», alcance por ángulo de Fahrböschung). No predicen cuándo ni si ocurrirá nada.
- Las medidas de mitigación tienen efectos PARAMÉTRICOS e HIPOTÉTICOS: no se asume que árboles, casas o muros
  detengan un evento; su efecto es el que declaran los parámetros y así se informa.
- El polvo es solo visual: no estima exposición respiratoria.
- El simulador científico de caída de rocas con DEM real (modules/simulator) no se modifica.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

N = 64              # celdas por lado
CELL_M = 10.0       # metros por celda (sintético)
G = 9.81
FRAMES = 40
STATUS = "SYNTHETIC / EXPERIMENTAL / NOT FIELD VALIDATED · ESCENARIO ILUSTRATIVO · NO CALIBRADO"
PHENOMENA = ("rockfall", "huayco", "inundacion", "deslizamiento", "polvo")
MEASURES = ("muro", "reforestacion", "reubicacion", "monitoreo")

DEFAULTS = {
    "rockfall": {"bloques": 40, "masa_t": 2.0, "friccion": 0.55, "resistencia_arboles": 0.25},
    "huayco": {"volumen_m3": 120000.0, "umbral_m": 0.15, "deposito": 0.06, "resistencia_arboles": 0.2},
    "inundacion": {"altura_m": 4.0},
    "deslizamiento": {"angulo_alcance": 0.45, "volumen_m3": 80000.0},
    "polvo": {"viento_m_s": 4.0, "direccion_deg": 90.0, "difusion_m2_s": 25.0, "emision": 1.0},
}
MUR0_ALTURA_M = 3.0          # muro hipotético
MUR0_CAPACIDAD_KJ = 500.0    # energía que el muro hipotético absorbe por bloque (parámetro declarado)


class HazardError(ValueError):
    pass


# ───────────── Ciudad sintética ─────────────
def _smooth_noise(rng: np.random.Generator, scale: int) -> np.ndarray:
    coarse = rng.random((N // scale + 2, N // scale + 2))
    y = np.linspace(0, coarse.shape[0] - 1.001, N)
    x = np.linspace(0, coarse.shape[1] - 1.001, N)
    yi, xi = np.floor(y).astype(int), np.floor(x).astype(int)
    fy, fx = (y - yi)[:, None], (x - xi)[None, :]
    a = coarse[yi][:, xi]
    b = coarse[yi][:, xi + 1]
    c = coarse[yi + 1][:, xi]
    d = coarse[yi + 1][:, xi + 1]
    return a * (1 - fx) * (1 - fy) + b * fx * (1 - fy) + c * (1 - fx) * fy + d * fx * fy


@dataclass
class City:
    seed: int
    h: np.ndarray            # altura del terreno (m)
    river: np.ndarray        # bool
    road: np.ndarray         # bool
    bridge: np.ndarray       # bool
    trees: np.ndarray        # bool
    fields: np.ndarray       # bool
    houses: list[dict]
    rock_source: list[tuple[int, int]]
    gully: list[tuple[int, int]]
    slide_source: list[tuple[int, int]]
    phase: float = 0.0


def river_row(x: int, rng_phase: float) -> float:
    return N * 0.62 + 3.0 * math.sin(x / 9.0 + rng_phase)


def build_city(seed: int = 7) -> City:
    rng = np.random.default_rng(seed)
    phase = float(rng.random() * 6.28)
    yy, xx = np.mgrid[0:N, 0:N]
    ry = np.array([river_row(x, phase) for x in range(N)])[None, :]
    d = yy - ry                                     # >0 al sur del río, <0 al norte (ladera)
    north = np.clip(-d, 0, None)
    south = np.clip(d, 0, None)
    # terraza de 8 celdas al pie de la ladera (donde se asienta el pueblo) y ladera empinada encima
    h = (2600.0 + 0.8 * north + 1.1 * np.clip(north - 8, 0, None) ** 1.55 + 0.35 * south ** 1.25
         + 14 * _smooth_noise(rng, 8) + 3 * _smooth_noise(rng, 3))
    river = np.abs(d) < 1.4
    h[river] -= 2.5
    # quebrada (cauce) que baja de la ladera norte hacia el pueblo
    gx = int(N * 0.62)
    gully = []
    for y in range(2, int(ry[0, gx]) - 1):
        x = gx + int(round(1.5 * math.sin(y / 5.0)))
        h[y, max(0, x - 1):x + 2] -= 6.0
        gully.append((y, x))
    road = (np.abs(d - 4) < 0.6) & ~river
    bridge = np.zeros_like(river)
    cx = N // 2
    road[:, cx] |= (yy[:, cx] > ry[0, cx] - 10) & (yy[:, cx] < ry[0, cx] + 12)
    bridge[:, cx] = road[:, cx] & river[:, cx]
    gy, gxx = np.gradient(h, CELL_M)
    slope = np.degrees(np.arctan(np.hypot(gy, gxx)))
    trees = (slope > 12) & (slope < 38) & ~river & ~road & (rng.random((N, N)) < 0.28)
    fields = (south > 14) & (slope < 6) & ~road & (rng.random((N, N)) < 0.6)
    houses = []
    for y in range(N):
        for x in range(N):
            near = -12 < d[y, x] < 12 and abs(d[y, x]) > 2.2
            if near and slope[y, x] < 14 and not road[y, x] and not trees[y, x] and (x + 2 * y) % 3 == 0 and rng.random() < 0.55:
                houses.append({"id": len(houses), "i": y, "j": x, "pisos": int(1 + rng.random() * 2)})
                trees[y, x] = False
                fields[y, x] = False
    rock_source = [(y, x) for y in range(3, 7) for x in range(int(N * 0.34), int(N * 0.44))]
    slide_source = [(y, x) for y in range(10, 18) for x in range(int(N * 0.12), int(N * 0.22))]
    return City(seed, h, river, road, bridge, trees, fields, houses, rock_source, gully, slide_source, phase)


def city_payload(c: City) -> dict:
    def cells(mask):
        ys, xs = np.nonzero(mask)
        return np.stack([ys, xs], 1).tolist()
    return {"n": N, "celda_m": CELL_M, "semilla": c.seed, "estado": STATUS,
            "alturas": np.round(c.h - c.h.min(), 1).tolist(), "rio": cells(c.river), "via": cells(c.road),
            "puente": cells(c.bridge), "arboles": cells(c.trees), "cultivos": cells(c.fields), "casas": c.houses,
            "fuentes": {"rockfall": c.rock_source[:6], "huayco": c.gully[:3], "deslizamiento": c.slide_source[:6]},
            "muro": np.argwhere(wall_cells(c)).tolist(),
            "procedencia": "Ciudad SINTÉTICA generada por NEUROAMBIENTAL IA (semilla reproducible). No representa un lugar real."}


# ───────────── Medidas (efectos paramétricos hipotéticos) ─────────────
def wall_cells(c: City) -> np.ndarray:
    """Muro hipotético entre la ladera y el pueblo (fila a 9 celdas al norte del río)."""
    m = np.zeros((N, N), bool)
    for x in range(N):
        y = int(round(river_row(x, c.phase) - 9))
        if 0 <= y < N:
            m[y, x] = True
    return m


def apply_measures(c: City, measures: list[str]) -> tuple[np.ndarray, np.ndarray, list[dict]]:
    """Devuelve (altura efectiva, árboles efectivos, casas activas)."""
    h, trees, houses = c.h.copy(), c.trees.copy(), list(c.houses)
    if "muro" in measures:
        h[wall_cells(c)] += MUR0_ALTURA_M
    if "reforestacion" in measures:        # se planta en parte de la ladera, nunca en el cauce de la quebrada
        rng = np.random.default_rng(c.seed + 555)
        channel = np.zeros((N, N), bool)
        for y, x in c.gully:
            channel[y, max(0, x - 1):x + 2] = True
        cand = ~c.river & ~c.road & ~channel & (np.arange(N)[:, None] < N * 0.45)
        trees |= cand & (rng.random((N, N)) < 0.5)
    return h, trees, houses


# ───────────── Fenómenos ─────────────
NB = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]


def _rockfall(c: City, p: dict, measures: list[str], rng) -> dict:
    _, trees, _ = apply_measures(c, measures)
    h = c.h          # la energía usa el terreno real: el muro no aporta altura, solo absorbe la energía declarada
    walls = wall_cells(c) if "muro" in measures else np.zeros((N, N), bool)
    m = p["masa_t"] * 1000
    paths, hits = [], np.zeros((N, N))
    srcs = c.rock_source
    for _ in range(int(p["bloques"])):
        y, x = srcs[int(rng.integers(len(srcs)))]
        e = 0.5 * m * (1 + 3 * rng.random()) ** 2
        path = [[y, x, float(h[y, x]), round(e / 1000, 1)]]
        for _step in range(120):
            cand = [(h[y + dy, x + dx], y + dy, x + dx) for dy, dx in NB if 0 <= y + dy < N and 0 <= x + dx < N]
            hz, ny, nx = min(cand)
            if hz >= h[y, x] and e < m * G * 2:
                break
            ds = CELL_M * (1.414 if ny != y and nx != x else 1.0)
            mu = p["friccion"] + (p["resistencia_arboles"] if trees[ny, nx] else 0.0)
            e += m * G * (h[y, x] - hz) - mu * m * G * ds
            if walls[ny, nx]:
                e -= MUR0_CAPACIDAD_KJ * 1000
            if e <= 0:
                break
            y, x = ny, nx
            hits[y, x] = max(hits[y, x], e / 1000)
            path.append([y, x, float(h[y, x]), round(e / 1000, 1)])
            if c.river[y, x]:
                break
        paths.append(path)
    return {"tipo": "trayectorias", "trayectorias": paths, "intensidad": hits,
            "modelo": "Masa concentrada por celda: energía = potencial − fricción·distancia (μ declarado); árboles añaden "
                      "resistencia PARAMÉTRICA; el muro absorbe una energía declarada por bloque. Sin rebotes ni rotación."}


def _flow(c: City, p: dict, measures: list[str], rng) -> dict:
    h, trees, _ = apply_measures(c, measures)
    depth = np.zeros((N, N))
    deposit = np.zeros((N, N))
    gy, gx = c.gully[0]
    vol_cells = p["volumen_m3"] / (CELL_M ** 2)
    frames, peak = [], np.zeros((N, N))
    for t in range(FRAMES * 3):
        if t < 15:
            depth[gy, max(0, gx - 1):gx + 2] += vol_cells / 45
        surf = h + depth + deposit
        new = depth.copy()
        ys, xs = np.nonzero(depth > p["umbral_m"])
        for y, x in zip(ys, xs, strict=True):
            drops = []
            for dy, dx in NB:
                ny, nx = y + dy, x + dx
                if 0 <= ny < N and 0 <= nx < N and surf[ny, nx] < surf[y, x]:
                    drops.append((surf[y, x] - surf[ny, nx], ny, nx))
            if not drops:
                continue
            tot = sum(d[0] for d in drops)
            move = min(depth[y, x] - p["umbral_m"], tot / 2) * (0.7 if trees[y, x] else 0.8)
            for dz, ny, nx in drops:
                share = move * dz / tot
                new[y, x] -= share
                new[ny, nx] += share
        settle = new * p["resistencia_arboles"] * 0.05 * trees
        new -= settle
        deposit += settle + new * p["deposito"] * 0.2
        new *= (1 - p["deposito"] * 0.2)
        new[c.river] *= 0.6          # el río evacua parte del flujo
        depth = np.clip(new, 0, None)
        peak = np.maximum(peak, depth + deposit)
        if t % 3 == 0:
            ys, xs = np.nonzero(depth + deposit > 0.05)
            frames.append([[int(y), int(x), round(float(depth[y, x] + deposit[y, x]), 2)] for y, x in zip(ys, xs, strict=True)])
    return {"tipo": "flujo", "fotogramas": frames, "intensidad": peak,
            "modelo": "Autómata celular de flujo con umbral de movilidad y tasa de depósito declarados; reparto por "
                      "pendiente de la superficie libre; árboles frenan de forma PARAMÉTRICA. No es un modelo reológico."}


def _flood(c: City, p: dict, measures: list[str], rng) -> dict:
    h, _, _ = apply_measures(c, measures)
    base = float(np.median(c.h[c.river]))
    frames, peak = [], np.zeros((N, N))
    for f in range(FRAMES):
        level = base + p["altura_m"] * min(1.0, (f + 1) / (FRAMES * 0.6))
        wet = np.zeros((N, N), bool)
        stack = [tuple(v) for v in np.argwhere(c.river)]
        for y, x in stack:
            wet[y, x] = True
        while stack:
            y, x = stack.pop()
            for dy, dx in NB[1::2]:
                ny, nx = y + dy, x + dx
                if 0 <= ny < N and 0 <= nx < N and not wet[ny, nx] and h[ny, nx] < level:
                    wet[ny, nx] = True
                    stack.append((ny, nx))
        depth = np.where(wet, np.clip(level - h, 0, None), 0)
        peak = np.maximum(peak, depth)
        ys, xs = np.nonzero(depth > 0.05)
        frames.append([[int(y), int(x), round(float(depth[y, x]), 2)] for y, x in zip(ys, xs, strict=True)])
    return {"tipo": "flujo", "fotogramas": frames, "intensidad": peak,
            "modelo": "Llenado «bathtub» conectado al cauce hasta una cota declarada. Sin hidráulica (caudal ni velocidad)."}


def _landslide(c: City, p: dict, measures: list[str], rng) -> dict:
    h, trees, _ = apply_measures(c, measures)
    src = np.array(c.slide_source)
    top = float(h[src[:, 0], src[:, 1]].max())
    ratio = p["angulo_alcance"] + (0.05 if "reforestacion" in measures else 0.0)
    cells = [tuple(s) for s in src]
    frames, reached = [], np.zeros((N, N))
    for f in range(FRAMES):
        moved = []
        for y, x in cells:
            cand = [(h[y + dy, x + dx], y + dy, x + dx) for dy, dx in NB if 0 <= y + dy < N and 0 <= x + dx < N]
            hz, ny, nx = min(cand)
            run = math.hypot(ny - src[:, 0].mean(), nx - src[:, 1].mean()) * CELL_M
            if hz < h[y, x] and (top - hz) / max(run, 1) >= ratio:
                moved.append((ny, nx))
            else:
                moved.append((y, x))
        cells = moved
        for y, x in cells:
            reached[y, x] = max(reached[y, x], 3.0)
        frames.append([[int(y), int(x), 3.0] for y, x in set(cells)])
    return {"tipo": "flujo", "fotogramas": frames, "intensidad": reached,
            "modelo": "Alcance limitado por el ángulo de Fahrböschung (H/L declarado) siguiendo la máxima pendiente. "
                      "Sin mecánica de suelos ni factor de seguridad."}


def _dust_cloud(c: City, p: dict, measures: list[str], rng) -> dict:
    """Nube de polvo: advección por un viento uniforme + difusión (esquema explícito estable) desde la zona de
    deslizamiento. Concentración RELATIVA (0–1): sirve para ver hacia dónde va la nube, no para exposición respiratoria."""
    emission = p["emision"] * (0.7 if "reforestacion" in measures else 1.0)   # efecto paramétrico declarado
    a = math.radians(p["direccion_deg"])
    ux, uy = p["viento_m_s"] * math.sin(a), p["viento_m_s"] * math.cos(a)   # 0° = hacia el norte (filas +), 90° = este
    k = p["difusion_m2_s"]
    dt = 0.2 * min(CELL_M / max(abs(ux), abs(uy), 1e-6), CELL_M ** 2 / max(4 * k, 1e-6))   # estabilidad (CFL y difusión)
    src = np.array(c.slide_source)
    conc, peak, frames = np.zeros((N, N)), np.zeros((N, N)), []
    steps = 6
    for _ in range(FRAMES):
        for _ in range(steps):
            conc[src[:, 0], src[:, 1]] += emission * dt * 0.05
            gx = np.zeros_like(conc); gy = np.zeros_like(conc)
            # contra corriente (upwind) según el signo del viento
            gx[:, 1:-1] = (conc[:, 1:-1] - conc[:, :-2]) / CELL_M if ux >= 0 else (conc[:, 2:] - conc[:, 1:-1]) / CELL_M
            gy[1:-1, :] = (conc[1:-1, :] - conc[:-2, :]) / CELL_M if uy >= 0 else (conc[2:, :] - conc[1:-1, :]) / CELL_M
            lap = np.zeros_like(conc)
            lap[1:-1, 1:-1] = (conc[2:, 1:-1] + conc[:-2, 1:-1] + conc[1:-1, 2:] + conc[1:-1, :-2] - 4 * conc[1:-1, 1:-1]) / CELL_M ** 2
            conc = np.clip(conc - dt * (ux * gx + uy * gy) + dt * k * lap, 0, None)
            conc[[0, -1], :] = 0; conc[:, [0, -1]] = 0          # la nube sale del recorte por los bordes
        peak = np.maximum(peak, conc)
        top = conc.max()
        if top > 0:
            ys, xs = np.nonzero(conc > 0.05 * top)
            order = np.argsort(-conc[ys, xs])[:600]
            frames.append([[int(ys[i]), int(xs[i]), round(float(conc[ys[i], xs[i]] / top), 3)] for i in order])
        else:
            frames.append([])
    rel = peak / peak.max() if peak.max() > 0 else peak
    return {"tipo": "flujo", "fotogramas": frames, "intensidad": rel,
            "modelo": "Advección-difusión 2D de una concentración relativa con viento uniforme declarado; sin "
                      "topografía, estabilidad atmosférica ni tamaño de partícula. Solo ilustrativo."}


def _exposure(c: City, phen: str, inten: np.ndarray, houses: list[dict]) -> list[dict]:
    thr = {"rockfall": (100.0, 10.0), "huayco": (1.0, 0.3), "inundacion": (1.0, 0.3), "deslizamiento": (2.0, 0.5),
           "polvo": (0.3, 0.1)}[phen]
    out = []
    for hs in houses:
        y, x = hs["i"], hs["j"]
        v = float(inten[y, x])
        near = float(inten[max(0, y - 1):y + 2, max(0, x - 1):x + 2].max())
        cat = "alta" if v >= thr[0] else "intermedia" if v >= thr[1] or near >= thr[0] else "baja"
        out.append({"id": hs["id"], "i": y, "j": x, "categoria": cat, "valor": round(v, 2)})
    return out


def _dust(sim: dict, phen: str) -> list[list]:
    if phen == "rockfall":
        return [[p[-1][0], p[-1][1], min(1.0, p[-1][3] / 500)] for p in sim["trayectorias"] if len(p) > 1]
    if phen == "polvo" and sim["fotogramas"]:
        return [[y, x, v] for y, x, v in sim["fotogramas"][-1][:200]]
    if phen == "deslizamiento" and sim["fotogramas"]:
        return [[y, x, 0.6] for y, x, _ in sim["fotogramas"][-1][:80]]
    return []


def simulate(phen: str, params: dict | None = None, measures: list[str] | None = None, seed: int = 7) -> dict:
    if phen not in PHENOMENA:
        raise HazardError(f"Fenómeno desconocido. Use: {', '.join(PHENOMENA)}.")
    measures = [m for m in (measures or []) if m in MEASURES]
    p = {**DEFAULTS[phen], **{k: float(v) for k, v in (params or {}).items() if k in DEFAULTS[phen]}}
    if any(v < 0 for v in p.values()):
        raise HazardError("Los parámetros no pueden ser negativos.")
    p["bloques"] = min(int(p.get("bloques", 0)), 80) if phen == "rockfall" else p.get("bloques")
    c = build_city(seed)
    rng = np.random.default_rng(seed + 101)
    sim = {"rockfall": _rockfall, "huayco": _flow, "inundacion": _flood, "deslizamiento": _landslide,
           "polvo": _dust_cloud}[phen](c, p, measures, rng)
    houses = [h for h in c.houses]
    excluded = []
    if "reubicacion" in measures:       # cambio de uso del suelo: se retiran las casas expuestas en el escenario base
        base = simulate(phen, params, [m for m in measures if m != "reubicacion"], seed)
        excluded = [e["id"] for e in base["exposicion"] if e["categoria"] == "alta"]
        houses = [h for h in houses if h["id"] not in excluded]
    exp = _exposure(c, phen, sim.pop("intensidad"), houses)
    counts = {k: sum(e["categoria"] == k for e in exp) for k in ("alta", "intermedia", "baja")}
    counts["no_evaluada"] = 0
    notes = []
    if "monitoreo" in measures:
        notes.append("Monitoreo: no cambia la física del fenómeno ni la exposición de las estructuras; su posible "
                     "beneficio (alerta temprana a personas) no está modelado.")
    if "muro" in measures:
        notes.append(f"Muro HIPOTÉTICO de {MUR0_ALTURA_M} m (rockfall: absorbe {MUR0_CAPACIDAD_KJ:.0f} kJ por bloque): "
                     "valores declarados, sin diseño estructural ni validación.")
    if "reforestacion" in measures:
        notes.append("Reforestación: efecto PARAMÉTRICO (más resistencia o menor alcance); no se asume que los árboles detengan el evento.")
    return {"fenomeno": phen, "parametros": p, "medidas": measures, "semilla": seed, "estado": STATUS, **sim,
            "polvo": _dust(sim, phen), "polvo_nota": "El polvo es solo visual: no estima exposición respiratoria.",
            "exposicion": exp, "resumen": counts, "casas_reubicadas": excluded, "notas": notes,
            "criterio_exposicion": "Categorías relativas al escenario calculado según umbrales declarados por fenómeno; "
                                   "no son niveles de peligro certificados ni alertas oficiales."}


def compare(phen: str, params: dict | None, measure_sets: dict[str, list[str]], seed: int = 7) -> dict:
    rows = {}
    for name, ms in measure_sets.items():
        r = simulate(phen, params, ms, seed)
        rows[name] = {"medidas": r["medidas"], "resumen": r["resumen"], "reubicadas": len(r["casas_reubicadas"])}
    return {"fenomeno": phen, "semilla": seed, "estado": STATUS, "escenarios": rows,
            "nota": "Misma semilla y parámetros en todos los escenarios; las diferencias se deben solo a las medidas "
                    "declaradas. Una visualización no demuestra que un escenario sea seguro."}
