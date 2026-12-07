# NEUROAMBIENTAL IA — Auditoría técnica final

**Fecha:** 2026-12-02 · **Commit auditado:** `4626627` (rama `master`, igual a `origin/master`)
**Alcance:** solo lectura. No se modificó código de producción durante esta auditoría. Todas las cifras salen de
comandos ejecutados hoy sobre el repositorio, la base de datos local (`data/neuroambiental.db`, abierta en modo solo
lectura) y los resultados de experimentos en disco. Lo que no se pudo comprobar se marca **UNVERIFIED**.

Leyenda de estados: **OPERATIONAL** (probado y funciona) · **PARTIALLY OPERATIONAL** · **EXPERIMENTAL** (existe,
no validado científicamente) · **MOCKUP** · **PLANNED** · **BLOCKED** (falta configuración, hardware o datos) ·
**UNVERIFIED**.

---

## 1. Objetivo del proyecto

Plataforma local (Windows, equipos modestos) para **análisis de riesgo ambiental y geológico** en Perú: cargar datos
(CSV, GeoJSON, DEM, imágenes Sentinel-2), procesarlos, entrenar modelos ligeros, **validar** susceptibilidad a
movimientos en masa con inventarios reales (INGEMMET), simular escenarios (caída de rocas, flujos, inundación,
estabilidad de laderas) y explorarlo todo en mapas, un laboratorio 3D y un asistente por voz.
Principio de diseño visible en todo el código: separar **observación / procesamiento / estimación / simulación /
predicción** y no presentar nada como validado sin evidencia (`backend/app/modules/neuroprediction/ledger.py`).

## 2. Arquitectura

```
Navegador (React 19 + Vite + TypeScript, Three.js, MapLibre)
        │  HTTP /api/... (token Bearer)
FastAPI (backend/app/main.py) — 1 proceso, --workers 1
  ├─ api/            29 grupos de rutas · 175 rutas · 190 operaciones (OpenAPI)
  ├─ core/           config, seguridad (PBKDF2 + sesiones + roles), auditoría, jobmanager, jobs, hardware, TLS
  ├─ neurocore/      registro de 19 módulos con capacidades declaradas
  ├─ modules/        lógica por dominio (ver §3)
  ├─ integrations/   Supabase (réplica opcional), n8n (automatización opcional)
  └─ SQLAlchemy 2 + Alembic → SQLite (data/neuroambiental.db), 34 tablas
Opcionales locales: llama.cpp (LLM) · Piper (voz) — en D:\neuro_runtime, fuera de Git
```

Tamaño: 194 archivos Python (24 127 líneas) en `backend/app`; 67 archivos TS/TSX en `frontend/src`; 22 páginas.

## 3. Módulos (evidencia: `backend/app/neurocore/registry.py`, salida de `registry.all()`)

El propio registro declara el estado de cada módulo y qué capacidades están implementadas (`implemented=True`):

| Módulo (clave) | Estado declarado | Capacidades impl. | Pendientes declaradas |
|---|---|---|---|
| neurodata | operativo | 7/7 | — |
| neuro3d | operativo | 6/6 | — |
| simulator | operativo | 8/8 | — (la red sustituta de fracturamiento figura como limitación) |
| neurosim | parcial | 7/8 | dem_real_e_ia |
| neurotraining | parcial | 9/12 | redes_neuronales (profundas), datasets_imagenes, reanudar_entrenamiento |
| rocklab | parcial | 7/10 | api_panel, validacion_independiente, vision_rockfall |
| disasters | parcial | 3/7 | amenaza, exposicion, vulnerabilidad, riesgo |
| environmental | parcial | 5/9 | analisis_temporal, clasificacion_cobertura, escenarios_futuros, sentinel1 |
| terrain | parcial | 4/5 | insar |
| neurovision | parcial | 3/6 | clasificacion, segmentacion, deteccion |
| neurovoice | parcial | 6/9 | modelo_lenguaje*, otros_idiomas, acciones_sensibles |
| validation | parcial | 5/7 | versiones_dataset, integracion_artefactos |
| neuroprediction | parcial | 2/4 | probabilidad_calibrada, horizonte_temporal |
| alerts | parcial | 5/6 | alertas_automaticas |
| construction | parcial | 4/7 | compatibilidad_territorial, proximidad_rios, cad_bim |
| biodiversity | parcial | 2/6 | analisis_fotografias, reconocimiento_especies, cambio_habitat, fragmentacion |
| neurogeo | en_desarrollo | 0/5 | todo |
| mining | en_desarrollo | 0/5 | todo |
| neuroindustrial | en_desarrollo | 0/3 | todo |

