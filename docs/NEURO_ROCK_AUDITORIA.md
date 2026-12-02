# NEURO-ROCK TRAINING LAB — Auditoría inicial (Fase 1)

- **Fecha:** 25 nov. 2026.
- **Repositorio auditado:** `D:\Proyectos\neuroambiental-ia` (el repositorio real, con `.git` y remoto en GitHub).
- **Rama / commit:** `master` · `91a419d` · «Misión 2.2 · Fases 10–11: estancamiento en depresiones, reintento de Overpass y documentación».
- **Método:** todo lo que aparece como *medido* se ejecutó en este equipo durante la auditoría. Lo que proviene de documentación del proyecto se marca como *[doc]*. Nada se estimó como si fuera una medición.
- **Alcance:** esta fase **no** descarga datasets, **no** instala dependencias, **no** entrena modelos y **no** modifica código. El único archivo creado es este documento.

---

## 1. Resumen ejecutivo

1. **Este es el equipo secundario de 4 GB, no el equipo principal de 32 GB.** Con 4 GB de RAM, 2 núcleos y una GPU Intel HD 3000 sin CUDA, aquí se puede diseñar, programar, ejecutar pruebas ligeras y validar pipelines con muestras pequeñas; **no** se puede entrenar un detector de imágenes sobre 3.921 fotografías ni una red de segmentación geoespacial.
2. **El proyecto ya tiene más de lo que el plan supone.** Existen NEURODATA, NEURAL TRAINING (scikit-learn), NEUROVISION (OpenCV determinista) y **NEURO 3D SIMULATOR** con un motor de caída de rocas verificado y etiquetado como escenario no calibrado. El laboratorio debe **extender** esos módulos, no reconstruirlos.
3. **La brecha real no es «crear un simulador»: es crear el laboratorio de datos y modelos que hoy no existe.** No hay `notebooks/`, no hay datasets de imágenes, no hay `torchvision`, no hay modelos registrados (0 en la base) y NEUROVISION no tiene clasificación, detección ni segmentación implementadas.
4. **El disco de trabajo es D: (185,8 GB libres).** C: tiene solo 5,8 GB libres; todo lo nuevo debe ir a D: y las cachés de pip/uv también.
5. **No se descargó ningún dataset.** Las licencias y tamaños de MRDataset, Highway Rockfall, Yosemite, Landslide4Sense y Noamundi siguen **sin verificar**. La Fase 2 (catálogo) debe hacerlo antes de pedir autorización de descarga.

---

## 2. Equipo medido

| Elemento | Valor medido |
|---|---|
| Sistema operativo | Windows 10 Pro 10.0.19045, 64 bits |
| Procesador | Intel Core i5-2410M @ 2,30 GHz · 2 núcleos · 4 hilos |
| RAM total | **4.030 MB (≈3,94 GB)** |
| RAM libre durante la auditoría | **592 MB** (fluctúa; es el dato más limitante) |
| GPU | Intel HD Graphics 3000 · 1.791 MB compartidos · **sin CUDA** |
| Disco C: | 5,8 GB libres de 194,8 GB |
| Disco D: | **185,8 GB libres** de 251,8 GB |
| Python | 3.14.7 (`C:\Python314`) |
| Node.js / npm | v24.20.0 / 12.2.0 |
| Antivirus registrado | Windows Defender (el proyecto documenta historial de Avast; no se detectó Avast activo en esta sesión) |

**Consecuencia operativa:** el perfil de trabajo debe ser el «ligero». Un proceso de más de ≈300 MB puede agotar la RAM si hay un navegador abierto. El propio proyecto ya sufrió una parada del servidor por memoria *[doc]*.

---

## 3. Entorno Python: dos entornos distintos

El proyecto usa el Python del sistema con dependencias en `backend\.deps` (instaladas con `pip --target`, no un `.venv`, por el historial de antivirus que eliminaba ejecutables *[doc]*). Eso crea **dos entornos con versiones diferentes**:

