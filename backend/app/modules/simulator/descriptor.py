from app.neurocore.base import ModuleDescriptor, cap

DESCRIPTOR = ModuleDescriptor(
    key="simulator",
    codename="NEURO 3D SIMULATOR",
    name="Simulador territorial 3D (caída de rocas)",
    version="1.0.0",
    description="Reconstrucción 3D del terreno real (vóxel y científica) y escenarios hipotéticos de caída de rocas "
                "(modelo de masa concentrada) con trazabilidad científica.",
    capabilities=[
        cap("escena_hibrida", "Escena 3D del DEM real en modo vóxel (InstancedMesh) y científico (superficie y curvas "
            "de nivel), mismas coordenadas físicas; selección de punto sobre el terreno", implemented=True),
        cap("terreno_derivados", "Ventana física del DEM a resolución completa; pendiente, orientación, rugosidad (TRI) "
            "y curvatura; validación del DEM (CRS, resolución, faltantes, procedencia)", implemented=True),
        cap("obstaculos", "Viviendas, vías y muros (OpenStreetMap, ODbL) y cobertura arbórea (ESA WorldCover, CC BY 4.0) "
            "por recorte, con procedencia; SIN efecto físico", implemented=True),
        cap("motor_rockfall", "Motor de masa concentrada (lumped mass) en SI: vuelo exacto, contacto por bisección, "
            "restitución normal, fricción de Coulomb y rodadura; balance de energía", implemented=True),
        cap("trayectorias_multiples", "Trayectorias con dispersión reproducible (semilla), envolvente de alcance a la "
            "resolución del DEM, acumulación y exposición geométrica", implemented=True),
        cap("comparacion_escenarios", "Escenarios A–D con parámetros constantes declarados; barreras hipotéticas como "
            "ESCENARIO DE DISEÑO NO VALIDADO", implemented=True),
        cap("fracturing_neural_rockfall", "FRACTURING NEURAL ROCKFALL: fracturamiento representativo sobre el motor "
            "(umbral de energía específica de impacto, reparto de masa en ley de potencia, masa conservada, energía "
            "disipada, generaciones y zona de depósito). SYNTHETIC / EXPERIMENTAL / NOT FIELD VALIDATED", implemented=True),
        cap("fracturing_red_sustituta", "Red neuronal sustituta entrenada con simulaciones de fracturamiento (pendiente)"),
        cap("informes", "Informe Markdown/JSON por simulación con datos, parámetros, supuestos, resultados, "
            "incertidumbre y estado científico", implemented=True),
    ],
    dependencies=["neurodata", "neuro3d", "terrain"],
    inputs=["DEM Copernicus GLO-30 (NEURODATA)", "OpenStreetMap (Overpass, por recorte)",
            "ESA WorldCover 2021 (por recorte)", "Parámetros físicos con unidades y fuente"],
    outputs=["escena 3D navegable", "trayectorias", "zonas alcanzadas y de acumulación", "exposición geométrica",
             "informe por simulación", "escenario en NEURO PREDICTION (simulación)"],
    possible_errors=["sin_dem", "webgl_no_disponible", "parametros_incompletos", "dem_no_apto", "memoria_insuficiente",
                     "cancelado", "servicio_remoto_no_disponible"],
    limitations=[
        "Con el DEM disponible (≈30 m) toda simulación será un ESCENARIO NO CALIBRADO: los estudios de caída de rocas "
        "usan DEM de 1–5 m.",
        "No hay datos locales de calibración (coeficientes de restitución y fricción) ni trayectorias observadas.",
        "El motor no predice cuándo ni si se desprenderá una roca: calcula consecuencias de un desprendimiento supuesto.",
        "Masa concentrada: sin rotación ni forma en el contacto; los obstáculos no intervienen en la física.",
        "El fracturamiento es representativo (umbral y tamaños son parámetros de escenario), no una predicción física validada.",
    ],
    keywords=["simulador", "rockfall", "caida", "rocas", "roca", "voxel", "trayectoria", "bloque", "bloques",
              "desprendimiento"],
    api_prefix="/api/simulator",
)