\* Inconsistencia encontrada: el LLM local se integró hoy (`neurovoice/local_llm.py`) pero el descriptor de
NEUROVOICE sigue marcándolo como pendiente. Documentación desactualizada, no fallo de funcionamiento.

**Fuera del registro:** `modules/volcanic/` (LAHARZ, Iverson et al. 1998) existe con código pero **sin API ni
registro** en `master` (hay 1 ejecución antigua `escenario_lahar` en la BD). `api/automation.py` (n8n) existe pero
**no hay `N8N_URL` configurado** → BLOCKED.

### Mapeo a los módulos propuestos en el encargo

| Propuesto | Existe como | Resumen |
|---|---|---|
| NEUROCORE IA | `neurocore/` + `api/neurocore` | Registro de módulos, intérprete de consultas, panel de coordinación. Funcional. |
| NEURODATA ENGINE | `modules` neurodata + `api/neurodata` | Carga CSV/GeoJSON/imágenes/documentos con validación, SHA-256, procedencia, licencia, marca `is_simulated`. Funcional. |
| NEUROVISION IA | `modules/neurovision` | OpenCV **clásico y determinista** (sin modelos entrenados): filtros, bordes, cambios entre imágenes. Sin clasificación/segmentación/detección. |
| NEURO TRAINING CORE | `modules/neurotraining` | scikit-learn sobre CSV registrados: RF, regresión logística, HistGB, MLP; división aleatoria o espacial; joblib + SHA-256. PyTorch opcional (no instalado). |
| NEURO PREDICTION ENGINE | `modules/neuroprediction/ledger.py` | **No es un motor de predicción**: es un catálogo que clasifica los resultados existentes en 7 tipos. No hay probabilidad calibrada ni horizonte temporal. |
| NEURO 3D LAB | `modules/neuro3d` + `Neuro3DLab.tsx`, `EscenariosLab.tsx` | Terreno DEM real en Three.js + ciudad sintética con 5 fenómenos ilustrativos. |
| FRACTURING NEURAL ROCKFALL | `modules/simulator/fracturing.py` | Fracturamiento representativo sobre el motor de rocas (masa conservada, energía nunca creada). La parte **"neural" no existe**. |
| NEURO AGENT CORE | `modules/neurovoice/orchestrator.py`, `agent.py` | Agente con herramientas registradas, permisos, confirmación de acciones; intención por MLP local de n-gramas; LLM local opcional. |
| NEUROVOICE IA | `modules/neurovoice` + `frontend/.../assistant/voice` | STT del navegador (Web Speech), TTS Piper local o del navegador. |
| NEURO AUTOMATION ENGINE | `integrations/n8n` + `api/automation` | Cliente n8n con firma de eventos. **BLOCKED**: n8n no configurado. |
| NEURO MAP ENGINE | `MapPage.tsx` (MapLibre GL 6) + `api/territories`, capas GeoJSON | No es un módulo backend propio; mapa web con capas reales. |

## 4. Python y aprendizaje automático

### 4.1 Qué hace Python
Todo el servidor (FastAPI), el procesamiento numérico y geoespacial, el entrenamiento, la evaluación y las
simulaciones. Librerías **realmente importadas** (archivos en `backend/app` + `scripts`):
NumPy (41) · Rasterio/GDAL (11) · scikit-learn (8) · SciPy (6) · pandas (4, solo ROCK LAB) · OpenCV (1) ·
joblib (1) · PyTorch (1, **opcional y no instalado**). **No se usan** TensorFlow, Keras, GeoPandas, Shapely, PyProj,
XGBoost, LightGBM ni ONNX.

| Función | Archivos |
|---|---|
| Procesar datasets | `neurodata` (API), `disasters/inventory.py`, `rocklab/canonical.py`, `rocklab/experiments/experiment_data.py` |
| Entrenar | `neurotraining/trainer.py`, `deepnet.py`, `campaigns.py`, `rocklab/experiments/experiment_runner.py`, `experiment_models.py` |
| Inferencia | `neurotraining/service.py` (predicción con modelo registrado, verifica SHA-256 antes de cargar) |
| Evaluar | `disasters/validation.py`, `disasters/external.py`, `validation/engine.py`, `rocklab/experiments/experiment_metrics.py` |
| Geoespacial | `environmental/remote.py` (STAC Sentinel-2), `environmental/raster.py` (NDVI, cambios), `neuro3d/dem.py`, `disasters/terrain_vars.py`, `disasters/geology.py` |
| Simulación | `simulator/rockfall.py`, `impact.py`, `fracturing.py`, `neurosim/*` (hydro, swe, sediment, stability, evacuation), `neuro3d/hazards.py`, `volcanic/laharz.py` |
| Trabajos en segundo plano | `core/jobmanager.py`, `neurotraining/job_handlers.py` |

