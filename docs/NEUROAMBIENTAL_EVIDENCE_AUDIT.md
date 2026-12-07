# NEUROAMBIENTAL IA — Auditoría de evidencia de la exposición (5 diapositivas)

**Fecha:** 2026-12-02 · **Commit:** `4626627` · **Modo:** solo lectura. No se modificó código, no se entrenó nada y no
se borró ningún archivo. Las cifras salen de scripts de lectura ejecutados hoy sobre:

- `data/rocklab/experiments/*.json`: resultados de ROCK LAB (no versionados, solo en este equipo).
- `datasets/rocklab/manifests/canonical_v1.json` (versionado).
- `data/neuroambiental.db`, abierta en modo solo lectura.
- `data/uploads/2026/11/d47196d8d9ad4b9cb6187b42de80f4e2.geojson`: inventario INGEMMET.
- `pytest --collect-only` y el log de la suite de hoy.

Los scripts de lectura usados están en el scratchpad de la sesión: `ev_experiments.py` y `ev_dataset.py`.

Estados: **VERIFICADO** · **PARCIALMENTE VERIFICADO** · **NO VERIFICADO** · **INCORRECTO**.

**Aclaración de alcance.** Todas las métricas de ROCK LAB son de **validación cruzada espacial interna**, dentro de
la misma zona (Huaraz–Callejón de Huaylas). **No son validación científica externa.** La única evaluación en zonas
geográficas distintas es la Misión 2.1 (§8). Tampoco esa está revisada por pares.

---

## 1. «Más de 1.500 experimentos» (diapositiva 4)

| Concepto | Cifra | Evidencia |
|---|---|---|
| Archivos de resultado | **1 569** | `data/rocklab/experiments/` (todos con AUC espacial) |
| Campaña `auto1000` | 1 000 (IDs `EXP-0001`…`EXP-1000`) | Ejecutados el 2026-11-25 entre 09:43 y 15:52 UTC; `reports/auto1000_informe.md`: «Planificados 1000 · Completados 1000 · Fallidos 0» |
| Piloto de `auto10000` | 569 (IDs `EXP-00001`…, 5 dígitos) | Ejecutados entre el 2026-11-30 20:17 y el 2026-12-01 02:25 UTC; el plan `plans/auto10000.json` tiene 10 000 experimentos, **ejecutados 569** |
| Reejecuciones idénticas | **61 pares** | Mismo `config_hash` y métricas idénticas entre `EXP-0001…` y `EXP-00001…`: el piloto repitió configuraciones de `auto1000` |
| Configuraciones distintas | **1 508** | `config_hash` únicos |
| Reales / sintéticos | 1 459 / 110 | `experiment.is_synthetic`; sintéticos: 5 escenarios × 22 (`etiquetas_mezcladas`, `ruido_gaussiano_5`, `faltantes_mcar_20`, `elevacion_mas_200`, `eventos_50`) |
| **Configuraciones reales distintas** | **1 398** | |
| Algoritmos (reales) | logistic 567 · random_forest 276 · decision_tree 222 · extra_trees 159 · mlp 105 · hist_gradient_boosting 97 · dummy_majority 16 · dummy_stratified 16 · gradient_boosting 1 | |
| Semillas | 42 (653), 43 (200), 142 (151), 242 (126), 342 (106), 442 (83) y otras | `experiment.seed` |
| Validación | Espacial en todos: 5 pliegues, zona de exclusión de 500 m; bloques 4 (1 464), 3 (53) o 5 (52); 195 además con referencia aleatoria | `experiment.validation` |
| Datasets | v1: 724 filas (181/543), 1 163 experimentos · v2: 702 filas (180/522), 406 | `experiment.dataset_version`, `dataset` |
| Checkpoints | `data/rocklab/checkpoints/` vacío; cada experimento queda en su JSON | |

**Limitaciones.**
- Si se cuentan experimentos distintos y reales, son **1 398**, no «más de 1.500».
- «9 algoritmos» incluye 2 líneas base que no aprenden (`dummy_*`) y `gradient_boosting`, con un solo experimento.
  Algoritmos que aprenden y tienen más de un experimento: **6**.
- Los resultados no están en Git (`data/rocklab/` está ignorado): solo existen en este equipo.

