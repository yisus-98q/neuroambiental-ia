"""FRACTURING NEURAL ROCKFALL · fracturamiento REPRESENTATIVO sobre NEURO_ROCKFALL_ENGINE.

SYNTHETIC / EXPERIMENTAL / NOT FIELD VALIDATED. No es una predicción física validada: el umbral y la
distribución de tamaños son parámetros de escenario, no propiedades medidas de una roca.

Modelo (reproducible con la semilla):
- Cada bloque se simula con rockfall.simulate (masa concentrada, sin cambios en el motor).
- En el primer impacto cuya energía específica normal ½·vn² (J/kg) supere `umbral_j_kg`, el bloque se fractura:
  su trayectoria se corta en ese instante y nace un número de fragmentos con reparto de masa en ley de potencia
  (exponente `exponente_masas`); la suma de masas es EXACTAMENTE la masa del bloque.
- La energía cinética total de los fragmentos es la del bloque tras el impacto multiplicada por
  (1 − `perdida_fractura`): la fractura disipa energía y nunca la crea. Cada fragmento sale con la dirección del
  bloque girada un ángulo aleatorio en el plano horizontal (± `dispersion_deg`).
- Se repite por generaciones hasta `max_generaciones`, `max_fragmentos` o masa < `masa_min_kg`.
"Neural": la red sustituta que aprenda de estas simulaciones NO está implementada todavía (ver descriptor).
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, replace

from app.modules.simulator import rockfall
from app.modules.simulator.terrain import Surface

LABEL = "SYNTHETIC / EXPERIMENTAL / NOT FIELD VALIDATED"


@dataclass(frozen=True)
class FractureConfig:
    umbral_j_kg: float = 150.0          # energía específica normal del impacto que rompe el bloque
    fragmentos_min: int = 2
    fragmentos_max: int = 5
    exponente_masas: float = 1.5        # >1: pocos fragmentos grandes y varios pequeños
    perdida_fractura: float = 0.3       # fracción de energía cinética disipada al fracturar
    dispersion_deg: float = 25.0
    max_generaciones: int = 2
    max_fragmentos: int = 40
    masa_min_kg: float = 5.0
    semilla: int = 42

    def validate(self) -> None:
        checks = [(self.umbral_j_kg > 0, "umbral_j_kg debe ser > 0"),
                  (2 <= self.fragmentos_min <= self.fragmentos_max <= 12, "fragmentos: 2 ≤ mín ≤ máx ≤ 12"),
                  (0 < self.exponente_masas <= 5, "exponente_masas en (0, 5]"),
                  (0 <= self.perdida_fractura < 1, "perdida_fractura en [0, 1)"),
                  (0 <= self.dispersion_deg <= 90, "dispersion_deg en [0, 90]"),
                  (0 <= self.max_generaciones <= 4, "max_generaciones en [0, 4]"),
                  (1 <= self.max_fragmentos <= 200, "max_fragmentos en [1, 200]"),
                  (self.masa_min_kg > 0, "masa_min_kg debe ser > 0")]
        bad = [m for ok, m in checks if not ok]
        if bad:
            raise ValueError("Parámetros de fracturamiento inválidos: " + "; ".join(bad))


def split_masses(mass: float, n: int, exponent: float, rnd: random.Random) -> list[float]:
    """Reparto en ley de potencia; la suma es exactamente `mass` (el último absorbe el redondeo)."""
    w = [rnd.random() ** exponent + 1e-9 for _ in range(n)]
    s = sum(w)
    out = [mass * x / s for x in w[:-1]]
    out.append(mass - sum(out))
    return sorted(out, reverse=True)


def _cut(tr: rockfall.Trajectory, t_cut: float) -> rockfall.Trajectory:
    k = next((i for i, t in enumerate(tr.t) if t > t_cut), len(tr.t))
    k = max(k, 1)
    out = rockfall.Trajectory(mass_kg=tr.mass_kg)
    for name in ("t", "x", "y", "z", "speed", "mode"):
        setattr(out, name, getattr(tr, name)[:k])
    out.impacts = [im for im in tr.impacts if im["t"] <= t_cut]
    out.end_reason, out.steps = "fracturado", tr.steps
    out.path_length_m = sum(math.dist((out.x[i], out.y[i], out.z[i]), (out.x[i + 1], out.y[i + 1], out.z[i + 1]))
                            for i in range(len(out.t) - 1))
    return out


def simulate(surf: Surface, x0: float, y0: float, cfg: rockfall.EngineConfig, fc: FractureConfig,
             h0: float = 0.0, check_cancel=None) -> dict:
    fc.validate()
    rnd = random.Random(fc.semilla)
    pieces: list[dict] = []
    fractures: list[dict] = []
    # cola: (id, padre, generación, masa, x, y, h0, velocidad inicial)
    queue = [("B0", None, 0, cfg.mass_kg, x0, y0, h0, (0.0, 0.0, 0.0))]
    while queue:
        pid, parent, gen, mass, x, y, h, v0 = queue.pop(0)
        if check_cancel:
            check_cancel()
        tr = rockfall.simulate(surf, x, y, replace(cfg, mass_kg=mass), v0=v0, h0=h, check_cancel=check_cancel)
        hit = None
        can_break = gen < fc.max_generaciones and mass / fc.fragmentos_min >= fc.masa_min_kg
        if can_break:
            hit = next((im for im in tr.impacts if 0.5 * im["vn_m_s"] ** 2 >= fc.umbral_j_kg), None)
        n = 0
        if hit is not None:
            n = rnd.randint(fc.fragmentos_min, fc.fragmentos_max)
            n = min(n, fc.max_fragmentos - len(pieces) - 1 - len(queue))   # tope de piezas en total
            if n < 2:
                hit = None
        if hit is not None:
            tr = _cut(tr, hit["t"])
            i = len(tr.t) - 1
            # Velocidad tras el impacto: la del último punto muestreado antes del corte, en la dirección del recorrido.
            dx, dy = (tr.x[i] - tr.x[i - 1], tr.y[i] - tr.y[i - 1]) if i > 0 else (1.0, 0.0)
            heading = math.atan2(dy, dx)
            e_after = 0.5 * mass * hit["v_despues_m_s"] ** 2
            e_frag = e_after * (1 - fc.perdida_fractura)
            masses = split_masses(mass, n, fc.exponente_masas, rnd)
            # Todas con la misma rapidez: Σ ½·mᵢ·v² = e_frag  ⇒  v = √(2·e_frag / m).
            v = math.sqrt(2 * e_frag / mass) if mass > 0 else 0.0
            kids = []
            for k, mk in enumerate(masses):
                ang = heading + math.radians(rnd.uniform(-fc.dispersion_deg, fc.dispersion_deg))
                cid = f"{pid}.{k + 1}"
                kids.append(cid)
                queue.append((cid, pid, gen + 1, mk, hit["x"], hit["y"], 0.05,
                               (v * math.cos(ang), v * math.sin(ang), 0.0)))
            fractures.append({"bloque": pid, "generacion": gen, "t_s": hit["t"], "x": hit["x"], "y": hit["y"],
                              "energia_especifica_j_kg": round(0.5 * hit["vn_m_s"] ** 2, 2),
                              "energia_antes_kj": round(e_after / 1000, 3),
                              "energia_fragmentos_kj": round(e_frag / 1000, 3),
                              "fragmentos": kids, "masas_kg": [round(m, 3) for m in masses]})
        s = tr.summary()
        pieces.append({"id": pid, "padre": parent, "generacion": gen, "masa_kg": round(mass, 6),
                       "fracturado": hit is not None, "resumen": s,
                       "deposito": None if hit is not None else {"x": round(tr.x[-1], 2), "y": round(tr.y[-1], 2)},
                       "trayectoria": [[round(tr.t[i], 3), round(tr.x[i], 2), round(tr.y[i], 2), round(tr.z[i], 2),
                                        round(tr.speed[i], 3)] for i in range(len(tr.t))]})
    finals = [p for p in pieces if not p["fracturado"]]
    deps = [p["deposito"] for p in finals]
    return {
        "etiqueta": LABEL,
        "aviso": "Fracturamiento representativo con parámetros de escenario: no es una predicción física validada.",
        "configuracion": fc.__dict__, "fracturas": fractures, "piezas": pieces,
        "balance": {"masa_inicial_kg": cfg.mass_kg, "masa_final_kg": round(sum(p["masa_kg"] for p in finals), 6),
                    "fragmentos_finales": len(finals),
                    "energia_creada_en_fracturas": any(f["energia_fragmentos_kj"] > f["energia_antes_kj"] + 1e-9
                                                       for f in fractures)},
        "zona_deposito": {"x_min": min(d["x"] for d in deps), "x_max": max(d["x"] for d in deps),
                          "y_min": min(d["y"] for d in deps), "y_max": max(d["y"] for d in deps)},
        "energia_max_kj": max(p["resumen"]["energia_max_kj"] for p in pieces),
    }
