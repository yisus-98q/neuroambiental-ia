# NEURO ROCK AUTOEXPERIMENT 1000 — Auditoría y plan de implementación

- **Fecha:** 25 de noviembre de 2026.
- **Estado:** Fase 1 terminada (auditoría y plan). **No se descargó ningún dataset, no se ejecutó ningún entrenamiento y no se modificó código.**
- **Repositorio de trabajo:** `D:\Proyectos\neuroambiental-ia` (el repositorio real, no la copia portable).
- **Regla de esta fase:** primero se acuerda el diseño; después se implementa. Los 1.000 experimentos **no** se lanzan hasta superar el piloto de 5 y 20.

---

## 1. Veredicto en una página

1. **El laboratorio es viable en este equipo, pero solo para datos tabulares.** Hay 4.030 MB de RAM (592 MB libres), 2 núcleos/4 hilos, sin CUDA y 185,8 GB libres en `D:`. Un experimento con 700 filas y modelos de scikit-learn consume menos de 300 MB. Mil experimentos secuenciales son posibles; visión pesada, no.
2. **El dataset real no es un dataset de caídas de roca.** Es el inventario INGEMMET de **peligros geológicos** de Huaraz: 181 eventos de cinco códigos `TIP_PELIGRO` (1300: 68, 1500: 55, 1100: 33, 1600: 17, 1700: 8). El código 1100 es la aproximación más cercana a caídas, pero **su significado no está confirmado por INGEMMET**. Llamar «rockfall» a los 181 eventos sería un error científico.
3. **Tres CSV están mal formados y no se pueden usar.** Tienen una columna extra sin nombre con una lista de 16 valores; la columna `evento` queda desplazada. Solo 37 de sus 207 «eventos» coinciden con el inventario. Los demás CSV válidos coinciden al 100 % con los 181 puntos del inventario.
4. **Mil experimentos no crean evidencia.** Con 33–68 eventos por proceso, el protocolo existente ya concluyó que los modelos complejos no están justificados y que ningún modelo alcanza los criterios de validación (el límite inferior del IC 95 % queda en 0,43–0,66). El encuadre correcto de los 1.000 es un **análisis de multiverso**: medir cuánto cambian las conclusiones al variar datos, variables, algoritmos, semillas y estrategias de balance. El «mejor» experimento no será un modelo validado.
5. **Lo que sí puede aportar valor:** saber qué conclusiones son estables, qué variables importan de forma robusta, cuánto influyen las pseudo-ausencias y el tamaño de bloque, y qué configuraciones fallan. Eso es ciencia útil y reproducible.
6. **El proyecto ya tiene la base.** No hay que reconstruir NEURODATA, NEURAL TRAINING, NEUROVISION ni el simulador. Hay que **extender** `neurotraining` y reutilizar la validación espacial de `disasters`, el control de memoria de `core.jobs` y los perfiles de `core.hardware`.

---

## 2. Auditoría medida

### 2.1 Hardware

| Componente | Medición |
|---|---|
| CPU | Intel Core i5-2410M, 2 núcleos / 4 hilos |
| RAM | 4.030 MB totales; 592 MB libres en la auditoría |
| GPU | Intel HD Graphics 3000; sin CUDA |
| Disco | `C:` 5,8 GB libres; `D:` 185,8 GB libres |
| Sistema | Windows 10 Pro 19045 |
| Perfil del proyecto | `ligero` (< 8 GB): trabajos pesados limitados a ≈600 MB; `jobs.exclusive()` serializa |

### 2.2 Entorno Python

| Entorno | Tiene | No tiene |
|---|---|---|
| Python global 3.14.7 | numpy 2.5.3, pandas 3.0.6, scikit-learn 1.9.1, scipy 1.18.1, matplotlib 3.11.2, seaborn 0.13.2, joblib, nbformat, nbclient, ipykernel, torch 2.14.1+cpu, OpenCV 5.0, PIL | torchvision, rasterio, shapely, geopandas, h5py, JupyterLab |
| `backend\.deps` (446 MB) | rasterio 1.5.2, OpenCV 4.14, numpy 2.5.5 | shapely, geopandas, pyproj, pandas, torch |

**Decisión técnica propuesta:** el laboratorio tabular usa el Python global. No se crea un `.venv` (el antivirus del equipo ya rompió entornos) y no se instala nada para la primera entrega. La unión espacial de litología/geomorfología se hace con un `point-in-polygon` propio, sin shapely.

### 2.3 Repositorio y módulos reutilizables

- Rama `master`, commit `91a419d`, **6 commits por delante de `origin/master`**. El módulo `backend/app/modules/volcanic/` está sin seguimiento y **no se toca**.
- **227 pruebas** en 24 archivos; 0 modelos registrados; 26 registros de datos; 34 ejecuciones.
- `backend/app/modules/neurotraining/trainer.py`: carga CSV, 4 clasificadores, holdout aleatorio/espacial, métricas básicas, artefactos con SHA-256. **No tiene** PR-AUC, especificidad, balanced accuracy, calibración, validación cruzada, IC ni importancia por permutación.
- `backend/app/modules/disasters/validation.py`: validación cruzada espacial, pseudo-ausencias, análisis por proceso, AUC/PR-AUC/Brier, bootstrap por bloques. **Es la base científica que hay que reutilizar**, no reimplementar.
- `backend/app/core/jobs.py`: un trabajo pesado a la vez, estimación de memoria, cancelación cooperativa, pico de RAM.
- `backend/app/core/hardware.py`: perfiles `ligero`/`estandar`/`potente`, `n_jobs`, `training_allowed`.
- `backend/app/neurocore/base.py` y `registry.py`: contrato de módulos y registro con dependencias.
- **No hay notebooks** en el repositorio. `nbconvert`/`nbclient` están instalados; JupyterLab no.

