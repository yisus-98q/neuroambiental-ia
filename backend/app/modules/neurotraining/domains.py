"""NEURO TRAINING CORE · configuraciones por dominio.

Un solo motor (trainer.py + campañas) y perfiles por dominio que fijan buenas prácticas: tarea, división de
validación recomendada, algoritmos adecuados al tamaño típico de los datos, métrica principal y limitaciones.
Son PLANTILLAS: no traen datos ni afirman rendimiento. Las variables indicadas son ejemplos de nombres habituales.
"""
from __future__ import annotations

DOMAINS: dict[str, dict] = {
    "rockfall": {
        "nombre": "Caída de rocas (susceptibilidad)", "tarea": "clasificacion",
        "objetivo_ejemplo": "evento", "variables_ejemplo": ["pendiente", "rugosidad", "curvatura", "litologia_cod", "dist_falla_m"],
        "divisiones": ["espacial", "aleatorio"], "algoritmos": ["random_forest", "regresion_logistica"],
        "metrica": "f1_macro (y ROC-AUC)",
        "limitaciones": "Inventarios puntuales sin tamaño de bloque: no permiten calibrar alcance. Pseudoausencias deben "
                        "definirse fuera de zonas con evento. La división aleatoria sobreestima por autocorrelación espacial.",
    },
    "landslide": {
        "nombre": "Deslizamientos", "tarea": "clasificacion",
        "objetivo_ejemplo": "deslizamiento", "variables_ejemplo": ["pendiente", "ndvi", "precipitacion_mm", "litologia_cod", "dist_cauce_m"],
        "divisiones": ["espacial", "aleatorio"], "algoritmos": ["random_forest", "hist_gradient_boosting", "regresion_logistica"],
        "metrica": "f1_macro (y ROC-AUC)",
        "limitaciones": "Validar en bloques espaciales; la precipitación debe ser anterior al evento (evitar fuga temporal).",
    },
    "huayco": {
        "nombre": "Huaycos / flujos de detritos", "tarea": "clasificacion",
        "objetivo_ejemplo": "huayco", "variables_ejemplo": ["area_cuenca_km2", "pendiente_media", "precip_max_24h", "ndvi_cuenca"],
        "divisiones": ["espacial"], "algoritmos": ["random_forest", "regresion_logistica"],
        "metrica": "f1_macro",
        "limitaciones": "Pocos eventos por cuenca: preferir modelos simples y muchas semillas; no extrapolar a otras regiones.",
    },
    "environmental": {
        "nombre": "Ambiental (NDVI, cobertura)", "tarea": "regresion",
        "objetivo_ejemplo": "ndvi", "variables_ejemplo": ["precipitacion_mm", "temperatura_c", "altitud_m", "pendiente"],
        "divisiones": ["espacial", "aleatorio"], "algoritmos": ["random_forest", "ridge", "hist_gradient_boosting"],
        "metrica": "rmse (y R²)",
        "limitaciones": "Las series temporales deben dividirse por fecha si se predice el futuro.",
    },
    "terrain": {
        "nombre": "Terreno (DEM y derivados)", "tarea": "regresion",
        "objetivo_ejemplo": "valor", "variables_ejemplo": ["altitud_m", "pendiente", "orientacion", "tpi"],
        "divisiones": ["espacial"], "algoritmos": ["random_forest", "ridge"],
        "metrica": "rmse",
        "limitaciones": "Los derivados del DEM heredan su resolución (GLO-30 ≈ 30 m).",
    },
    "water": {
        "nombre": "Agua (caudal, nivel)", "tarea": "regresion",
        "objetivo_ejemplo": "caudal_m3s", "variables_ejemplo": ["precip_24h", "precip_72h", "nivel_previo_m", "area_cuenca_km2"],
        "divisiones": ["aleatorio"], "algoritmos": ["random_forest", "ridge", "hist_gradient_boosting"],
        "metrica": "rmse (y MAE)",
        "limitaciones": "Con datos en el tiempo, una división aleatoria filtra el futuro: use solo datos anteriores para entrenar.",
    },
    "construction": {
        "nombre": "Construcción (riesgos de obra)", "tarea": "clasificacion",
        "objetivo_ejemplo": "incidente", "variables_ejemplo": ["pendiente", "dist_cauce_m", "tipo_suelo_cod", "altura_talud_m"],
        "divisiones": ["aleatorio"], "algoritmos": ["random_forest", "regresion_logistica"],
        "metrica": "f1_macro",
        "limitaciones": "Datos de obra suelen ser pocos y heterogéneos; no sustituye estudios geotécnicos.",
    },
    "vision": {
        "nombre": "Visión (atributos extraídos de imágenes)", "tarea": "clasificacion",
        "objetivo_ejemplo": "clase", "variables_ejemplo": ["ndvi_medio", "brillo", "textura", "cambio_pct"],
        "divisiones": ["espacial", "aleatorio"], "algoritmos": ["random_forest", "mlp"],
        "metrica": "f1_macro",
        "limitaciones": "Entrena sobre atributos tabulares extraídos por NEUROVISION; no entrena redes convolucionales.",
    },
}


def public() -> list[dict]:
    return [{"clave": k, **v} for k, v in DOMAINS.items()]