### 4.2 Proceso de entrenamiento real (por etapa)

| Etapa | ¿Existe? | Evidencia |
|---|---|---|
| 1. Adquisición | Sí | Carga manual (NEURODATA); descarga DEM Copernicus y Sentinel-2 (`environmental/remote.py`); inventario INGEMMET importado |
| 2. Inspección | Sí | Validación de columnas, filas, coordenadas al cargar; `experiment_data.py` informa duplicados y cobertura |
| 3. Limpieza | Parcial | Rechazo de filas inválidas y duplicados exactos; sin limpieza avanzada |
| 4. Anotación/etiquetado | No como herramienta | Las etiquetas vienen del inventario (eventos) y **pseudo-ausencias** generadas a ≥300 m |
| 5. Preparación | Sí | `rocklab/canonical.py` (datasets v1, v2 con SHA-256 y manifiesto) |
| 6. Ingeniería de variables | Sí | Pendiente, elevación, curvatura, TPI, distancia a cauce, NDVI, litología (`terrain_vars.py`, `geology.py`) |
| 7. División | Sí | Aleatoria y **espacial por bloques con zona de exclusión** (500 m en ROCK LAB) |
| 8. Selección de modelo | Sí | Multiverso de ROCK LAB: 9 algoritmos incluidas líneas base nulas |
| 9. Entrenamiento | Sí | scikit-learn, `n_jobs=1` (equipos de 4 GB) |
| 10–12. Validación / prueba / evaluación | Sí | AUC, IC95 por bloques, PR-AUC vs azar, Brier, matriz de confusión, Youden; prueba sellada en `validation/engine.py` |
| 13. Serialización | Sí | `joblib.dump` + SHA-256 (`trainer.py:311`) |
| 14. Registro de modelos | Sí (código) | Tabla `ai_models`; un modelo con datos simulados **nunca** puede pasar a «validado» |
| 15. Inferencia | Sí (código) | `neurotraining/service.py` |
| 16. Monitoreo/mejora | No | No hay seguimiento de deriva ni reentrenamiento automático |

**Hecho clave:** en la BD local real la tabla `ai_models` tiene **0 filas**: hoy no hay ningún modelo entrenado y
registrado en esta instalación. Las pruebas automáticas sí entrenan y registran modelos sobre BD temporales.

### 4.3 Inventario de entrenamientos y experimentos

| ID / grupo | Dominio | Dataset | Muestras | Modelo | Estado | Métricas (validación espacial) | Checkpoint | Reproducible | Validación |
|---|---|---|---|---|---|---|---|---|---|
| ROCK LAB `auto1000` + piloto (EXP-0001…1000, EXP-00001…) | Movimientos en masa, Huaraz–Callejón de Huaylas | `rocklab_v1/v2` (INGEMMET + DEM Copernicus) | 724 filas: 181 eventos + 543 pseudo-ausencias | 9 algoritmos (ver abajo) | 1 569 resultados en disco; campaña `auto1000` completada 1000/1000 | Mejor AUC real 0,830 (EXP-0359, extra_trees, proceso 1300, IC95 0,764–0,890, PR-AUC 0,34 vs azar 0,11) | `data/rocklab/experiments/*.json` (resultados, no pesos) | Sí: semilla + `config_hash` por experimento | **Multiverso descriptivo, no validado** (lo dice el propio informe) |
| ROCK LAB sintéticos | Igual | Escenarios sintéticos | — | Varios | 110 resultados | AUC mediana 0,682 | — | Sí | **SINTÉTICO**, no es evidencia |
| Validación de susceptibilidad (10 ejecuciones, 1 error) | Susceptibilidad, zona A | DEM + inventario INGEMMET | 181 eventos | Índice heurístico por pendiente y regresión | `runs` ok | Pendiente sola AUC ≈ 0,49–0,51 (no discrimina); modelo con sesgo de elevación corregido AUC ≈ 0,74 vs elevación sola 0,70 | — | Semilla 42 | Interna (espacial) |
| Misión 2.1 validación externa (zonas N y E) | Susceptibilidad | Entrena en A, evalúa en zonas externas | 160 (N) y 181 (E) eventos externos | Variables simples | `datasets/resultados/*.json` | Pendiente AUC 0,43 (N) / 0,46 (E): **peor que azar**; elevación AUC 0,77 (N) / 0,79 (E) | — | Sí (protocolo prerregistrado) | **Validación geográfica independiente** (la única del proyecto) |
| Modelos de NEURO TRAINING en la BD real | — | — | — | — | **0 modelos** | — | — | — | No hay |