### 2.4 Datos reales disponibles

#### Inventario y etiquetas

| Elemento | Valor verificado |
|---|---|
| Fuente | Inventario INGEMMET de peligros geológicos, registro `d47196d8d9ad4b9cb6187b42de80f4e2` |
| Eventos | 181 puntos |
| Códigos `TIP_PELIGRO` | 1300: 68 · 1500: 55 · 1100: 33 · 1600: 17 · 1700: 8 |
| Diccionario oficial | **No consultado / no confirmado**. El proyecto interpreta 1100 ≈ caídas, 1300 ≈ deslizamientos, 1500 ≈ flujos/huaycos, con cautela |
| Fecha | `FECHA` parece fecha del estudio (2007), no del evento; no hay serie temporal |
| Licencia | No declarada; uso interno |

#### CSV: de 10 registros a 4 datasets distintos

| Grupo | IDs | Filas | Columnas | Eventos | Estado | Uso |
|---|---|---|---|---|---|---|
| 5 columnas redondeadas | `4de63c00`, `c5bf040a`, `ed8b20e3` | 724 | lat, lon, pendiente, elevación, evento | 181 | Válido, pero coordinates a 4 decimales y sin variables extra | Histórico; no usar |
| 5 columnas precisas | `51cd44ab` | 724 | ídem | 181 | Válido; etiquetas coinciden al 100 % con inventario | Histórico; no usar |
| 8 columnas | `781c44c2` = `b001f90c` | 724 | + curvatura, TPI, distancia a cauce | 181 | **Válido; etiquetas 100 % coherentes** | **V1 primaria** |
| 9 columnas válido | `6d4212dd` | 702 | + NDVI en anillo | 180 | **Válido; subconjunto de V1 con NDVI completo** | **V2, solo ablación NDVI** |
| 9 columnas mal formado | `6436638e`, `b83db6db`, `e5256cad` | 724 | columna `None` extra con lista de 16 valores | 207 «eventos»; solo 37 coinciden | **Inválido; no usar** | Auditoría; no borrar |

**Por qué V1 es primaria:** conserva los 181 eventos (incluidos los 33 del código 1100) y las 543 pseudo-ausencias. V2 pierde 1 evento 1100 y 21 ausencias por falta de NDVI; sirve para comparar con/sin NDVI **sobre los mismos 702 puntos**, no para comparar contra V1.

#### Pseudo-ausencias

- 3:1, a ≥300 m de cualquier evento, dentro de la franja de elevación de los eventos ([2764, 4344] m), semilla 42.
- **«Sin evento inventariado» no significa «sin peligro»**. Son pseudo-ausencias, no negativos confirmados.

#### Capas espaciales

| Capa | Cobertura sobre los 724 puntos | Clases | Uso propuesto |
|---|---|---|---|
| Litología `8575041e` (1104 polígonos) | **722/724 (99,7 %)** | Sedimentaria 272, Volcánica 207, Sedimento 166, Plutónica 51, Sin denominación 24, Subvolcánica 2 | Variable derivada, solo sensibilidad |
| Litología `733b8830` (874) | 0/724 | — | **No usar**: no cubre los puntos (CRS o extensión incompatibles) |
| Litología `a97d3efc` (1060) | 0/724 | — | **No usar**: ídem |
| Geomorfología `9497543f` (473) | **723/724 (99,9 %)** | 17 clases; las 5 mayores concentran 663 puntos | Variable derivada, solo sensibilidad |
| OSM obstáculos `d8b1ee50` | Solo un recorte pequeño | caminos, carreteras, edificaciones | **No usar como variable global**: no cubre el área de los 724 puntos |

**Riesgo de circularidad:** «Sedimento» y unidades como abanicos/vertientes coluviales pueden contener los propios depósitos de los eventos. La litología y la geomorfología se usan con/sin y se declaran como posible circularidad, nunca como evidencia principal.

#### Variables que **no** existen y no se van a inventar

Precipitación, temperatura, humedad, fracturas, fallas, sismicidad, vegetación continua distinta del NDVI, distancia a carreteras para todo el recorte, litología de las capas 874/1060. No se asignan pesos arbitrarios ni se rellenan con valores inventados.

### 2.5 Resultados previos que condicionan el diseño

- 0 modelos validados, 0 experimentos del SVE, 0 prueba independiente.
- AUC espacial de regresión logística: 0,74–0,77; pero IC 95 % inferior 0,43–0,66. **Ningún modelo cumple los criterios** (`auc_min` 0,70, `ic95_inf_min` 0,60, mejora 0,05).
- Pendiente + elevación explican casi todo; el NDVI **no mejora** y es posterior a los eventos (fuga temporal).
- La litología mejora los flujos (0,78) pero con posible circularidad.
- El protocolo dice: con 33–68 eventos por proceso, Gradient Boosting, MLP y CNN **no están justificados**.

**Consecuencia:** los 1.000 experimentos no deben presentarse como una búsqueda del modelo que «gana». Deben presentarse como un **estudio de estabilidad y sensibilidad** que cuantifica cuánto depende el resultado de decisiones analíticas razonables.

---

## 3. Encuadre científico: multiverso, no leaderboard