**Estado: PARCIALMENTE VERIFICADO.** 1 569 resultados es cierto. «Más de 1.500 experimentos» solo es cierto
contando repeticiones y escenarios sintéticos. «9 algoritmos» es cierto en nombre, pero 2 son líneas base.

## 2. «AUC 0,83, el mejor en su zona» (diapositiva 4)

| Campo | Valor |
|---|---|
| Experimento | **EXP-0359** (`data/rocklab/experiments/EXP-0359.json`), campaña `auto1000`, bloque B |
| Modelo | `extra_trees`: 100 árboles, max_depth 4, min_samples_leaf 10, `class_weight=balanced`, semilla 42 |
| Objetivo | Proceso **1300** del inventario (68 eventos frente a 543 pseudo-ausencias) |
| Variables | pendiente, elevación, curvatura, TPI, distancia a cauce y **geomorfología** |
| Dataset | v1 (724 filas), recorte −9,779/−77,749 a −9,283/−77,250 (Huaraz, Carhuaz, Recuay, Aija) |
| División | Espacial, 4 bloques, 5 pliegues, exclusión de 500 m |
| Métricas | **AUC 0,8304**, IC95 por bloques 0,764–0,890 · PR-AUC 0,342 (azar 0,111) · 5/5 pliegues válidos |
| Siguientes mejores | EXP-0085 (random_forest, proceso 1500, v2) 0,827 · EXP-0327 (extra_trees, 1300) 0,821. Los tres usan `geomorfologia` |

**Limitaciones.**
1. **Es el máximo entre 1 459 resultados**: elegir el mejor de muchos sobrestima el rendimiento esperado.
   La mediana de extra_trees es 0,719. El informe de la campaña lo advierte: «no es un modelo validado».
2. **Posible circularidad.** `canonical_v1.json` dice: «Litología/geomorfología: posible circularidad (depósitos
   cartografiados a partir de los eventos)». Los tres mejores resultados dependen de esa variable.
3. El significado del código 1300 **no está confirmado** por INGEMMET (`canonical_v1.json`, notas).
4. Es validación **interna** (misma zona). No hay prueba en una zona externa para este modelo.

**Estado: PARCIALMENTE VERIFICADO.** El número existe y es reproducible (semilla y `config_hash`). Presentado como
«mejor AUC» sin advertencias, sobrestima la capacidad real.

## 3. «0,55, AUC mediano de la red neuronal» (diapositiva 4)

| Campo | Valor |
|---|---|
| Experimentos incluidos | **105** resultados reales `algorithm = mlp` (se excluyen 3 sintéticos). Lista: `EXP-00020` a `EXP-00525` de 5 en 5 (102), más `EXP-03751`, `EXP-04405` y `EXP-06951`. Todos son del piloto `auto10000`, ninguno de `auto1000` |
| Cálculo | Mediana (`statistics.median`) de `metrics.espacial.auc` de esos 105 → **0,550**; mínimo 0,195, máximo 0,718 |
| Por objetivo | 1100: 0,455 (26) · 1300: 0,577 (27) · 1500: 0,574 (25) · TODOS: 0,566 (27) |
| Configuración | **103 de 105** usan la misma red: 1 capa de 64 neuronas, ReLU, Adam, lr 0,001, `early_stopping=True`. Las otras 2 tienen una configuración cada una |
| AUC < 0,5 (peor que el azar) | **37 de 103** |

**Limitaciones.**
- La cifra 0,55 es correcta como descripción.
- La explicación de la diapositiva y sus notas («con pocos datos, los modelos sencillos rinden más»; «el límite son los
  datos, no el algoritmo») **no está demostrada**. Hay una explicación alternativa probable: la red casi no se ajustó.
  Fue una sola configuración, con parada temprana sobre una clase positiva muy pequeña, y un tercio de las ejecuciones
  queda por debajo del azar. Eso indica que no aprendió o fue inestable, no una comparación justa.
- Los demás algoritmos se probaron con muchas más configuraciones.
- Comparar medianas que mezclan objetivos distintos es solo orientativo. Con el objetivo TODOS: mlp 0,566 frente a
  random_forest 0,736 y logistic 0,704.

**Estado:** la cifra está **VERIFICADA**. La interpretación causal está **NO VERIFICADA**.

## 4. «181 lugares donde hubo eventos (deslizamientos, caídas, flujos) y 543 sin ellos» (diapositiva 4)

