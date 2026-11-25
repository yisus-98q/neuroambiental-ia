"""NEURO_SIMULATION_VALIDATOR · parámetros físicos con unidades explícitas y estado científico.

Reglas (misión 2.2, §5.1, §5.3 y §11):
- Todo parámetro llega como {"valor", "unidad", "fuente", "tipo_fuente"}. NO hay valores por defecto ocultos: si
  falta un parámetro indispensable, un escenario científico NO se ejecuta.
- Los rangos de la literatura que ofrece la interfaz están etiquetados como SUPUESTO EXPERIMENTAL, con su
  referencia, y son editables. No se asigna un coeficiente a un tipo de roca sin evidencia.
- La demostración (modo «demostracion») rellena lo que falte con el preset publicado, lo lista y lo etiqueta como
  DEMOSTRACIÓN · ESCENARIO NO CALIBRADO.
"""
from __future__ import annotations

import hashlib
import json
import math
from copy import deepcopy

ENGINE_VERSION = "rockfall-lumped-mass 1.0.0"

SOURCE_TYPES = ("usuario", "literatura", "medicion", "calibracion", "constante")
SHAPES = {"esfera": 1, "cubo": 1, "elipsoide": 3}

# clave: (unidad exigida, mínimo físico, máximo físico, descripción)
PHYSICAL: dict[str, tuple[str, float, float, str]] = {
    "densidad_kg_m3": ("kg/m3", 1000.0, 3500.0, "Densidad del bloque"),
    "restitucion_normal": ("adimensional", 0.0, 1.0, "Coeficiente de restitución normal Rn = −v'n/vn"),
    "friccion_impacto": ("adimensional", 0.0, 2.0, "Coeficiente de fricción de Coulomb durante el impacto (μi)"),
    "friccion_rodadura": ("adimensional", 0.0, 2.0, "Coeficiente de resistencia a la rodadura/deslizamiento "
                                                    "(μr = tan φr)"),
    "gravedad_m_s2": ("m/s2", 9.7, 9.9, "Aceleración de la gravedad"),
    "velocidad_inicial_m_s": ("m/s", 0.0, 40.0, "Módulo de la velocidad inicial"),
    "altura_inicial_m": ("m", 0.0, 200.0, "Altura del centro del bloque sobre el terreno al inicio"),
}
REQUIRED = ("forma", "dimensiones_m", *PHYSICAL.keys(), "direccion_inicial")

# Parámetros NUMÉRICOS del motor (también explícitos y en el informe).
NUMERIC: dict[str, tuple[str, float, float, str]] = {
    "paso_tiempo_s": ("s", 0.0005, 0.05, "Paso de integración"),
    "tiempo_maximo_s": ("s", 1.0, 600.0, "Tiempo máximo simulado por trayectoria"),
    "velocidad_parada_m_s": ("m/s", 0.01, 1.0, "Por debajo de esta velocidad, si la fricción retiene el bloque, "
                                               "se considera detenido"),
    "velocidad_min_rebote_m_s": ("m/s", 0.05, 3.0, "Velocidad normal de salida bajo la cual el bloque deja de "
                                                   "rebotar y pasa a rodar/deslizar"),
    "muestreo_s": ("s", 0.01, 2.0, "Intervalo de registro de la trayectoria"),
}

REFS = {
    "dorren2003": "Dorren, L.K.A. (2003). A review of rockfall mechanics and modelling approaches. "
                  "Progress in Physical Geography 27(1), 69–87.",
    "guzzetti2002": "Guzzetti, F., Crosta, G., Detti, R., Agliardi, F. (2002). STONE: a computer program for the "
                    "three-dimensional simulation of rock-falls. Computers & Geosciences 28(9), 1079–1093.",
}
LIT = "SUPUESTO EXPERIMENTAL · orden de magnitud citado en la literatura de revisión; verificar en la fuente y calibrar"