### 3.1 Preguntas

**Primaria:** ¿Qué conclusiones sobre la susceptibilidad de movimientos en masa en Huaraz son estables frente a decisiones analíticas razonables (variables, algoritmo, semilla, pseudo-ausencias, bloques espaciales y balance de clases)?

**Secundarias:**
1. ¿Qué variables aparecen como importantes de forma consistente y cuáles solo en configuraciones aisladas?
2. ¿Cuánto infla la validación aleatoria frente a la espacial?
3. ¿La litología/geomorfología aporta algo fuera del ruido, o su mejora es circular?
4. ¿El NDVI aporta algo en los mismos puntos, o solo refleja el sesgo hacia valles?
5. ¿Qué configuraciones fallan por datos insuficientes, leakage o inestabilidad?

### 3.2 Reglas de comparación

- Solo se comparan experimentos con **mismo target, misma versión de datos, mismas pseudo-ausencias, mismos pliegues y misma métrica**.
- Se reportan medias, desviaciones, IC por bootstrap de bloques y distribuciones; no solo el máximo.
- El «top» de un grupo es descriptivo. **No se declara modelo validado** sin prueba independiente y aprobación humana.
- Los experimentos sintéticos van a otra tabla y otro informe. Nunca se mezclan con métricas reales.

### 3.3 Lo que no se afirmará

- Que un AUC alto es «precisión de predicción de eventos».
- Que una pseudo-ausencia es un negativo confirmado.
- Que el código 1100 es «caída de rocas» sin diccionario oficial.
- Que los 1.000 experimentos fueron ejecutados si no se ejecutaron.
- Que un modelo es válido porque ganó un ranking interno.

---

## 4. Diseño de los 1.000 experimentos

### 4.1 Ejes

| Eje | Valores |
|---|---|
| Target | `TODOS` (181 eventos) · `1100` (33) · `1300` (68) · `1500` (55). `1600` (17) y `1700` (8) solo descriptivos |
| Versión de datos | **V1** (724 filas, sin NDVI) · **V2** (702 filas, con NDVI) |
| Variables | elevación · pendiente · pendiente+elevación · topo5 · topo5+NDVI · topo5+litología · topo5+geomorfología · topo5+lit+geom · topo5+NDVI+lit+geom · litología · geomorfología · NDVI |
| Algoritmos | Dummy majority/stratified · LogisticRegression · DecisionTree · RandomForest · ExtraTrees · HistGradientBoosting · GradientBoosting (opcional) |
| Hiperparámetros | búsqueda aleatoria pre-registrada, presupuesto fijo |
| Semillas | 42–46 para estabilidad; semilla de partición separada |
| Validación | GroupKFold espacial por bloques (3×3, 4×4, 5×5) con zona de exclusión; aleatoria solo como referencia |
| Balance | ninguno · `class_weight=balanced` · submuestreo 1:1 · sobremuestreo 1:1 · proporción 2:1 |
| Escenarios | reales y sintéticos/degradados, separados |

**Coordenadas excluidas de las variables.** Se usan solo para agrupar espacialmente. El entrenador existente ya advierte que usarlas permite memorizar ubicaciones.

### 4.2 Distribución propuesta

| Bloque | N | Composición | Objetivo |
|---|---:|---|---|
| **A. Bases y variables** | 200 | 160 en V1: 4 targets × 10 conjuntos sin NDVI × 3 algoritmos + 20 baselines de una variable + 20 dummies. 40 en V2: 4 targets × 5 conjuntos con NDVI × 2 algoritmos | Comparar algoritmos y grupos de variables con la misma validación |
| **B. Hiperparámetros** | 250 | 200 en V1 (5 algoritmos × 40 configuraciones aleatorias) + 50 en V2 (RF/HistGB × 25) | Explorar el espacio de parámetros sin fuerza bruta |
| **C. Combinaciones territoriales** | 200 | 100 subconjuntos de 7 variables (pendiente, elevación, curvatura, TPI, distancia a cauce, litología, geomorfología) × 2 targets (TODOS, 1500) | Medir qué combinaciones aportan y cuáles son redundantes |
| **D. Estabilidad** | 150 | 10 configuraciones base × 5 semillas × 3 tamaños de bloque (3×3, 4×4, 5×5) | Cuantificar la variación por semilla y por definición de bloque |
| **E. Balance de clases** | 100 | 4 targets × 5 estrategias × 5 semillas | Comparar pesos, sub/sobremuestreo y proporción de ausencias |
| **F. Sintéticos/degradados** | 100 | 5 escenarios × 4 algoritmos × 5 semillas | Estrés del pipeline; **no evidencia real** |
| **Total** | **1.000** | | |

**El plan se genera, se deduplica y se poda antes de ejecutar.** Si una combinación no es válida (target con <20 eventos, variable sin cobertura, fold con una sola clase, configuración duplicada), queda como `omitido` con su motivo. El informe dirá cuántas se ejecutaron de verdad; no se rellenará el número.

### 4.3 Bloques en detalle

#### Bloque A — Bases y variables (200)

- **Dummies:** majority y stratified, para demostrar que un AUC de 0,5 no es un logro.
- **Una variable:** elevación sola (referencia del sesgo de muestreo), pendiente sola, NDVI solo, litología sola, geomorfología sola.
- **Conjuntos:** topo5, topo5+litología, topo5+geomorfología, topo5+lit+geom, topo5+NDVI (solo V2), topo5+NDVI+lit+geom (solo V2).
- **Algoritmos:** logistic, decision tree, random forest (los tres justificados por tamaño); ExtraTrees/HistGB entran en B.
- **Targets:** TODOS, 1100, 1300, 1500.