| Campo | Hallazgo | Evidencia |
|---|---|---|
| Origen de los 181 | Inventario **INGEMMET**, consultado al servicio GEOCATMIN `SERV_PELIGROS_GEOLOGICOS` con el recorte −77,75/−9,78/−77,25/−9,28. Procedencia: «Licencia no declarada: uso interno» | `data_records` id `d47196d8…`, campo `provenance` |
| Geometría | 181 puntos (Huaraz 128, Carhuaz 28, Recuay 20, Aija 5) | GeoJSON, `NM_PROV` |
| Etiquetas | Códigos `TIP_PELIGRO` 1300 (68), 1500 (55), 1100 (33), 1600 (17), 1700 (8). **Significado no confirmado** por INGEMMET | `canonical_v1.json`, notas |
| Fechas | `FECHA`: **158 de 181 tienen 2007-02-05**, la fecha del estudio «Riesgo Geológico en la región Ancash» (`TIESTU_ANO`). Solo 23 tienen otra fecha (2018–2023). **No hay fecha fiable de cada evento** | GeoJSON |
| Los 543 | **Pseudo-ausencias aleatorias**: puntos a ≥ 300 m de cualquier evento y dentro del rango de elevación de los eventos (2 764–4 344 m), semilla 42. Proporción 3:1 | `data_records` id `781c44c2…`, `provenance` |
| Comprobaciones | 181/181 eventos coinciden con el inventario a ≤ 100 m; 0 ausencias a < 50 m de un evento; 0 filas duplicadas exactas; 0 coordenadas repetidas; **1 par de puntos a < 50 m**; 0 valores numéricos faltantes | `canonical_v1.json` (`counts`, `validation`), `processed/rocklab_v1.csv` |
| Uso | Latitud y longitud solo se usan para formar los bloques espaciales, nunca como variables | `canonical_v1.json`, notas |
| Variante v2 | 180 eventos / 522 pseudo-ausencias, usada en 406 experimentos | Resultados |

**Discrepancias.**
- «543 sin ellos» es **INCORRECTO**. Son puntos sin evento inventariado, elegidos al azar; no lugares comprobados sin
  eventos. El propio manifiesto lo dice: «"sin evento inventariado" no significa "sin peligro"».
- «(deslizamientos, caídas, flujos)» es una **interpretación no confirmada** de los códigos INGEMMET.

**Estado: PARCIALMENTE VERIFICADO.** Los números 181 y 543 son correctos. La descripción de los 543 es incorrecta y
la de los tipos de evento no está confirmada.

## 5. «Más de 400 pruebas automáticas superadas» (diapositiva 5)

| Conjunto | Recogidas | Pasan | Fallan | Omitidas | Evidencia |
|---|---|---|---|---|---|
| Backend (pytest, 45 archivos con pruebas) | 391 | **390** | 0 | 1 (`test_redes.py:72`, prevista: «solo sin PyTorch») | `pytest --collect-only`; log `D:\neuro_runtime\logs\auditoria_suite.log` (exit 0) |
| Frontend (`node --test`) | 23 | **23** | 0 | 0 | `simGeometry` 10 · `sphereStates` 5 · `voiceProviders` 8 |
| **Total** | 414 | **413** | 0 | 1 | |

Pruebas del backend por funcionalidad (número de pruebas por archivo):

- **Catálogo de predicciones (23):** neuroprediction 23
- **Simulación (91):** rockfall_engine 18, simulator 17, scenarios 14, neurosim_eventos 14, neurosim 8,
  neurosim_escenarios 8, escenarios 7, fracturing 5
- **Agente y voz (39):** agent 16, neurovoice 7, contexto 6, conocimiento 5, llm_voz 5 (incluye síntesis Piper real)
- **Datos y geoespacial (75):** terrain 12, disasters 12, environmental 10, neuro3d 10, neurodata 8, geo 7,
  territorial 7, terrain_vars 5, manifest 4
- **Entrenamiento y ROCK LAB (52):** rocklab 17, training 12, redes 8, campaigns 5, lab 5, jobmanager 5
- **Validación (7):** external_validation 4, validation_engine 3
- **Visión (15):** neurovision 12, vision_consolidation 3
- **Seguridad y núcleo (37):** auth 9, core 9, modules 9, integration 4, hardware 4, tls 2
- **Integraciones (19):** supabase 12, n8n 7
- **Otros módulos (33):** biodiversity 13, informe 8, construction 6, fases_pendientes 6
- Suma: 23 + 91 + 39 + 75 + 52 + 7 + 15 + 37 + 19 + 33 = **391**