def _p(valor, unidad, fuente, tipo, rango=None) -> dict:
    d = {"valor": valor, "unidad": unidad, "fuente": fuente, "tipo_fuente": tipo}
    if rango is not None:
        d["rango"] = rango
    return d


def literature_preset() -> dict:
    """Preset ILUSTRATIVO para demostraciones (editable). Cada valor declara su fuente y su etiqueta."""
    lit = f"{LIT} ({REFS['dorren2003']}; {REFS['guzzetti2002']})"
    return {
        "parametros": {
            "forma": _p("esfera", "categoría", "Supuesto: forma equivalente para un modelo de masa concentrada", "usuario"),
            "dimensiones_m": _p([1.0], "m", "SUPUESTO EXPERIMENTAL: diámetro ilustrativo de 1 m (sin inventario de "
                                            "tamaños de bloque en la zona)", "usuario", [0.5, 1.5]),
            "densidad_kg_m3": _p(2650.0, "kg/m3", "SUPUESTO EXPERIMENTAL: densidad típica de rocas graníticas/"
                                                  "granodioríticas; sin ensayo local", "literatura", [2500.0, 2800.0]),
            "restitucion_normal": _p(0.35, "adimensional", lit, "literatura", [0.25, 0.45]),
            "friccion_impacto": _p(0.5, "adimensional", lit, "literatura", [0.3, 0.7]),
            "friccion_rodadura": _p(0.45, "adimensional", lit, "literatura", [0.35, 0.6]),
            "gravedad_m_s2": _p(9.81, "m/s2", "Constante física (valor estándar 9,80665 m/s² redondeado)", "constante"),
            "velocidad_inicial_m_s": _p(0.0, "m/s", "Supuesto: desprendimiento desde el reposo", "usuario", [0.0, 1.0]),
            "direccion_inicial": _p("pendiente", "azimut (°) o «pendiente»", "Dirección de máxima pendiente en el "
                                                                             "punto de inicio (derivada del DEM)", "usuario"),
            "altura_inicial_m": _p(0.0, "m", "Supuesto: el bloque parte apoyado en la superficie", "usuario"),
        },
        "numericos": {
            "paso_tiempo_s": _p(0.01, "s", "Parámetro numérico; verificado con la prueba de sensibilidad al paso", "constante"),
            "tiempo_maximo_s": _p(120.0, "s", "Parámetro numérico", "constante"),
            "velocidad_parada_m_s": _p(0.1, "m/s", "Parámetro numérico", "constante"),
            "velocidad_min_rebote_m_s": _p(0.5, "m/s", "Parámetro numérico", "constante"),
            "muestreo_s": _p(0.1, "s", "Parámetro numérico", "constante"),
        },
        "advertencia": "Todos los coeficientes de contacto de este preset son SUPUESTOS EXPERIMENTALES. Dependen del "
                       "material, la vegetación y el tamaño del bloque y deben calibrarse con trayectorias observadas.",
        "referencias": list(REFS.values()),
    }


class ParamError(ValueError):
    pass


def block_volume_m3(shape: str, dims: list[float]) -> float:
    if shape == "esfera":
        return math.pi / 6 * dims[0] ** 3
    if shape == "cubo":
        return dims[0] ** 3
    if shape == "elipsoide":
        return math.pi / 6 * dims[0] * dims[1] * dims[2]
    raise ParamError(f"Forma desconocida: {shape}")


def values(params: dict, numeric: dict) -> dict:
    """Diccionario plano de valores SI (tras validar). Incluye masa y volumen derivados."""
    v = {k: params[k]["valor"] for k in params}
    v.update({k: numeric[k]["valor"] for k in numeric})
    v["volumen_m3"] = block_volume_m3(v["forma"], [float(d) for d in v["dimensiones_m"]])
    v["masa_kg"] = v["volumen_m3"] * float(v["densidad_kg_m3"])
    return v


