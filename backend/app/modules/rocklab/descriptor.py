from app.neurocore.base import ModuleDescriptor, cap

DESCRIPTOR = ModuleDescriptor(
    key="rocklab",
    codename="NEURO ROCK LAB",
    name="Laboratorio de Autoexperimentos GEO",
    group="especializado",
    version="0.1.0",
    description="Planifica, ejecuta y evalúa hasta 10.000 experimentos tabulares de susceptibilidad con datos "
                "reales, validación espacial y trazabilidad. Encuadre de multiverso/sensibilidad, no de leaderboard.",
    capabilities=[
        cap("datos_canonicos", "Construir datasets canónicos verificados contra el inventario INGEMMET, con "
            "manifiestos SHA-256 y unión de litología/geomorfología", implemented=True),
        cap("plan_multiverso", "Generar un plan determinista de 1.000 o 10.000 configuraciones únicas en bloques "
            "A–F, deduplicadas y validadas antes de ejecutar", implemented=True),
        cap("red_neuronal_mlp", "Comparar una red neuronal MLP (entrada → capa oculta → salida) bajo la misma "
            "validación espacial y el mismo control de fuga que los modelos tabulares", implemented=True),
        cap("ejecucion_secuencial", "Ejecutar la campaña de una en una, con checkpoints, pausa por memoria, "
            "reanudación y cancelación cooperativa", implemented=True),
        cap("validacion_espacial", "Validar con bloques espaciales, zona de exclusión, control de duplicados y "
            "referencia aleatoria solo comparativa", implemented=True),
        cap("metricas_completas", "Registrar AUC-ROC/PR, precisión, recall, especificidad, F1, balanced accuracy, "
            "Brier, matriz de confusión, calibración e IC por bootstrap de bloques", implemented=True),
        cap("informes_comparables", "Generar informes y comparaciones pareadas separando experimentos reales de "
            "sintéticos y marcando los no comparables", implemented=True),
        cap("api_panel", "Exponer la campaña en la API y el panel web"),
        cap("validacion_independiente", "Aportar una prueba independiente fuera del recorte de Huaraz"),
        cap("vision_rockfall", "Entrenar visión pesada de caídas de roca en este equipo"),
    ],
    dependencies=["neurodata", "neurotraining", "disasters"],
    inputs=["datasets canónicos v1/v2 derivados de NEURODATA", "inventario INGEMMET", "litología y geomorfología"],
    outputs=["plan de 1.000 o 10.000 experimentos", "registro SQLite", "métricas por pliegue",
             "informes y comparaciones"],
    possible_errors=["datos_insuficientes", "memoria_insuficiente", "campana_ya_en_curso", "configuracion_invalida",
                     "pliegues_con_una_sola_clase"],
    limitations=[
        "El inventario INGEMMET mezcla procesos (códigos 1100/1300/1500/1600/1700) y su diccionario oficial no "
        "está confirmado: llamar «caída de rocas» a los 181 eventos sería incorrecto.",
        "Las ausencias son pseudo-ausencias: «sin evento inventariado» no significa «sin peligro».",
        "No existe una prueba independiente fuera del recorte: ningún experimento declara un modelo validado.",
        "El NDVI es posterior a los eventos (posible fuga temporal) y solo se usa en ablación.",
        "Litología y geomorfología pueden ser circulares: se comparan con/sin y se declaran como sensibilidad.",
        "El equipo de 4 GB solo permite modelos tabulares pequeños, n_jobs=1 y ejecución secuencial.",
        "Los 1.000/10.000 experimentos son un análisis de multiverso: el «mejor» resultado no es un modelo validado.",
        "La MLP es una comparación más, no una prueba de que la red neuronal sea superior; con 33–68 eventos por "
        "proceso su capacidad predictiva es limitada y debe leerse junto al resto del multiverso.",
        "Los escenarios sintéticos se registran aparte y nunca se mezclan con las métricas reales.",
    ],
    keywords=["rocklab", "autoexperimento", "multiverso", "sensibilidad", "rockfall", "caida de rocas",
              "caída de rocas", "experimento", "1000 experimentos", "10000 experimentos",
              "red neuronal", "MLP", "susceptibilidad"],
    api_prefix=None,
)