#### Bloque B — Hiperparámetros (250)

- Logistic: `C` ∈ {0,01; 0,1; 1; 10}, `class_weight` ∈ {none, balanced}.
- Decision Tree: `max_depth` ∈ {3, 5, 8, None}, `min_samples_leaf` ∈ {1, 5, 10}, `criterion` ∈ {gini, entropy}.
- Random Forest / ExtraTrees: `n_estimators` ∈ {100, 300}, `max_depth` ∈ {4, 8, None}, `min_samples_leaf` ∈ {1, 5, 10}, `max_features` ∈ {sqrt, 0.5, None}.
- HistGB: `max_iter` ∈ {100, 200}, `learning_rate` ∈ {0,05; 0,1}, `max_leaf_nodes` ∈ {15, 31}, `l2_regularization` ∈ {0, 1}.
- GradientBoosting: `n_estimators` ∈ {100, 200}, `learning_rate` ∈ {0,05; 0,1}, `max_depth` ∈ {2, 3}.
- **Búsqueda aleatoria con semilla fija** y presupuesto de 40 configuraciones por algoritmo; no `GridSearchCV` exhaustivo.
- **Advertencia de optimismo:** el ranking de B se selecciona sobre los mismos pliegues que lo evalúan. Los 10 mejores se re-evalúan con validación anidada en la fase de confirmación.

#### Bloque C — Combinaciones territoriales (200)

- 100 subconjuntos no vacíos de 7 variables, elegidos con un diseño determinista que cubre tamaños 1–7 (no solo los subconjuntos «prometedores»).
- 2 targets: TODOS y 1500 (el que la literatura previa asocia a distancia a cauce).
- 1 algoritmo interpretable (logistic) para que la comparación no esté dominada por la capacidad del modelo.
- Cada subconjunto se evalúa con los mismos pliegues; se reporta la diferencia pareada contra topo5.

#### Bloque D — Estabilidad (150)

- 10 configuraciones base: logistic topo5, RF topo5, HistGB topo5, logistic topo5+lit, RF topo5+geo, etc.
- 5 semillas (42–46) para el modelo y para el sorteo de ausencias.
- 3 definiciones de bloque: 3×3, 4×4, 5×5.
- Reporte: AUC media, desviación entre semillas, desviación entre bloques, IC bootstrap.

#### Bloque E — Balance (100)

- Estrategias: ninguna, `class_weight=balanced`, submuestreo 1:1 solo en entrenamiento, sobremuestreo 1:1 solo en entrenamiento, proporción 2:1 de ausencias.
- **Toda operación de balance ocurre dentro del pliegue de entrenamiento**; nunca antes de la validación.
- PR-AUC se compara solo dentro de la misma proporción de ausencias (su valor de azar cambia con la prevalencia).

#### Bloque F — Sintéticos/degradados (100)

1. Etiquetas mezcladas (modelo nulo).
2. Ruido gaussiano al 5 % de la desviación de cada variable.
3. 20 % de valores faltantes MCAR en una variable clave.
4. Desplazamiento de elevación +200 m (recortado al rango observado).
5. Reducción al 50 % de los eventos (submuestreo de la clase positiva).
- Cada escenario × 4 algoritmos × 5 semillas.
- Se guardan en `experiment_synthetic`, con `is_synthetic=true`; el informe los muestra aparte y **no se usan para elegir el modelo real**.

---

## 5. Validación, métricas y prevención de leakage

### 5.1 Particiones

- **Espacial (principal):** `GroupKFold` por bloques de latitud/longitud (3×3, 4×4, 5×5), con **zona de exclusión de 500 m**: se quitan del entrenamiento los puntos a menos de 500 m de cualquier punto de prueba del pliegue.
- **Aleatoria (solo referencia):** `StratifiedKFold`; sirve para mostrar cuánto infla la autocorrelación. Nunca se usa para afirmar generalización.
- **Prueba independiente:** no existe todavía. La región de prueba del protocolo (Callejón de Conchucos/Recuay sur) requiere datos que no están descargados. Los 1.000 experimentos no sustituyen esa prueba.

### 5.2 Métricas por pliegue

ROC-AUC · PR-AUC (con prevalencia de azar) · F1 · precision · recall · sensitivity · specificity · balanced accuracy · matriz de confusión · Brier · curvas de calibración · número de eventos y ausencias en train/test.

- **Umbral:** 0,5 para el reporte principal; umbral de Youden elegido **solo en entrenamiento** para una métrica operativa secundaria.
- **IC 95 %:** bootstrap por bloques espaciales, 200 réplicas, sobre predicciones out-of-fold agrupadas.
- **N/A:** si una métrica no aplica (p. ej. una sola clase en un pliegue), se registra `N/A` con el motivo; nunca 0.
- **Importancia:** coeficientes estandarizados (logistic), importancia de impureza (árboles, con advertencia) y permutación en test (descriptiva, no usada para seleccionar).

### 5.3 Controles anti-leakage

1. Coordenadas fuera de las variables.
2. Escalado, one-hot, selección de variables y balance **dentro** del pipeline de cada pliegue.
3. Duplicados exactos y casi duplicados (distancia < 50 m) detectados antes de partir.
4. NDVI posterior a los eventos: se marca como fuga temporal y se compara con/sin.
5. Litología/geomorfología: posible circularidad; se compara con/sin.
6. Ningún ajuste de hiperparámetros o umbral sobre el pliegue de prueba.
7. Target 1100 con 33 eventos: se reporta como exploratorio, no confirmatorio.

