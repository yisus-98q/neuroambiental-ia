from app.modules.neurosim.engine import LIMITATIONS as RAIN_LIMITATIONS
from app.modules.neurosim.events import LIMITATIONS as EVENT_LIMITATIONS
from app.neurocore.base import ModuleDescriptor, cap

DESCRIPTOR = ModuleDescriptor(
    key="neurosim",
    codename="NEURO TERRITORIAL SIMULATION ENGINE",
    group="simulacion",
    name="Simulación territorial (mundo de bloques)",
    version="0.3.0",
    api_prefix="/api/neurosim",
    description="Mundo 2,5D por capas y sectores (roca, tierra, arena, arcilla, cauce, vegetación) con lluvia, "
                "infiltración y flujo de agua superficial físico (local-inercial), con balance de masa verificado.",
    capabilities=[
        cap("mundo_por_capas", "Terreno por capas en sectores de 32×32 con materiales y vegetación (sintético, por semilla)", True),
        cap("lluvia_infiltracion", "Hietograma constante o triangular e infiltración a tasa Ks hasta saturar el suelo", True),
        cap("agua_superficial", "Flujo superficial local-inercial con Manning por material y balance de masa", True),
        cap("flujos_rapidos", "Aluvión y huayco con aguas someras completas (HLL, Chen y Noelle 2017) y Voellmy", True),
        cap("deslizamientos", "Estabilidad por talud infinito con saturación; el suelo inestable se moviliza", True),
        cap("erosion_sedimentos", "Erosión por exceso de cortante, transporte en suspensión, depósito y Exner", True),
        cap("viviendas_evacuacion", "Viviendas tradicionales (daño potencial ilustrativo), evacuación con umbrales para "
            "niños y adultos, escenarios A/B/C", True),
        cap("dem_real_e_ia", "Terreno desde DEM real y parámetros desde los modelos de IA (fase 7)", False),
    ],
    dependencies=["neurodata"],
    inputs=["semilla y tamaño del dominio", "intensidad (mm/h) y duración de la lluvia", "hietograma", "contorno"],
    outputs=["mundo por sectores", "fotogramas de profundidad de agua (cm)", "máximos de profundidad y velocidad",
             "serie temporal", "balance de masa"],
    possible_errors=["dominio_fuera_del_perfil", "parametro_invalido", "trabajo_en_curso", "memoria_insuficiente"],
    limitations=list(dict.fromkeys(RAIN_LIMITATIONS + EVENT_LIMITATIONS)),
    keywords=["lluvia", "agua", "escorrentia", "inundacion", "bloques", "voxel", "mundo", "simulacion territorial",
              "aluvion", "huayco", "deslizamiento", "erosion", "laguna"],
)
