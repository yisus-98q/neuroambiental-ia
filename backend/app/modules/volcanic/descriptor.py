from app.neurocore.base import ModuleDescriptor, cap

DESCRIPTOR = ModuleDescriptor(
    key="volcanic",
    codename="NEURO VOLCANO",
    name="Escenarios volcánicos (lahares)",
    group="simulacion",
    version="1.0.0",
    description="Zonas de inundación por lahares con el método semiempírico LAHARZ (Iverson et al., 1998) sobre el DEM "
                "real, con volúmenes de escenario explícitos y exposición del área construida.",
    capabilities=[
        cap("lahar_laharz", "Zonas de inundación anidadas por volumen (A = 0,05·V^2/3, B = 200·V^2/3) desde los cauces "
            "que salen del cono de energía H/L o desde puntos elegidos", implemented=True),
        cap("exposicion_urbana", "Área construida (ESA WorldCover clase 50) dentro de cada zona", implemented=True),
        cap("flujos_piroclasticos", "Flujos piroclásticos y caída de ceniza"),
    ],
    dependencies=["neurodata", "neuro3d"],
    inputs=["DEM Copernicus GLO-30 (NEURODATA)", "ESA WorldCover 2021 (opcional)", "Volúmenes de escenario (m³)"],
    outputs=["zonas de inundación por volumen", "inicios de lahar", "área construida expuesta"],
    possible_errors=["sin_dem", "ventana_invalida", "sin_cauces", "memoria_insuficiente", "cancelado"],
    limitations=[
        "Método semiempírico con dispersión de aproximadamente un orden de magnitud; no es un modelo físico del flujo.",
        "No predice erupciones ni lahares, ni su probabilidad, velocidad o tiempo de llegada.",
        "Volúmenes y H/L supuestos: contrastar con el mapa oficial de peligros del volcán (INGEMMET).",
    ],
    keywords=["volcan", "volcanes", "lahar", "lahares", "misti", "erupcion", "laharz", "huayco volcanico"],
    api_prefix="/api/volcanic",
)