---

## 6. Arquitectura adaptada al repositorio

### 6.1 Estructura propuesta

El encargo pedía `src/neuro_rock/experiments/`. El repositorio no usa `src/`; usa `backend/app/modules/`. Para no duplicar ni romper el contrato de módulos, se propone:

```text
backend/app/modules/rocklab/
  __init__.py
  descriptor.py                 # módulo NEURO ROCK LAB (capacidades honestas)
  service.py                    # campañas, integración con NEURODATA/NEUROTRAINING
  api.py                        # endpoints opcionales (fase 15)
  cli.py                        # plan / run / resume / cancel / status / report
  experiments/
    __init__.py
    experiment_config.py        # dataclasses, validación, hash canónico
    experiment_registry.py      # SQLite del laboratorio
    experiment_manager.py       # planificación, dedup, máquina de estados
    experiment_scheduler.py     # bloques A–F
    experiment_runner.py        # ejecución secuencial, checkpoints
    experiment_metrics.py       # métricas, CV, bootstrap
    experiment_validator.py     # leakage, duplicados, cobertura
    experiment_checkpoint.py    # escritura atómica, reanudación
    experiment_memory_monitor.py
    experiment_comparison.py    # comparaciones pareadas
    experiment_search.py        # búsqueda aleatoria reproducible
    experiment_report.py        # informes y gráficos

notebooks/NEURO_ROCK/
  NEURO_ROCK_DATA_EXPLORATION.ipynb
  NEURO_ROCK_AUTOEXPERIMENT_1000.ipynb
  NEURO_ROCK_VALIDATION.ipynb

datasets/rocklab/manifests/     # manifiestos versionados (sin datos)
data/rocklab/                   # datos derivados, DB, checkpoints (ignorado por Git)
  processed/
  synthetic/
  experiments/
  checkpoints/
  rocklab.db

docs/NEURO_ROCK/                # informes versionados
```

**Justificación:** se respeta el contrato `ModuleDescriptor`, el registro de NEUROCORE y la ubicación de módulos. Los datos y resultados pesados quedan fuera de Git, como ya hace `data/uploads`.

### 6.2 Registro

**Propuesta recomendada:** SQLite separado `data/rocklab/rocklab.db` con:

- `campaign`: id, nombre, hash de configuración, estado, planificados, completados, fallidos, omitidos, fechas.
- `experiment`: `EXP-0001`…, bloque, target, versión de datos, variables, algoritmo, hiperparámetros, semilla, split, estado, métricas JSON, recursos JSON, error, artefacto y SHA-256, `is_synthetic`, notas.
- `fold`: experimento, pliegue, n_train, n_test, métricas JSON, hash de índices de prueba.
- `artifact`: solo finalistas.
- `event_log`: auditoría de plan/reanudación/cancelación.

**Integración con la infraestructura existente:** un `Run(run_type="rocklab_campaign")` en la base principal resume la campaña; los finalistas se registran en `ai_models` con estado `entrenado` (nunca `validado`) y su SHA-256. Así la app no se llena con 1.000 filas y se conserva la trazabilidad.

### 6.3 Ejecución, checkpoint y cancelación

- `python -m app.rocklab.cli plan --campaign auto1000 --seed 42` genera el plan y el manifiesto; **no entrena**.
- `... run --limit 5` y `... run --limit 20` para el piloto.
- `... run --resume` continúa desde el último `completado`.
- `... cancel` escribe una bandera; el runner la comprueba entre experimentos y entre pliegues.
- Checkpoint después de cada experimento: JSON atómico + transacción SQLite. Si el proceso muere, el estado `en_proceso` se marca `interrumpido` y se reintenta.
- **Lock de campaña a nivel de archivo** (`data/rocklab/campaign.lock`), porque `core.jobs.LOCK` es solo por proceso y no protege un CLI separado del servidor. Antes de la campaña completa se recomienda detener el servidor o no lanzar trabajos pesados.
- `n_jobs=1` por defecto; memoria límite configurable (600 MB en perfil ligero); el monitor pausa/omite si la RAM libre baja del umbral.
- Un experimento fallido no detiene la campaña: se registra `fallido` con el traceback corto y se sigue.

### 6.4 Notebooks

- **DATA_EXPLORATION:** inventario, CSV canónicos, duplicados, códigos, mapas, distribución espacial, cobertura de capas, balance. Sin entrenar.
- **AUTOEXPERIMENT_1000:** explica el multiverso, muestra el plan (1.000 planificados / válidos / omitidos), ejecuta solo 5 o 20 como piloto, muestra tabla de resultados, recursos, estabilidad y comparaciones. **No lanza la campaña completa por defecto.**
- **VALIDATION:** controles de leakage, curvas ROC/PR/calibración de finalistas, comparación con baselines, limitaciones. No declara validación independiente.

Los notebooks se ejecutan con `nbclient`/`nbconvert`; no requieren JupyterLab. Los informes largos se generan con el CLI y se copian a `docs/NEURO_ROCK/`.

---

## 7. Pruebas

Se usarán fixtures pequeños y sintéticos (no los 724 puntos reales) para que corran en segundos:

1. Generación determinista de configuraciones, IDs únicos y deduplicación.
2. Rechazo de configuraciones inválidas (target <20 eventos, variable sin cobertura, coordenadas como feature).
3. Registro: insertar, consultar, reanudar, no duplicar.
4. Runner: 5 experimentos, checkpoint, cancelación, reanudación, fallo controlado.
5. Métricas: dataset de juguete con AUC/PR-AUC/F1/matriz/Brier conocidos; N/A.
6. Validación: bloques espaciales, zona de exclusión, duplicados, fuga de NDVI.
7. Separación sintético/real: el registro y el informe rechazan mezclar métricas.
8. Memoria: límite bajo -> experimento omitido con motivo, no crash.
9. Exportación CSV/JSON con esquema estable.
10. Integración: descriptor registrado, estado `parcial`, resumen en `runs`, finalista en `ai_models` solo tras revisión.

---

## 8. Ejecución por etapas

| Etapa | Qué se hace | Criterio para pasar |
|---|---|---|
| **E0. Auditoría** | Este documento | Revisión del usuario |
| **E1. Datos canónicos** | Marcar CSV inválidos, generar V1/V2, unir códigos y capas, manifiestos SHA-256 | 181/180 eventos coherentes; cobertura documentada |
| **E2. Esqueleto** | Módulo `rocklab`, registro, configuración, generador de plan | `plan` produce 1.000 configuraciones únicas o explica las omitidas |
| **E3. Runner y métricas** | Ejecución secuencial, CV espacial, métricas, checkpoints | 5 experimentos de prueba completos y reproducibles |
| **E4. Piloto 5** | Un experimento por bloque, modelos pequeños | Medir tiempo/RAM; revisar resultados y leakage |
| **E5. Piloto 20** | 4 por bloque | Revisar estabilidad y calidad; estimar la campaña |
| **E6. Campaña completa** | Hasta 1.000, secuencial, reanudable | **Autorización explícita del usuario** |
| **E7. Informes** | Ranking comparable, distribuciones, estabilidad, calibración, sintéticos aparte | Revisión científica |
| **E8. Integración** | `runs`, `ai_models`, exportación, API/panel si se aprueba | Pruebas de integración verdes |

**No se ejecutará la campaña completa durante la implementación.** Primero 5, luego 20, luego la autorización.

---

## 9. Estimación de recursos (a confirmar en el piloto)

- Un experimento = 5 pliegues espaciales; con 724 filas y Random Forest de 100–300 árboles, se estima **0,5–2 s por pliegue** y **<300 MB** de pico. La estimación real se medirá en E4.
- 1.000 experimentos × 5 pliegues: del orden de **1–4 horas** en secuencial, según algoritmo y número de árboles. No se promete una cifra hasta medir.
- El bloque B (búsqueda de hiperparámetros) es el más costoso; se puede limitar a 200 configuraciones y 3 pliegues internos.
- La campaña se ejecuta en un CLI, no dentro del notebook, para sobrevivir a desconexiones. El notebook lee el estado y los resultados.

---

## 10. Entregables

1. `docs/NEURO_ROCK_AUTOEXPERIMENT_PLAN.md` (este documento).
2. Datasets derivados V1/V2 + manifiestos SHA-256 (sin datos restringidos en Git).
3. Módulo `backend/app/modules/rocklab/` con los 12 componentes del encargo, adaptados.
4. Tres notebooks.
5. Registro SQLite + exportación CSV/JSON.
6. Tests.
7. Informe del piloto 5 y 20.
8. Informe final con rankings comparables, estabilidad, limitaciones y resultados sintéticos separados.
9. Instrucciones de inicio, reanudación y cancelación.

---

## 11. Riesgos y limitaciones

| Riesgo | Mitigación |
|---|---|
| 33–68 eventos por proceso: IC anchos y rankings inestables | Reportar IC y distribuciones; no declarar un ganador; 1100 exploratorio |
| Target mixto (5 códigos) | Analizar por proceso; no llamar «rockfall» a todo; buscar diccionario INGEMMET |
| Pseudo-ausencias ≠ negativos | Nombrarlas siempre como pseudo-ausencias; no interpretar falsos positivos como errores |
| NDVI posterior a los eventos | Comparar con/sin; no usarlo como evidencia principal |
| Litología/geomorfología circulares | Comparar con/sin; marcar posible circularidad |
| Autocorrelación espacial | Bloques, zona de exclusión, bootstrap por bloques; aleatorio solo como referencia |
| 1.000 comparaciones = falsos hallazgos | Multiverso descriptivo, no 1.000 tests; pre-registrar el plan y reportar todo |
| 4 GB de RAM | Secuencial, `n_jobs=1`, límite de memoria, sin visión |
| Servidor y CLI compitiendo | Lock de archivo; detener trabajos pesados del servidor durante la campaña |
| CSV mal formados | Marcados inválidos; no se reparan ni se borran |
| Windows/antivirus | Scripts `.py`, no `.bat`; rutas con `pathlib`; UTF-8 |

---

## 12. Decisiones requeridas antes de implementar