AUC por algoritmo en experimentos ROCK LAB reales (n · mediana · máximo): random_forest 276 · 0,731 · 0,827 ·
extra_trees 159 · 0,719 · 0,830 · logistic 567 · 0,712 · 0,819 · hist_gradient_boosting 97 · 0,700 · 0,801 ·
decision_tree 222 · 0,636 · 0,774 · **mlp (la red neuronal) 105 · 0,550 · 0,718** · línea base nula 0,500.
**La red neuronal es el peor modelo no trivial** con estos datos (724 filas, 5 variables): es lo esperable en datos
tabulares pequeños.

### 4.4 Evaluación científica

- **Rendimiento de entrenamiento:** no se informa como métrica de éxito (correcto).
- **Validación:** validación cruzada espacial con bloques y zona de exclusión → evita la fuga por autocorrelación espacial.
- **Prueba:** `validation/engine.py` admite **una sola** evaluación «test» sellada por protocolo.
- **Validación geográfica independiente:** solo la Misión 2.1 (zonas N y E). Resultado honesto: la pendiente no
  generaliza; la elevación sí discrimina, pero probablemente por **sesgo de muestreo** del inventario (lo concluye el
  propio sistema).
- **Validación científica:** ninguna salida está revisada por expertos ni publicada. **No hay modelo validado.**
- **Despliegue operativo:** no existe (todo local; nube BLOCKED, ver §19).

Riesgos detectados y cómo los trata el código: fuga de datos (división espacial + exclusión 500 m: mitigado);
desbalance (1:3 global, ~1:17 para el proceso 1100: se informa PR-AUC contra el azar y se prueban 5 estrategias de
balance); pocas muestras (33 eventos en 1100 → IC95 amplios); pseudo-ausencias (las «ausencias» no son ausencias
observadas); **significado de los códigos INGEMMET no confirmado**; sobreajuste (MLP y árbol rinden peor que la
regresión logística: señal de sobreajuste de modelos complejos).

Lectura de métricas: **accuracy** engaña con desbalance (predecir siempre «no evento» da 75 %); **precision** baja
(0,12–0,42) = muchas falsas alarmas; **recall** = eventos detectados; **F1** combina ambos en un umbral; **ROC-AUC**
mide ordenación, no probabilidad; **PR-AUC** es la métrica honesta con desbalance y debe compararse con su azar.

**No hay base para prometer 98 % de exactitud ni prevención de desastres.**

## 5. Aplicaciones ambientales y geológicas

| Aplicación | Entradas / fuentes | Procesamiento | Salidas | Estado | Límite principal |
|---|---|---|---|---|---|
| Caída de rocas | DEM Copernicus o sintético, parámetros de bloque | Masa concentrada SI, rebote con coeficientes declarados, trayectorias múltiples con semilla, fracturamiento | Trayectorias, alcance, energía, «frecuencia de paso» (no es probabilidad) | EXPERIMENTAL | Sin calibración con eventos reales |
| Deslizamientos | DEM, inventario INGEMMET, litología | Talud infinito (FS) en NEUROSIM; susceptibilidad estadística validada | Mapas de FS, AUC | EXPERIMENTAL | Parámetros geotécnicos supuestos |
| Flujos de detritos / huaycos | DEM | Aguas someras 2D (HLL) + sedimentos (Partheniades) en NEUROSIM; autómata celular en 3D LAB; LAHARZ sin API | Profundidad, alcance | EXPERIMENTAL | Sin calibración |
| Inundación | DEM, lluvia | Local-inercial (Bates et al. 2010) en NEUROSIM; «bañera» en 3D LAB | Lámina de agua | EXPERIMENTAL | No hidrológicamente calibrado |
| Análisis de terreno | DEM | Pendiente, curvatura, TPI, D8, acumulación | Rásteres derivados | OPERATIONAL | Resolución del DEM (≈30 m) |
| Monitoreo ambiental / vegetación | Sentinel-2 L2A (STAC Earth Search, sin claves) | NDVI y detección de cambios por bloques | Rásteres NDVI/cambio | PARTIALLY OPERATIONAL | Sin serie temporal ni clasificación de cobertura; requiere internet |
| Exposición de infraestructura | GeoJSON de obra + escenario | Intersección con escenario demostrativo | Informe de sitio | EXPERIMENTAL | Escenario hipotético |
| Imágenes satelitales | Sentinel-2 | Descarga parcial por rangos HTTP | Recortes | PARTIALLY OPERATIONAL | Sentinel-1/InSAR no implementados |
| Geología | Litología/geomorfología INGEMMET | Variables categóricas | Uso en modelos | PARTIALLY OPERATIONAL | NEUROGEO (geoquímica, geofísica) 0/5 |

