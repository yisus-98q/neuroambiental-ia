from app.neurocore.base import ModuleDescriptor, cap

DESCRIPTOR = ModuleDescriptor(
    key="simulator",
    codename="NEURO 3D SIMULATOR",
    name="Simulador territorial 3D (caída de rocas)",
    version="0.1.0",
    description="Reconstrucción 3D del terreno real (vóxel y científica) y escenarios hipotéticos de caída de rocas "
                "con trazabilidad científica.",
    capabilities=[
        cap("escena_hibrida", "Escena 3D del DEM real en modo vóxel (InstancedMesh) y científico (superficie y curvas "
            "de nivel), mismas coordenadas físicas; selección de punto sobre el terreno", implemented=True),
        cap("terreno_derivados", "Orientación, rugosidad y validación del DEM para simular"),
        cap("obstaculos", "Árboles, viviendas, vías y barreras con procedencia (OSM, WorldCover); sin efecto físico "
            "hasta que exista un modelo validado"),
        cap("motor_rockfall", "Motor de masa concentrada (lumped mass) con contacto, rebote y fricción en unidades SI"),
        cap("trayectorias_multiples", "Trayectorias con dispersión reproducible (semilla) y análisis de alcance"),
        cap("comparacion_escenarios", "Comparación de escenarios A–D con parámetros constantes declarados"),
        cap("informes", "Informe por simulación con datos, parámetros, supuestos y estado científico"),
    ],
    dependencies=["neurodata", "neuro3d", "terrain"],
    inputs=["DEM Copernicus GLO-30 (NEURODATA)"],
    outputs=["escena 3D navegable"],
    possible_errors=["sin_dem", "webgl_no_disponible"],
    limitations=[
        "Con el DEM disponible (≈30 m) toda simulación será un ESCENARIO NO CALIBRADO: los estudios de caída de rocas "
        "usan DEM de 1–5 m.",
        "No hay datos locales de calibración (coeficientes de restitución y fricción) ni trayectorias observadas.",
        "El motor no predice cuándo ni si se desprenderá una roca: calcula consecuencias de un desprendimiento supuesto.",
    ],
    keywords=["simulador", "rockfall", "caida", "rocas", "voxel", "trayectoria", "3d", "bloque", "desprendimiento"],
    api_prefix="/api/neuro3d",
)