def _check_entry(key: str, entry, spec: tuple | None, issues: list[dict]) -> None:
    def bad(msg: str, sev: str = "bloqueante") -> None:
        issues.append({"parametro": key, "estado": sev, "detalle": msg})

    if not isinstance(entry, dict) or "valor" not in entry:
        bad("Falta el parámetro (se exige {valor, unidad, fuente, tipo_fuente}).")
        return
    if entry.get("tipo_fuente") not in SOURCE_TYPES:
        bad(f"tipo_fuente debe ser uno de {', '.join(SOURCE_TYPES)}.")
    if not str(entry.get("fuente", "")).strip():
        bad("Sin fuente documentada.", "advertencia")
    if spec is not None:
        unit, lo, hi, _ = spec
        if entry.get("unidad") != unit:
            bad(f"Unidad «{entry.get('unidad')}» incompatible: se exige «{unit}».")
            return
        val = entry["valor"]
        if not isinstance(val, (int, float)) or isinstance(val, bool) or not math.isfinite(val):
            bad("El valor debe ser numérico y finito.")
            return
        if not lo <= val <= hi:
            bad(f"Valor {val} fuera del rango físico admitido [{lo}, {hi}] {unit}.")
        rng = entry.get("rango")
        if rng is not None:
            if (not isinstance(rng, list) or len(rng) != 2 or not all(isinstance(x, (int, float)) for x in rng)
                    or rng[0] > rng[1] or rng[0] < lo or rng[1] > hi):
                bad(f"Rango de dispersión inválido {rng}: debe ser [mín, máx] dentro de [{lo}, {hi}].")


def validate(params: dict | None, numeric: dict | None, mode: str) -> dict:
    """Valida parámetros y devuelve {apto, parametros, numericos, rellenados, problemas}.
    En modo «demostracion» rellena lo que falte con el preset (y lo lista); en «cientifico» lo bloquea."""
    if mode not in ("cientifico", "demostracion"):
        raise ParamError("mode debe ser «cientifico» o «demostracion».")
    params, numeric = deepcopy(params or {}), deepcopy(numeric or {})
    preset = literature_preset()
    filled: list[str] = []
    if mode == "demostracion":
        for k in REQUIRED:
            if k not in params:
                params[k] = preset["parametros"][k]
                filled.append(k)
    for k in NUMERIC:
        if k not in numeric:
            numeric[k] = preset["numericos"][k]   # numéricos: siempre explícitos en el informe
            filled.append(k)
    issues: list[dict] = []
    for k in REQUIRED:
        if k not in params:
            issues.append({"parametro": k, "estado": "bloqueante", "detalle": "Parámetro indispensable ausente."})
            continue
        _check_entry(k, params[k], PHYSICAL.get(k), issues)
    unknown = sorted(set(params) - set(REQUIRED))
    for k in unknown:
        issues.append({"parametro": k, "estado": "bloqueante", "detalle": "Parámetro desconocido para este motor."})
    for k, spec in NUMERIC.items():
        _check_entry(k, numeric[k], spec, issues)
    # forma y dimensiones
    f = params.get("forma", {})
    if isinstance(f, dict) and "valor" in f and f["valor"] not in SHAPES:
        issues.append({"parametro": "forma", "estado": "bloqueante", "detalle": f"Forma admitida: {', '.join(SHAPES)}."})
    d = params.get("dimensiones_m", {})
    if isinstance(d, dict) and "valor" in d and isinstance(f, dict) and f.get("valor") in SHAPES:
        dims = d["valor"]
        n = SHAPES[f["valor"]]
        if d.get("unidad") != "m":
            issues.append({"parametro": "dimensiones_m", "estado": "bloqueante", "detalle": "Unidad exigida: m."})
        elif (not isinstance(dims, list) or len(dims) != n
              or not all(isinstance(x, (int, float)) and 0.05 <= x <= 20 for x in dims)):
            issues.append({"parametro": "dimensiones_m", "estado": "bloqueante",
                           "detalle": f"«{f['valor']}» exige {n} dimensión(es) entre 0,05 y 20 m."})
        rng = d.get("rango")
        if rng is not None and (not isinstance(rng, list) or len(rng) != 2 or not 0.05 <= rng[0] <= rng[1] <= 20):
            issues.append({"parametro": "dimensiones_m", "estado": "bloqueante",
                           "detalle": "Rango de dimensión inválido (factor de escala [mín, máx] en m del eje mayor)."})
    di = params.get("direccion_inicial", {})
    if isinstance(di, dict) and "valor" in di:
        dv = di["valor"]
        if not (dv == "pendiente" or (isinstance(dv, (int, float)) and not isinstance(dv, bool) and 0 <= dv < 360)):
            issues.append({"parametro": "direccion_inicial", "estado": "bloqueante",
                           "detalle": "Use «pendiente» o un azimut en grados [0, 360)."})
    if numeric.get("muestreo_s", {}).get("valor", 1) < numeric.get("paso_tiempo_s", {}).get("valor", 0):
        issues.append({"parametro": "muestreo_s", "estado": "bloqueante",
                       "detalle": "El intervalo de registro no puede ser menor que el paso de integración."})
    blocking = [i for i in issues if i["estado"] == "bloqueante"]
    return {"apto": not blocking, "parametros": params, "numericos": numeric, "rellenados": filled,
            "problemas": issues}