Real vs. sintético: las ejecuciones guardan `is_simulated`/`is_synthetic` y el catálogo `ledger.py` las separa.

## 6. NEURO 3D LAB y simulaciones

- **Tecnología:** Three.js 0.187 (WebGL) en `frontend/src/maps/Terrain3D.tsx` y `ScenarioScene3D.tsx`.
- **Terreno:** malla desde DEM real (`neuro3d/dem.py`, EPSG:4326 con corrección de píxel por latitud) o rejilla
  sintética 64×64 (`neuro3d/hazards.py`).
- **Partículas y animación:** `THREE.Points`; render solo durante animación/interacción (ahorro en equipos de 4 GB).
- **Controles:** reproducir/pausa, velocidad, línea de tiempo, comparación de escenarios, mitigaciones.

| Simulación | Interactiva | Física | Etiqueta |
|---|---|---|---|
| Caída de rocas (SIMULATOR) | Sí | **Simplificada pero física** (masa concentrada, gravedad exacta, impacto con restitución) | Experimental |
| Caída de rocas (3D LAB) | Sí | Ilustrativa (ángulo de Fahrböschung) | SYNTHETIC / NOT FIELD VALIDATED |
| Deslizamiento | Sí | Ilustrativa (3D LAB); talud infinito en NEUROSIM | Igual |
| Huayco / flujo | Sí | Autómata celular (3D LAB); aguas someras 2D en NEUROSIM | Igual |
| Inundación | Sí | Llenado «bañera» (3D LAB); local-inercial en NEUROSIM | Igual |
| Polvo (nuevo hoy) | Sí | Advección-difusión simplificada | Igual |

**Ninguna simulación es una predicción física validada.** Las mitigaciones tienen efectos declarados, no físicos.

## 7. Agente, modelo de lenguaje y voz

**NEURO AGENT CORE** (`neurovoice/orchestrator.py`): recibir → interpretar → planificar → verificar permisos →
confirmar si modifica algo → ejecutar herramienta registrada → informar. Intención: **MLP de scikit-learn sobre
n-gramas** entrenado con frases de ejemplo (local, sin internet). Límite de pasos, sin reintentos automáticos de
acciones, cada herramienta verifica el rol en el servidor.

**LLM local** (`neurovoice/local_llm.py`): llama.cpp b12929 (`llama-server`, API compatible OpenAI en
127.0.0.1:8081) + **Qwen2.5-0.5B-Instruct Q4_K_M (licencia Apache 2.0)**, ≈470 MB. Solo responde cuando ninguna
herramienta encaja; recibe el contexto real del sistema; respuestas etiquetadas como generadas. Medido hoy: ≈12 s por
respuesta en i5-2410M; **calidad pobre**. Requisito real: ≈1 GB RAM libre. Contexto: historial corto + resumen del
sistema (2048 tokens). Errores: si el servidor no responde, se usa el modo alternativo y se informa `llm_error`.
Estado: **PARTIALLY OPERATIONAL** (integración probada; calidad insuficiente). En pruebas se desactiva.

**NEUROVOICE:** STT = Web Speech API del navegador (depende del navegador; en Chrome el audio puede procesarse en
servidores de Google). TTS = **Piper (MIT) + voz `es_MX-claude-high` (Apache 2.0)**, sintetizada por el backend
(`piper_tts.py`, `POST /api/neurovoice/tts`); F0 mediano medido 175 Hz (rango femenino; deducido de la señal, no de
ficha del autor); fallback a voz del navegador. Idiomas: solo español probado; inglés/portugués/quechua/aimara
**PLANNED**. Offline: Piper sí; STT del navegador no garantizado.
Probado: síntesis real por API (WAV válido). **No probado en navegador** (la extensión de Chrome no conectó).

## 8. Backend

- **Framework:** FastAPI + Uvicorn, 175 rutas. **Persistencia:** SQLAlchemy 2 + Alembic (cabeza `e7b2c4d6f8a1`,
  aplicada a la BD real hoy), SQLite.
- **Autenticación:** PBKDF2 (librería estándar), sesiones con token, 3 roles (`roles`: 3 filas), auditoría
  (`audit_logs`: 46 filas); lista blanca de escrituras para el rol lector probada en `test_integration.py`.
- **Job Manager** (`core/jobmanager.py`): tabla `jobs`, estados queued…resumable, prioridad, deduplicación, pausa,
  cancelación, registro y recursos; un hilo trabajador; `recover()` al arrancar.
- **Independencia del frontend:** los trabajos corren en el hilo del servidor; el navegador solo consulta
  (`JobsPanel.tsx`). Recargar la página no afecta.