Las pruebas usan BD temporales, y el LLM y el trabajador de fondo están desactivados (`tests/backend/conftest.py`).
No miden la calidad científica de los modelos.

**Estado: VERIFICADO.**

## 6. «Retoma el trabajo tras un apagón, sin repetirlo» (diapositiva 5)

**Mecanismo:**
- `backend/app/core/jobmanager.py`: tabla `jobs` (migración `e7b2c4d6f8a1`) con estado, intentos, registro y progreso.
- `recover()` en el arranque (`main.py`, evento `startup`): vuelve a poner en cola los trabajos reanudables y marca
  los demás como `interrupted`.
- Campañas: punto de control `experiment_campaigns.next_index`. `campaigns.close_orphans()` cierra como
  interrumpidas las ejecuciones que quedaron «en_proceso».

**Pruebas en el repositorio** (`tests/backend/test_jobmanager.py`):
- `test_training_runs_in_backend_and_survives_frontend`
- `test_recovery_after_restart`
- `test_job_without_result_is_not_completed`
- `test_queue_actions_and_priority`
- `test_campaign_job_resumes_without_duplicates`

Simulan el reinicio llamando a `recover()`, sin matar un proceso real. Hay más casos en `test_campaigns.py`
(pausa, reanudación, cancelación).

**Prueba con proceso real** (2026-12-02, script `restart_check.py`, BD de prueba `restart_test.db`; ambos en el
scratchpad, **no en el repositorio**). Releída hoy en solo lectura:

| Dato | Valor |
|---|---|
| Trabajo | `d4178bfa…`, `completed`, 2 intentos |
| Registro | «en cola» → «iniciando (intento 1)» → «servidor reiniciado: trabajo recuperado…» → «iniciando (intento 2)» → «completado» |
| Campaña | `next_index` 16/16 |
| Experimentos | 16 terminados con 16 índices únicos; **1 interrumpido (índice 4, estado `error`) que se volvió a ejecutar** |

**Limitaciones.**
- «Sin repetirlo» es cierto para los experimentos **terminados**. El que estaba en curso durante el apagón **se repite
  desde cero**.
- Un **entrenamiento individual** (fuera de una campaña) no tiene punto de control y se repite completo.
- La prueba con proceso real no forma parte de la suite y su BD es temporal.

**Estado: PARCIALMENTE VERIFICADO.**

## 7. Arquitectura: React, FastAPI, Python y base de datos (diapositiva 3)

| Afirmación | Evidencia | Estado |
|---|---|---|
| Interfaz React con MapLibre y Three.js | `frontend/package.json`: react ^19.3.1, maplibre-gl ^6.19.0, three ^0.187.0; 22 páginas en `frontend/src/pages` | VERIFICADO |
| Servidor Python con FastAPI, scikit-learn, NumPy, Rasterio, OpenCV | `backend/app/main.py`; imports: NumPy 41 archivos, Rasterio 11, scikit-learn 8, OpenCV 1 (`neurovision/processing.py`) | VERIFICADO |
| API | 175 rutas, 190 operaciones (OpenAPI de `app.main:app`) | VERIFICADO |
| Conexión entre capas | El frontend llama a `/api/...` (`services/api.ts`). En desarrollo, Vite redirige a `127.0.0.1:8000`; en producción, FastAPI sirve `frontend/dist` (`main.py`) | VERIFICADO |
| Base de datos | SQLite `data/neuroambiental.db`: 34 tablas, Alembic en `e7b2c4d6f8a1` | VERIFICADO |
| «Los trabajos siguen aunque cierres la página» | Hilo de trabajo en el servidor (`jobmanager.ensure_worker`); prueba `test_training_runs_in_backend_and_survives_frontend` | VERIFICADO (por prueba y diseño; no probado cerrando un navegador real) |
| Módulos listados (NEURODATA … asistente de voz) | `neurocore/registry.py`: 19 módulos registrados | VERIFICADO |
| «Funciona incluso en una laptop de 4 GB» (notas) | Suite y servidor ejecutados hoy en un equipo de 3,9 GB | VERIFICADO |
| «Voz femenina» (notas) | Piper `es_MX-claude-high`; F0 mediano medido 175 Hz. Inferido de la señal, no declarado por el autor | PARCIALMENTE VERIFICADO |