def scientific_state(params: dict, mode: str, dem_check: dict, has_barriers: bool,
                     calibration_record: str | None = None) -> dict:
    """Estado científico (§11) + etiquetas obligatorias. Nunca concede «VALIDADA» de forma automática."""
    labels: list[str] = []
    reasons: list[str] = []
    types = {k: (params.get(k) or {}).get("tipo_fuente") for k in PHYSICAL}
    if mode == "demostracion":
        state = "ESCENARIO HIPOTÉTICO"
        labels.append("DEMOSTRACIÓN")
        reasons.append("Modo demostración: parámetros ilustrativos rellenados o sin justificar.")
    elif any(not str((params.get(k) or {}).get("fuente", "")).strip() for k in REQUIRED):
        state = "ESCENARIO HIPOTÉTICO"
        reasons.append("Hay parámetros sin fuente documentada.")
    elif any(t == "calibracion" for t in types.values()) and calibration_record and not dem_check.get(
            "limita_a_no_calibrado"):
        state = "SIMULACIÓN CALIBRADA"
        reasons.append("Parámetros ajustados con el registro de calibración " + calibration_record + ".")
    else:
        state = "SIMULACIÓN EXPERIMENTAL"
        reasons.append("Parámetros con fuente documentada, sin calibración local.")
        if any(t == "calibracion" for t in types.values()):
            reasons.append("Se declararon parámetros de calibración, pero falta el registro de calibración o el DEM "
                           "no tiene resolución suficiente.")
    if state != "SIMULACIÓN CALIBRADA":
        labels.append("ESCENARIO NO CALIBRADO")
    if any(t == "literatura" for t in types.values()):
        labels.append("SUPUESTO EXPERIMENTAL")
    if has_barriers:
        labels.append("ESCENARIO DE DISEÑO NO VALIDADO")
    if dem_check.get("limita_a_no_calibrado"):
        reasons.append(f"DEM de ≈{dem_check.get('resolucion_m')} m: insuficiente para calibrar (se requieren 1–5 m).")
    reasons.append("«SIMULACIÓN VALIDADA BAJO ALCANCE DEFINIDO» exige contraste con eventos independientes "
                   "documentados; no hay trayectorias observadas en NEURODATA.")
    return {"estado_cientifico": state, "etiquetas": labels, "motivos": reasons,
            "aviso": "El motor calcula consecuencias condicionadas a un desprendimiento SUPUESTO; no predice cuándo "
                     "ni si ocurrirá."}


def canonical_sha256(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"),
                                     default=str).encode("utf-8")).hexdigest()