| Paquete | Python global | `backend\.deps` (vía `PYTHONPATH`) |
|---|---|---|
| numpy | 2.5.3 | 2.5.5 |
| pandas | 3.0.6 | — |
| scikit-learn | 1.9.1 | 1.9.1 |
| OpenCV | 5.0.0 (`opencv-contrib-python` + `opencv-python`) | 4.14.0 (`opencv-python-headless`) |
| rasterio | **no instalado** | 1.5.2 |
| scipy | 1.18.1 | — |
| torch | **2.14.1+cpu** (CUDA: `False`, 2 hilos) | — |
| torchvision | **no instalado** | — |
| matplotlib / seaborn | 3.11.2 / 0.13.2 | — |
| ipykernel / nbformat / nbconvert | 7.4.0 / 5.11.1 / 7.17.2 | — |
| JupyterLab / Notebook (servidor) | **no instalado** | — |
| geopandas / shapely / xarray | **no instalados** | — |
| ultralytics (YOLO) | **no instalado** | — |

- `backend\.deps` pesa **446,4 MB** y contiene 86 directorios de paquetes.
- **Riesgo de versión:** un notebook que importe `cv2` sin `PYTHONPATH` usará OpenCV 5.0; el backend usa 4.14. Un experimento debe declarar con qué entorno se ejecutó. Esto debe quedar resuelto en el diseño del laboratorio, no dejarse al azar.
- **Torch existe y es CPU.** Es una base real para el laboratorio, pero con 4 GB de RAM el tamaño de lote y el modelo deben ser minúsculos. No hay `torchvision`, que es necesario para modelos de visión y transformaciones.
- **No hay servidor Jupyter.** Se puede ejecutar un notebook con `jupyter nbconvert --execute` o `nbclient` sin levantar JupyterLab. Instalar JupyterLab es posible pero añade RAM y tamaño; debe decidirse con el usuario.

---

## 4. Estado del repositorio

| Comprobación | Resultado medido |
|---|---|
| Repositorio real | `D:\Proyectos\neuroambiental-ia` |
| Copia portable | `D:\NEUROAMBIENTAL_IA_PORTABLE` y `…_20261125-021126`: **sin `.git`**, son instantáneas exportadas; no se trabaja allí |
| Rama | `master`, **6 commits por delante de `origin/master`** (sin publicar) |
| Commits | 47 |
| Archivos versionados | 310 |
| Tamaño de `.git` | 1,2 MB |
| Cambios sin seguimiento | `backend/app/modules/volcanic/` (módulo LAHARZ en curso) — **no se tocó** |
| Pruebas | **227 pruebas en 24 archivos** (conteo real con `pytest --collect-only`); la última ejecución documentada fue 227 pasan *[doc]*. No se re-ejecutó la suite completa en esta auditoría para no consumir RAM |
| Frontend | `node_modules` 143,8 MB; build y pruebas de geometría documentados *[doc]* |
| Datos | `data/uploads` 52,8 MB; `data/backups` 1,3 MB |

### Contenido real de la base (`data/neuroambiental.db`)

| Tabla | Medido |
|---|---|
| `data_records` | **26** registros: 10 CSV, 8 GeoJSON, 5 DEM, 1 cobertura, 1 escenario, 1 NDVI |
| `ai_models` | **0 modelos** |
| `runs` | **34** ejecuciones: 11 validaciones de susceptibilidad, 6 escenarios rockfall, 5 DEM, 4 geología, 3 inventario, 2 validación externa, 1 NDVI, 1 escenario de susceptibilidad, 1 escenario LAHAR |
| `sim_scenarios` | **4** escenarios |

**Lectura:** el proyecto tiene datos reales y ejecuciones, pero **ningún modelo registrado ni validado**. Cualquier resultado nuevo del laboratorio nace como experimental.

---

## 5. Módulos existentes relevantes para el laboratorio

| Módulo | Estado según su descriptor | Lo que ya hace | Lo que el laboratorio aportaría |
|---|---|---|---|
| **NEURODATA** | operativo (7/7) *[doc]* | Manifiestos, procedencia, licencia, calidad, SHA-256, catálogo | Registrar los nuevos datasets de rockfall con el mismo contrato |
| **NEURAL TRAINING** | parcial (9/12 capacidades) | Entrenamiento ligero con scikit-learn, división espacial, métricas, versionado, reproducibilidad, model card | Redes PyTorch, datasets de imágenes, reanudación por épocas, detección/segmentación |
| **NEUROVISION** | parcial (3/6) | Canny, CLAHE, Otsu, ExG, ORB/RANSAC, regiones de cambio | Clasificación, detección y segmentación **con modelo entrenado**; pipeline de anotación y control de calidad |
| **NEURO 3D SIMULATOR** | operativo (7/7) | Motor de masa concentrada, DEM real, obstáculos OSM/WorldCover, trayectorias, A–D, informes, SHA-256 | Alimentarlo con detecciones y variables geoespaciales; **no** recalcular su física |
| **NEUROTERRAIN / NEURO3D** | parcial / operativo | Derivados del DEM (pendiente, orientación, TRI, curvatura), ventana física | Reutilizar los derivados en los experimentos GEO |
| **NEURODISASTER** | parcial | Inventario INGEMMET, litología, geomorfología, validación externa | Usar el inventario y la validación espacial como fuente de etiquetas |