1. **Target.** ¿Se acepta el encuadre `TODOS` + `1100`/`1300`/`1500`, con `1100` etiquetado como «probables caídas, código no confirmado»? ¿O se limita el laboratorio a `TODOS` y se deja 1100 solo como descriptivo?
2. **Versiones de datos.** ¿Se acepta V1 (724, sin NDVI) como primaria y V2 (702, con NDVI) solo para la ablación? ¿O se prefiere V2 como primaria?
3. **Litología/geomorfología.** ¿Se incorporan como variables derivadas de sensibilidad (cobertura 99,7/99,9 %, con posible circularidad), o se dejan fuera de los 1.000 y se estudian aparte?
4. **Registro.** ¿SQLite separado `data/rocklab/rocklab.db` + resumen en `runs` (recomendado), o 1.000 filas en la tabla `runs` existente?
5. **Rama y commits.** ¿Se crea `feature/neuro-rock-lab` y se dejan los 6 commits locales y `volcanic/` como están, sin publicar nada?
6. **Piloto.** ¿Se autoriza implementar E1–E3 y ejecutar 5 experimentos, con revisión antes de los 20 y antes de la campaña completa?

---

## Anexo A — Ficha de los datos canónicos

| Campo | V1 | V2 |
|---|---|---|
| Archivo origen | `781c44c2ecb04b1e91af2cfe272a02bf.csv` | `6d4212ddbe7246ddbe0a0252af364d24.csv` |
| Filas | 724 | 702 |
| Eventos / ausencias | 181 / 543 | 180 / 522 |
| Variables | pendiente, elevación, curvatura, TPI, distancia a cauce | + NDVI en anillo |
| Códigos de proceso | 1300: 68 · 1500: 55 · 1100: 33 · 1600: 17 · 1700: 8 | 1300: 68 · 1500: 55 · 1100: 32 · 1600: 17 · 1700: 8 |
| Bbox | lat −9,7786…−9,2827 · lon −77,7330…−77,2514 | ídem |
| Uso | Primaria | Ablación NDVI |

## Anexo B — Códigos de proceso

| Código | n | Interpretación del proyecto | Estado |
|---|---:|---|---|
| 1300 | 68 | Deslizamientos | No confirmado por INGEMMET |
| 1500 | 55 | Flujos / huaycos | No confirmado |
| 1100 | 33 | Probables caídas | No confirmado; **exploratorio** |
| 1600 | 17 | Otro tipo | Descriptivo; sin modelo |
| 1700 | 8 | Otro tipo | Descriptivo; sin modelo |

## Anexo C — Mapeo con las fases del encargo

| Fase del encargo | Dónde queda |
|---|---|
| 1 Auditoría | Este documento + `NEURO_ROCK_AUDITORIA.md` |
| 2 Laboratorio | E2 (estructura adaptada) |
| 3 Datasets | E1; sin descargas; V1/V2 y manifiestos |
| 4–6 Configuración, bloques y algoritmos | E2–E3 |
| 7 Variables | E1 + bloques A/C |
| 8 Validación | `experiment_validator.py`, CV espacial |
| 9 Métricas | `experiment_metrics.py` |
| 10 Ejecución automática | `experiment_runner.py`, checkpoints |
| 11 Hardware | `experiment_memory_monitor.py`, perfiles |
| 12 Sintéticos | Bloque F, tabla separada |
| 13 Registro | `experiment_registry.py` |
| 14 Informes | `experiment_report.py` |
| 15 Integración | E8, tras el piloto |
| 16 Tests | E3 |
| 17 Ejecución controlada | E4–E6 |
| 18 Entrega | E7–E8 |

---

**Fin del plan original.** (El estado de implementación se documenta en el Anexo D.)

---

## Anexo D — Estado de implementación (2026-11-25)

### D.1 Módulos implementados

`backend/app/modules/rocklab/` con 16 archivos: `paths`, `canonical`, `descriptor`,
`cli`, `experiments/{__init__, experiment_config, experiment_search, experiment_scheduler,
experiment_data, experiment_validator, experiment_models, experiment_metrics,
experiment_checkpoint, experiment_memory_monitor, experiment_registry,
experiment_runner, experiment_comparison, experiment_report}`.

Registrado en NEUROCORE (`registry.py`) tras `neurotraining`; `tests/backend/test_modules.py`
y `test_core.py` actualizados a 18 módulos.

### D.2 Datos

`build-data` generó `rocklab_v1.csv` (724 filas, 181 eventos) y `rocklab_v2.csv`
(702, 180), con manifiestos SHA-256 en `datasets/rocklab/manifests/`. Etiquetas
verificadas al 100 % contra el inventario INGEMMET (≤ 100 m).

### D.3 Plan

1.000 configuraciones únicas, bloques A–F 200/250/200/150/100/100, guardadas en
`data/rocklab/plans/auto1000.json` y `datasets/rocklab/manifests/plan_auto1000.json`.

Corrección aplicada tras el piloto: en los bloques D, E y F, cuando el algoritmo
es determinista (logística), la semilla se sustituye por una variación de la
regularización `C` (0,1 / 0,3 / 1,0 / 3,0 / 10,0), de modo que cada
configuración cambie el ajuste. Las configuraciones con remuestreo siguen
variando la semilla.

### D.4 Piloto ejecutado (20 experimentos reales)

4 por bloque A–E, 0 fallos, 0 pliegues omitidos, 193 puntos excluidos por la
zona de exclusión. Pico de proceso ~166 MB; duración total ~6 s. AUC espacial
medio 0,63 (mediana 0,70); 13/20 con IC95 inferior > 0,5. Informe:
`data/rocklab/reports/auto1000_informe.md` (copias `..._piloto5.md` y
`..._piloto20.md` del plan anterior archivadas).

El piloto inicial (31 experimentos) se archivó en
`data/rocklab/archive/piloto_plan_v1_2026-11-25/` para conservar la evidencia
del plan anterior.

### D.5 Pruebas