## 8. Otras afirmaciones de las diapositivas

| Diapositiva | Afirmación | Evidencia | Estado |
|---|---|---|---|
| 1 | Huaraz · Callejón de Huaylas | Recorte del dataset y provincias del inventario | VERIFICADO |
| 2 | Datos de Copernicus, Sentinel-2 e INGEMMET | `runs`: `dem` (teselas `Copernicus_DSM_COG_10_…`), `ndvi`; `data_records` del inventario | VERIFICADO |
| 2 | «Separa siempre lo observado, lo calculado y lo simulado» | `neuroprediction/ledger.py` (7 tipos disjuntos); `is_simulated` en `data_records` | VERIFICADO (por diseño) |
| 4 | Etiqueta «SYNTHETIC / EXPERIMENTAL / NOT FIELD VALIDATED» | `neuro3d/hazards.py` (`STATUS`) | VERIFICADO |
| 5 | «La validación detectó que la pendiente sola no predice en zonas nuevas» | `datasets/resultados/mision_2_1_validacion_externa_{N,E}.json`: pendiente AUC **0,430** (N, Carhuaz–Yungay, 160 eventos) y **0,464** (E, Callejón de Conchucos, 181 eventos); PR-AUC 0,225/0,239 frente al azar 0,25; protocolo prerregistrado en `docs/MISION_2_1_PROTOCOLO_VALIDACION_EXTERNA.md` | VERIFICADO. Es validación **geográfica externa** (entrena en A y evalúa en N y E), hecha por el propio proyecto y sin revisión por pares |
| 5 | No es alerta temprana, ni predicción, ni reemplazo de geólogos | Declaraciones de alcance, coherentes con el código (no hay modelo validado; `ai_models` = 0) | Coherente |

---

## Resumen de discrepancias con la exposición

| # | Diapositiva | Texto actual | Problema | Estado | Redacción propuesta |
|---|---|---|---|---|---|
| 1 | 4 | «181 lugares donde hubo eventos (deslizamientos, caídas, flujos) y **543 sin ellos**» | Los 543 son pseudo-ausencias aleatorias; los tipos de evento son una interpretación no confirmada de los códigos | **INCORRECTO** | «181 eventos del inventario INGEMMET y 543 puntos de control sin evento registrado» |
| 2 | 4 | «0,55 · red neuronal (mediana): rinde menos» + notas «con pocos datos, los modelos sencillos rinden más; el límite son los datos» | 103/105 ejecuciones usan una sola configuración y el 36 % queda por debajo del azar: es más probable un ajuste fallido que una conclusión sobre los datos | Cifra VERIFICADA; interpretación **NO VERIFICADA** | «0,55: la red neuronal probada (una configuración) no superó a los modelos sencillos» |
| 3 | 4 | «0,83 · mejor AUC en su zona» | Máximo entre 1 459 resultados; usa geomorfología (posible circularidad); validación interna | PARCIALMENTE VERIFICADO | «0,83: mejor resultado interno (validación espacial en la misma zona; no validado externamente)» |
| 4 | 4 | «1 500+ experimentos con 9 algoritmos» | 1 569 resultados, pero 61 son repeticiones y 110 sintéticos (1 398 configuraciones reales distintas); 2 de los 9 «algoritmos» son líneas base | PARCIALMENTE VERIFICADO | «Cerca de 1 400 configuraciones reales evaluadas (1 569 ejecuciones) con 7 algoritmos y 2 líneas base» |
| 5 | 5 | «Retoma el trabajo tras un apagón, sin repetirlo» | El experimento en curso se repite; los entrenamientos individuales se repiten completos | PARCIALMENTE VERIFICADO | «Tras un apagón, las campañas continúan sin repetir los experimentos ya terminados» |
| 6 | 3 (notas) | «voz femenina» | Deducido del tono medido, no declarado | PARCIALMENTE VERIFICADO | «voz de tono femenino (Piper, es-MX)» |

Sin discrepancias: las más de 400 pruebas (413 superadas), la arquitectura, las fuentes de datos, la zona, la etiqueta
de simulaciones y el hallazgo de la validación externa sobre la pendiente.