- **Recuperación probada hoy con un reinicio real** (BD de prueba): campaña de 16 experimentos, servidor matado con
  4/16 → al reiniciar se recuperó y completó 16/16, **0 duplicados, 0 perdidos**.
- **Checkpoints:** campañas por `next_index`; ROCK LAB guarda cada experimento en su JSON. Un entrenamiento individual
  **no tiene checkpoint** (se repite completo).
- **Restricción:** un solo worker (el candado de trabajos es por proceso). SQLite → un solo servidor.

## 9. Frontend

React 19 + Vite 8 + TypeScript 7; Three.js; MapLibre GL 6. 22 páginas: inicio, mapa, NEURODATA, entrenamiento,
laboratorio de investigación, simulador, NEUROSIM, 3D LAB, escenarios, NEUROVISION, terreno, desastres, ambiente,
biodiversidad, construcción, predicción, validación, alertas, voz, sistema, inicio de sesión.
**Todas las páginas llaman a endpoints reales** (`grep "/api/"`: de 3 a 19 llamadas por página); no se encontraron
pantallas de maqueta ni datos inventados. Las capacidades no implementadas aparecen marcadas como pendientes.
Permisos: el servidor decide (403 por rol, probado en `test_integration.py`); no se auditó pantalla por pantalla si
la interfaz oculta cada acción no permitida (UNVERIFIED).

## 10. Pruebas y calidad

| Conjunto | Ejecutado | Resultado |
|---|---|---|
| Backend (pytest, 48 archivos) | Hoy, suite completa | **390 pasan, 0 fallan, 1 omitida** (`test_redes.py:72`, prevista: solo se ejecuta sin PyTorch), 0 errores, código de salida 0 · log `D:\neuro_runtime\logs\auditoria_suite.log` |
| Frontend (`node --test`, 3 archivos) | Hoy | **23 pasan, 0 fallan, 0 omitidas** |
| Tipos (`tsc --noEmit`) | Hoy | **0 errores** |
| Build (`vite build`) | Hoy | **Correcto** |
| CI GitHub (`pruebas.yml`) en `800d23f` | Hoy | **backend ✓ frontend ✓** (corrida 46952342934) |
| Linter | — | **No configurado** (ni ESLint ni Ruff/Flake8) |

Pruebas de modelos/datos/simulación existentes: `test_training.py`, `test_redes.py`, `test_rocklab.py`,
`test_external_validation.py`, `test_validation_engine.py`, `test_rockfall_engine.py`, `test_fracturing.py`,
`test_neurosim*.py`, `test_escenarios.py`, `test_jobmanager.py`, `test_llm_voz.py` (incluye síntesis Piper real).
`test_current_file`, `test_model_file` y archivos «TM»: **no existen** en el repositorio, las copias portátiles ni el
worktree de Supabase (búsqueda hecha hoy). Quedan 9 `_tmp_*.py` sin versionar (ignorados por Git) con propósito no
del todo claro; no se borraron.

## 11. Disciplinas de ingeniería presentes (con evidencia)

| Disciplina | Rol | Evidencia concreta | Nivel |
|---|---|---|---|
| Arquitectura de software | Módulos con descriptor, registro, capas API/servicio/modelo | `neurocore/registry.py` | Implementada |
| Backend | API, auth, trabajos persistentes | `api/`, `core/` | Implementada |
| Frontend / HCI | SPA, 3D, mapas, voz, accesibilidad («reducir movimiento») | `frontend/src` | Implementada |
| Ingeniería de datos | Procedencia, SHA-256, manifiestos, licencias | `neurodata`, `datasets/manifiestos` | Implementada |
| Machine learning | Entrenamiento y evaluación tabular | `neurotraining`, `rocklab` | Implementada (sin modelo validado) |
| Deep learning | Red profunda PyTorch | `deepnet.py` | **Solo código opcional; torch no instalado** |
| Visión por computador | OpenCV clásico | `neurovision/processing.py` | Básica, sin modelos |
| SIG / geoespacial / teledetección | DEM, NDVI, STAC, reproyección por latitud | `environmental`, `neuro3d/dem.py` | Implementada (básica) |
| Modelado numérico / simulación | Aguas someras HLL, local-inercial, masa concentrada, talud infinito | `neurosim/*`, `simulator/*` | Implementada, no calibrada |
| Validación científica | Protocolos prerregistrados, prueba sellada, validación externa | `validation/engine.py`, `disasters/external.py` | **Punto fuerte del proyecto** |
| MLOps | Registro de modelos, hashes, campañas, cola de trabajos | `ai_models`, `jobmanager.py` | Parcial (sin monitoreo) |
| DevOps | CI en GitHub, migraciones, lanzador `.bat`, Dockerfile | `.github/workflows`, `Dockerfile` | Parcial (Dockerfile sin construir) |
| Ciberseguridad | PBKDF2, roles, auditoría, TLS verificado, allowlist de hosts, secretos fuera de Git | `core/security.py`, `core/tls.py` | Implementada para uso local |
| Ingeniería ambiental/geológica | Dominio de los modelos | Inventario INGEMMET, LAHARZ, talud infinito | Aplicada sin validación de campo ni revisión experta |