Suite completa: 242 pruebas pasan. `tests/backend/test_rocklab.py` (15 pruebas)
cubre plan, hashes, validación, métricas N/A, registro, reanudación, lock,
cancelación, comparación, informe y datasets canónicos.

### D.6 Notebooks

`notebooks/NEURO_ROCK/` con 3 notebooks, ejecutables con `nbclient`/`nbconvert`,
sin lanzar la campaña (bandera `RUN_PILOT = False` por defecto).

### D.7 Autorización pendiente

La campaña completa (980 experimentos restantes) requiere autorización explícita
del usuario. Comando cuando se autorice:

```text
cd backend
python -m app.modules.rocklab.cli run --campaign auto1000
```

---

## Anexo E — Campaña de 10.000 y red neuronal MLP (2026-11-30)

### E.1 Objetivo

Escalar el laboratorio de 1.000 a **10.000 configuraciones experimentales
diversas**, no 10.000 repeticiones del mismo modelo, e incorporar una **red
neuronal MLP** con arquitectura entrada → capa oculta → salida. La campaña de
10.000 sigue siendo un análisis de multiverso: ningún resultado se declara
modelo validado.

### E.2 Distribución y diversidad

| Bloque | n | Título |
|---|---:|---|
| A | 2.000 | Bases y variables |
| B | 2.500 | Hiperparámetros |
| C | 2.000 | Combinaciones territoriales |
| D | 1.500 | Estabilidad |
| E | 1.000 | Balance de clases |
| F | 1.000 | Sintéticos / degradados |

- 9.000 reales + 1.000 sintéticos; IDs `EXP-00001`..`EXP-10000`.
- 10.000 hashes canónicos únicos; el generador rechaza el plan si falta o sobra
  una configuración o si detecta un duplicado global.
- La logística es determinista: donde no hay semilla que cambie el ajuste se
  varía `C` (hasta 50 valores en E/F y 30 en D). Los modelos estocásticos
  varían semilla, arquitectura o hiperparámetros.
- B conserva la ablación NDVI en v2 (random forest, hist gradient boosting y
  MLP) y no mezcla métricas sintéticas con reales.

### E.3 MLP

Parámetros por defecto acordados:

| Parámetro | Valor |
|---|---|
| Capas ocultas | `(64,)` por defecto; el espacio prueba `(32,)`, `(64,)`, `(64, 32)` y `(128,)` |
| Activación | ReLU por defecto; el espacio prueba ReLU, tanh y logistic |
| Optimizador | Adam por defecto; el espacio prueba Adam y SGD |
| Regularización L2 (`alpha`) | 0,001 por defecto; el espacio prueba 0,0001–0,1 |
| Tasa de aprendizaje | 0,001 por defecto; el espacio prueba 0,0003–0,003 |
| Épocas máximas | 500 |
| Early stopping | Sí, `n_iter_no_change=20`, `validation_fraction=0,1` |

La estandarización se ajusta **solo** con el pliegue de entrenamiento. El
balance `class_weight` se aplica como `sample_weight` de entrenamiento; nunca se
toca el pliegue de prueba. La MLP aparece en A (bases), B (hiperparámetros), D
(estabilidad) y F (estrés sintético).

### E.4 Piloto de 50

- 50/50 completados; 0 fallidos; 0 pliegues omitidos.
- 40 reales + 10 sintéticos, repartidos 8/8/8/8/8/10 entre A–F.
- 196 s en total; media 3,92 s por experimento; máximo 17,85 s.
- Pico de proceso 236,6 MB; 368 puntos excluidos por la zona de exclusión.
- MLP: 8 experimentos, todos con 5/5 pliegues; AUC 0,24–0,63. El valor bajo de
  una configuración SGD con `alpha=0,1` es un resultado experimental, no un
  fallo del pipeline.
- AUC real del piloto: media 0,6285, mediana 0,6902, rango 0,2437–0,8122.
- Los sintéticos se revisaron aparte (AUC 0,44–0,73) y no se usan para elegir
  el modelo real.

### E.5 Operación y estado

```text
cd backend
python -m app.modules.rocklab.cli plan --campaign auto10000 --size 10000
python -m app.modules.rocklab.cli run --campaign auto10000 --limit 200 --min-free-mb 0
python -m app.modules.rocklab.cli status --campaign auto10000
python -m app.modules.rocklab.cli report --campaign auto10000
```

La campaña completa se ejecuta por tandas para liberar memoria entre procesos.
El registro SQLite conserva el avance; si el equipo o el servidor se reinician,
basta con volver a ejecutar `run` y continúa desde el último experimento
terminado. **No se declara completada hasta que el registro tenga los 10.000
estados finales.** El informe final se genera al terminar.

### E.6 Pruebas

La suite completa pasa con 244 pruebas. `test_rocklab.py` (17 pruebas) añade
cobertura para el plan de 10.000 (10.000 hashes únicos, cuotas exactas A–F,
9.000 reales/1.000 sintéticos, IDs de 5 dígitos) y para el ajuste MLP con y sin
`class_weight`.

### E.7 Límites

- La MLP no es «mejor» por ser una red neuronal; con 33–68 eventos por proceso
  su capacidad predictiva es limitada y debe leerse dentro del multiverso.
- No hay prueba independiente fuera del recorte de Huaraz.
- Las ausencias son pseudo-ausencias y los códigos INGEMMET no están
  confirmados.
- Los escenarios sintéticos se informan aparte y no son evidencia real.
- 10.000 experimentos no convierten un ranking descriptivo en validación
  científica.