**No duplicar:** la lógica de entrenamiento tabular, métricas, división espacial y registro de modelos ya existe en `backend/app/modules/neurotraining/trainer.py`. El laboratorio debe importarla o envolverla, no reescribirla.

---

## 6. Brechas que el laboratorio debe cubrir

1. **Datasets de imágenes con anotaciones**: no existe Dataset Manager ni carga de YOLO/VOC/COCO.
2. **Visión con aprendizaje**: no hay `torchvision`, no hay detector, no hay segmentación, no hay métricas AP/IoU/mAP.
3. **Notebooks reproducibles**: no existe `notebooks/`; no hay kernel declarado ni control de entorno.
4. **Baselines GEO comparables**: las validaciones existentes son ejecuciones del backend, no una matriz experimental con EXP-01…EXP-10.
5. **Incertidumbre y calibración**: hay Brier y métricas, pero no un protocolo de calibración/ablation sistemático en notebooks.
6. **Formato de intercambio** entre laboratorio, NEURODATA, NEUROVISION, NEURO PREDICTION y NEURO 3D SIMULATOR.
7. **Pruebas del laboratorio**: no hay pruebas de carga de dataset de imágenes, duplicados, fuga train/test, memoria, cancelación ni exportación.

---

## 7. Restricciones y riesgos

| Riesgo | Evidencia | Mitigación propuesta |
|---|---|---|
| RAM de 4 GB | 592 MB libres medidos | Perfil ligero, lotes pequeños, carga diferida, un proceso pesado a la vez, checkpoints |
| Sin GPU | `torch.cuda.is_available() == False` | CPU con modelos pequeños; entrenamiento pesado en el equipo de 32 GB o GitHub Actions |
| C: casi lleno | 5,8 GB libres | Todo en D:; `PIP_CACHE_DIR`, `UV_CACHE_DIR`, `TORCH_HOME` a D: |
| Python 3.14 y wheels | torch 2.14.1+cpu ya instalado; torchvision ausente | Verificar disponibilidad de torchvision/rasterio/geopandas para 3.14 antes de instalar; no forzar |
| Dos entornos Python | numpy 2.5.3 vs 2.5.5; cv2 5.0 vs 4.14 | Declarar el entorno del laboratorio y registrarlo en cada experimento |
| Licencias de datasets | Sin verificar | Fase 2: catálogo con licencia, acceso, tamaño y restricciones; no descargar sin autorización |
| Fuga geográfica | El proyecto ya advierte sobre splits aleatorios *[doc]* | División por bloques espaciales y pruebas de fuga |
| Datos sintéticos | Noamundi es sintético | Etiqueta obligatoria `SINTÉTICO`; nunca mezclar con validación real |
| Falsa validación | 0 modelos validados | Estados científicos explícitos; ninguna afirmación de precisión sin prueba independiente |

---

## 8. Qué no se hará en este equipo

- No se entrenará un detector sobre las 3.921 imágenes de MRDataset.
- No se descargará Landslide4Sense completo sin revisar tamaño y autorización.
- No se afirmará que un modelo «detecta caídas de rocas» por ejecutar una inferencia.
- No se presentará un escenario del simulador como evidencia de campo.
- No se instalará YOLO/Ultralytics sin verificar licencia y compatibilidad.

---

## 9. Diseño propuesto (adaptado a la arquitectura existente)

El plan original propone `src/neurovision/rockfall/`, `models/rockfall/` y `reports/rockfall/`. El repositorio no usa `src/` en la raíz y concentra la lógica en `backend/app/modules/*`. Para no romper la arquitectura ni duplicar código, propongo:

```text
notebooks/NEURO_ROCK/
  NEURO_ROCK_TRAINING_LAB.ipynb        # laboratorio por etapas, sin descargas automáticas
  README.md                            # kernel, entorno, orden de ejecución

backend/app/modules/rocklab/           # lógica reutilizable (no duplicada en el notebook)
  datasets/                            # carga, validación, deduplicación, splits
  geo/                                 # variables del DEM, baselines, validación espacial
  vision/                              # OpenCV + PyTorch, métricas, inferencia
  uncertainty/                         # calibración, bootstrap, ablation
  export/                              # formato de intercambio documentado
  descriptor.py                        # contrato NEUROCORE (capacidades honestas)

datasets/rockfall/                     # datos; fuera de Git si tamaño/licencia lo exige
  manifests/                           # JSON de procedencia y SHA-256 (sí en Git)
  raw/  interim/  processed/           # no versionados

ai/models/rockfall/                    # artefactos; no versionados
ai/evaluation/rockfall/                # métricas y comparaciones
reports/rockfall/                      # informes Markdown/JSON
docs/NEURO_ROCK_*.md                   # documentación de la misión
```

**Por qué:** el notebook importa `rocklab`; la misma función se puede llamar desde la API o desde un script. Una sola implementación científica, tres formas de ejecutarla.

**Nota:** `backend/app/modules/volcanic/` está sin seguimiento y no se toca. Cualquier cambio en `main.py`, `registry.py` o migraciones se hará después de revisar ese trabajo.

---

## 10. Plan por fases y puertas de autorización

| Fase | Entregable | ¿Requiere autorización? |
|---|---|---|
| 1. Auditoría | este documento | Hecha |
| 2. Catálogo de datasets | `docs/NEURO_ROCK_DATASETS_CATALOGO.md` con licencia, acceso, tamaño y prioridad | No descarga nada; sí requiere tiempo de verificación web |
| 3. Diseño y estructura | `rocklab` + descriptor + pruebas mínimas + `.gitignore` | Crear archivos; no destructivo |
| 4. Notebook | `NEURO_ROCK_TRAINING_LAB.ipynb` ejecutable por etapas con datos de muestra | No |
| 5. Datasets | descarga y SHA-256 de los aprobados | **Sí, dataset por dataset** |
| 6. Baselines GEO | EXP-01…EXP-10 con datos reales | Depende de F5 |
| 7. Visión | pipeline y entrenamiento pequeño; resultados honestos | Depende de F5 y del hardware |
| 8. Integración | exportación a NEURODATA/NEUROVISION/NEURO PREDICTION/SIMULATOR | No |
| 9. Pruebas y documentación | suite y 7 documentos de la misión | No |

---

## 11. Decisiones que necesito del usuario

1. **Repositorio de trabajo:** confirmo `D:\Proyectos\neuroambiental-ia`. ¿Correcto?
2. **Entorno del laboratorio:** ¿prefiere (a) usar el Python global y añadir solo lo que falte en un directorio `lab_deps` en D:, o (b) crear un entorno aislado en D: (con el riesgo de antivirus que documenta el proyecto)?
3. **Jupyter:** ¿instalamos JupyterLab (más cómodo, más RAM) o ejecutamos los notebooks con `nbconvert`/`nbclient` (más ligero)?
4. **Datasets:** ¿autoriza la Fase 2 (solo verificar licencias, enlaces y tamaños) y qué datasets quiere priorizar? Mi orden propuesto: MRDataset → Yosemite → Highway → Landslide4Sense → Noamundi (sintético).
5. **Git:** hay 6 commits locales sin publicar y un módulo `volcanic` sin seguimiento. ¿Los revisamos/empujamos antes de empezar, o el laboratorio va en una rama nueva?

---

## Anexo: cómo se midió

- Hardware: `Get-CimInstance Win32_Processor`, `Win32_OperatingSystem`, `Win32_VideoController`, `Win32_LogicalDisk`.
- Python y paquetes: `python --version`, `importlib.util.find_spec`, `pip list`, `torch.cuda.is_available()`.
- Repositorio: `git log`, `git status`, `git rev-list --count`, `git ls-files`.
- Pruebas: `python -m pytest --collect-only -q tests/backend` con `PYTHONPATH=backend\.deps;backend` → 227 pruebas en 24 archivos.
- Base de datos: consultas SQLite de solo lectura a `data/neuroambiental.db`.
- Tamaños: suma recursiva de archivos por carpeta.

**Lo que no se midió:** velocidad de entrenamiento, consumo de un entrenamiento real, licencias de datasets y disponibilidad de wheels para Python 3.14. Se verificarán en las fases correspondientes.