## 12. Matriz de estado funcional

| Componente | Estado | Evidencia |
|---|---|---|
| Autenticación y roles | OPERATIONAL | `test_auth.py`, `test_integration.py` |
| NEURODATA (carga y procedencia) | OPERATIONAL | `test_neurodata.py`, 26 registros en BD real |
| Job Manager y recuperación | OPERATIONAL | `test_jobmanager.py` + reinicio real verificado |
| Análisis de terreno (DEM) | OPERATIONAL | `test_terrain*.py`, 5 ejecuciones `dem` |
| Simulador de caída de rocas | EXPERIMENTAL | `test_rockfall_engine.py`, 6 ejecuciones reales |
| FRACTURING NEURAL ROCKFALL | EXPERIMENTAL (parte neural PLANNED) | `test_fracturing.py` |
| NEUROSIM (agua, sedimentos, estabilidad) | EXPERIMENTAL | `test_neurosim*.py` |
| NEURO 3D LAB / escenarios | EXPERIMENTAL (ilustrativo) | `test_neuro3d.py`, `test_escenarios.py` |
| NEURO TRAINING (código) | PARTIALLY OPERATIONAL | `test_training.py`, `test_redes.py`; **0 modelos en BD real** |
| ROCK LAB multiverso | EXPERIMENTAL | 1 569 resultados, sin API/panel |
| Validación externa de susceptibilidad | OPERATIONAL (como procedimiento); resultado: el modelo no generaliza | `datasets/resultados/` |
| NEURO PREDICTION | PARTIALLY OPERATIONAL (catálogo; no predice) | `ledger.py`, `predictions`: 0 filas |
| NEUROVISION | PARTIALLY OPERATIONAL | `test_neurovision.py` |
| Ambiental (Sentinel-2, NDVI) | PARTIALLY OPERATIONAL | `test_environmental.py`, 1 ejecución `ndvi` |
| Agente (herramientas) | OPERATIONAL | `test_agent.py`, `test_neurovoice.py` |
| LLM local | PARTIALLY OPERATIONAL | `test_llm_voz.py`; calidad pobre |
| Voz Piper | OPERATIONAL en API; UNVERIFIED en navegador | `test_llm_voz.py` |
| STT (reconocimiento de voz) | UNVERIFIED | Depende del navegador |
| Supabase (réplica) | PARTIALLY OPERATIONAL / BLOCKED sin clave | `test_supabase.py` |
| Automatización n8n | BLOCKED | Sin `N8N_URL` |
| Volcánico (LAHARZ) | EXPERIMENTAL, sin API | `modules/volcanic` |
| NEUROGEO, minería, industrial | PLANNED | 0 capacidades implementadas |
| Despliegue en nube | BLOCKED | Railway sin plan; Vercel sin acceso |
| Alertas automáticas | PLANNED | Descriptor |

## 13. Análisis de brechas

| Prio. | Problema | Evidencia | Impacto | Corrección | Complejidad | Depende de |
|---|---|---|---|---|---|---|
| **P0** | El repositorio de GitHub es **PÚBLICO**; el encargo exige privado | `gh repo view` → `PUBLIC` | Cualquiera ve código, manifiestos y métricas derivadas de INGEMMET | Cambiar a privado en GitHub (acción del dueño) **o** confirmar que se acepta público | Baja | Decisión del usuario |
| **P0** | Métricas y manifiestos derivados de datos INGEMMET publicados; `storage.py` contempla licencias «uso interno» | `datasets/resultados/*.json`, `datasets/manifiestos/*.json` | Posible incumplimiento de licencia | Revisar licencia INGEMMET antes de mantenerlos públicos | Baja | Licencia |
| P1 | **No hay ningún modelo entrenado y registrado** en la instalación real | `ai_models` = 0 | Predicción no utilizable fuera de pruebas | Entrenar y registrar en el equipo de 16 GB con datos reales; marcar como experimental | Media | Datos |
| P1 | Ningún modelo validado; la validación externa muestra que la pendiente no generaliza y la elevación refleja sesgo | Misión 2.1 | No apto para decisiones | Más inventario, ausencias observadas, revisión experta | Alta | Datos y expertos |
| P1 | Despliegue en nube bloqueado | Railway: prueba expirada; Vercel: sin acceso; Dockerfile sin construir | No hay acceso remoto | Elegir hosting; construir y probar la imagen | Media | Pago / autorizaciones |
| P1 | Licencia de `frontend/public/fondo-montanas.jpg` desconocida | `docs/DESPLIEGUE_VERCEL.md` | Riesgo legal en público | Sustituir o confirmar | Baja | — |
| P2 | LLM de 0,5B con calidad pobre | Prueba manual | Respuestas poco útiles | Modelo 1,5B–3B en el equipo de 16 GB | Baja | Hardware |
| P2 | Sin linter | — | Calidad de código no vigilada | Añadir Ruff + ESLint al CI | Baja | — |
| P2 | Descriptor de NEUROVOICE desactualizado (LLM marcado pendiente) | `registry.all()` | Estado engañoso | Actualizar descriptor | Baja | — |
| P2 | Entrenamiento individual sin checkpoint | `job_handlers.py` | Se repite tras un corte | Checkpoints para modelos iterativos | Media | — |
| P2 | SQLite + un solo worker | `config.py`, `jobmanager.py` | No escala a varios usuarios | Postgres + cola externa si se despliega | Alta | Hosting |
| P2 | Voz y STT no probados en navegador | — | UNVERIFIED | Prueba manual con micrófono | Baja | — |
| P3 | Módulo volcánico sin API ni registro | `modules/volcanic` | Código inaccesible | Registrar o archivar | Baja | — |
| P3 | 9 ramas locales antiguas (todas ya integradas) y 9 `_tmp_*.py` | `git branch` | Desorden | Limpiar tras revisión | Baja | — |
| P3 | NEUROGEO, minería, industrial, Sentinel-1/InSAR, segmentación, alertas automáticas | Descriptores | Funciones ausentes | Roadmap | Alta | Datos |

**Obligatorio para cerrar:** P0 (visibilidad y licencias) y la decisión de hosting si se quiere acceso remoto.
**Opcional:** el resto.

## 14. Requisitos de hardware

| Uso | Mínimo comprobado | Recomendado |
|---|---|---|
| Plataforma completa + pruebas | 3,9 GB RAM, i5-2410M, Windows 10 (equipo de esta auditoría) | 8 GB |
| + LLM 0,5B | +≈1 GB RAM libre | — |
| LLM 1,5B–3B, campañas grandes | — | 16 GB RAM (equipo principal) |
| Disco | ≈1 GB proyecto + ≈0,6 GB runtime IA | SSD |
| GPU | No usada | No necesaria |

## 15. Preparación para GitHub

- Rama actual `master` = `origin/master` = `4626627`; 0 cambios sin confirmar (salvo este informe); 0 stashes;
  **ninguna rama con commits sin integrar** en `master`. 94 commits desde el 2026-11-22.
- Secretos: búsqueda en **todo el historial** (`sb_secret_`, `sk-`, JWT, `ghp_`, AKIA, claves privadas): **ninguno**
  (la única coincidencia es la expresión regular de un detector). `.env`, BD, cargas, `data/rocklab` y `node_modules`
  están ignorados y nunca se versionaron.
- Archivos grandes: solo `datasets/rocklab/manifests/plan_auto10000.json` (9 MB). **Git LFS no es necesario.**
- Datos personales: no se encontraron correos ni identificadores personales en archivos versionados. La URL pública
  del proyecto Supabase aparece en `.env.example` y en el `.bat` (no es secreta).
- **Pendiente:** el repositorio es público (P0).

## 16. Preparación para despliegue

Local: **listo** (`ABRIR_NEUROAMBIENTAL.bat`, `scripts\iniciar.bat`). Nube: preparado pero **no desplegado**:
`Dockerfile` + `scripts/railway_start.sh` (sin construir), guía `docs/DESPLIEGUE_VERCEL.md`. Bloqueos: plan de
Railway, autorización de Vercel, licencia de la imagen de fondo.

## 17. Recomendaciones finales

1. Decidir la visibilidad del repositorio y revisar la licencia de los derivados de INGEMMET (P0).
2. No presentar ninguna salida como predicción: el único resultado independiente dice que el modelo no generaliza.
3. En el equipo de 16 GB: entrenar y registrar un primer modelo real (como EXPERIMENTAL) y cambiar el LLM a 1,5B–3B.
4. Priorizar datos (ausencias observadas, más eventos, confirmación de códigos INGEMMET) por encima de modelos más
   complejos: la red neuronal ya rinde peor que la regresión logística.
5. Añadir linter al CI y actualizar los descriptores desactualizados.
6. Elegir hosting solo si hace falta acceso remoto; mientras tanto la plataforma local es la versión operativa.
