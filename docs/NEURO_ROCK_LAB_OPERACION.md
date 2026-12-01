# NEURO ROCK LAB — Manual de operación

> Laboratorio reproducible de autoexperimentos GEO. Encuadre: **análisis de
> multiverso / sensibilidad**, no concurso de modelos. El «mejor» AUC de una
> tabla es un resultado descriptivo dentro de un grupo comparable; **no es un
> modelo validado**.

## 1. Qué es y qué no es

- **Es**: un plan determinista de 1.000 o 10.000 configuraciones tabulares, un
  registro SQLite, un runner secuencial reanudable y cancelable, validación
  espacial con zona de exclusión, métricas completas y un informe reproducible.
- **No es**: un sistema de producción, un modelo validado, una prueba
  independiente, ni un leaderboard. Las ausencias son pseudo-ausencias y el
  significado de los códigos INGEMMET no está confirmado.

## 2. Arquitectura

```
backend/app/modules/rocklab/
  __init__.py
  descriptor.py                  # NEUROCORE: NEURO ROCK LAB
  paths.py                       # rutas (NEURO_ROCKLAB_DIR / NEURO_ROCKLAB_DB)
  canonical.py                   # E1: v1/v2 verificadas contra el inventario
  cli.py                         # interfaz de línea de comandos
  experiments/
    experiment_config.py         # contrato, variables, algoritmos, validación
    experiment_search.py         # búsqueda aleatoria reproducible (bloque B)
    experiment_scheduler.py      # plan de 1.000 (bloques A–F)
    experiment_scheduler_large.py # plan de 10.000 (bloques A–F)
    experiment_data.py           # carga, resumen, targets, agrupación espacial
    experiment_validator.py      # validación previa contra el dataset
    experiment_models.py         # preprocesamiento dentro del pliegue + modelos (incluye MLP)
    experiment_metrics.py        # CV espacial, referencia aleatoria, métricas
    experiment_checkpoint.py     # lock de archivo, cancelación, escritura atómica
    experiment_memory_monitor.py # memoria y pausa cooperativa
    experiment_registry.py       # SQLite: campañas, experimentos, pliegues, eventos
    experiment_runner.py         # plan, run, resume, status, cancel
    experiment_comparison.py     # grupos comparables y diferencias pareadas
    experiment_report.py         # Markdown / CSV / JSON
```

Datos:
- `data/rocklab/processed/rocklab_v1.csv` (724 filas, 181 eventos, sin NDVI) — primaria.
- `data/rocklab/processed/rocklab_v2.csv` (702 filas, 180 eventos, con NDVI) — ablación.
- `data/rocklab/rocklab.db` — registro SQLite (ignorado por Git).
- `data/rocklab/experiments/EXP-XXXX.json` — artefacto de cada experimento.
- `data/rocklab/reports/` — informes.
- `datasets/rocklab/manifests/` — manifiestos versionados (sí se versionan).

## 3. Datasets canónicos

Construidos con `build-data` a partir de los dos CSV válidos de NEURODATA,
verificando cada etiqueta contra el inventario INGEMMET (≤ 100 m), y uniendo
litología (8575041e) y geomorfología (9497543f) por point-in-polygon propio.

| Versión | Filas | Eventos | Ausencias | Uso |
|---|---:|---:|---:|---|
| v1 | 724 | 181 | 543 | primaria |
| v2 | 702 | 180 | 522 | ablación NDVI |

Los tres CSV mal formados (`6436638e`, `b83db6db`, `e5256cad`) no se usan, no
se reparan y no se borran.

## 4. Plan de 1.000 experimentos

| Bloque | n | Título |
|---|---:|---|
| A | 200 | Bases y variables |
| B | 250 | Hiperparámetros |
| C | 200 | Combinaciones territoriales |
| D | 150 | Estabilidad |
| E | 100 | Balance de clases |
| F | 100 | Sintéticos / degradados |

- 900 reales + 100 sintéticos.
- Targets: `TODOS` (458), `1500` (266), `1100` (139), `1300` (137).
- Versiones: v1 (854), v2 (146).
- 1.000 hashes canónicos únicos, IDs `EXP-0001`..`EXP-1000`.
- Validación: bloques espaciales 3–5, 5 pliegues, zona de exclusión 500 m,
  referencia aleatoria solo comparativa.
- En D/E/F, cuando el algoritmo es determinista (logística) se varía la
  regularización `C` en lugar de repetir la semilla, para que cada
  configuración cambie el ajuste.

### 4.1 Plan de 10.000 (campaña `auto10000`)

| Bloque | n | Título |
|---|---:|---|
| A | 2.000 | Bases y variables |
| B | 2.500 | Hiperparámetros |
| C | 2.000 | Combinaciones territoriales |
| D | 1.500 | Estabilidad |
| E | 1.000 | Balance de clases |
| F | 1.000 | Sintéticos / degradados |

- 9.000 reales + 1.000 sintéticos; IDs `EXP-00001`..`EXP-10000`.
- 10.000 hashes canónicos únicos; el plan se rechaza si falta o sobra una
  configuración o si aparece un duplicado.
- Incluye `MLPClassifier` (entrada → capa oculta → salida) en A, B, D y F:
  una capa oculta de 32/64/128 neuronas o dos capas 64+32, activación
  ReLU/tanh/logistic, Adam o SGD, regularización L2 (`alpha`), early stopping
  con `n_iter_no_change=20` y `max_iter=500`.
- La MLP se estandariza dentro del pliegue, como la logística; nunca se ajusta
  el escalador con el pliegue de prueba.
- El balance `class_weight` de la MLP se aplica como `sample_weight` de
  entrenamiento (sklearn ≥ 1.9), no como remuestreo del pliegue de prueba.

## 5. Comandos

Ejecutar desde `backend/` (para que `app` esté en el PYTHONPATH):

```text
python -m app.modules.rocklab.cli doctor
python -m app.modules.rocklab.cli build-data
python -m app.modules.rocklab.cli plan --campaign auto1000
python -m app.modules.rocklab.cli run --campaign auto1000 --per-block 1 --blocks A,B,C,D,E
python -m app.modules.rocklab.cli status --campaign auto1000
python -m app.modules.rocklab.cli report --campaign auto1000
python -m app.modules.rocklab.cli cancel --campaign auto1000

# Campaña grande (10.000)
python -m app.modules.rocklab.cli plan --campaign auto10000 --size 10000
python -m app.modules.rocklab.cli run --campaign auto10000 --limit 200 --min-free-mb 0
python -m app.modules.rocklab.cli status --campaign auto10000
python -m app.modules.rocklab.cli report --campaign auto10000
```

Para una campaña larga se recomienda el supervisor, que encadena tandas de
200 experimentos en procesos separados y espera si la RAM baja:

```text
python scripts\rocklab_supervisor.py --campaign auto10000 --chunk 200 --min-free-mb 0 --report
```

El supervisor no duplica el trabajo: el runner tiene un candado de campaña y
el registro SQLite conserva el avance. Si el equipo se reinicia, se vuelve a
lanzar el mismo comando y continúa desde el último experimento terminado.

Reanudar:

```text
python -m app.modules.rocklab.cli resume --campaign auto1000
python -m app.modules.rocklab.cli run --campaign auto1000 --resume --limit 20
```

Reintentar fallidos:

```text
python -m app.modules.rocklab.cli run --campaign auto1000 --retry-failed
```

## 6. Memoria y tiempo (medidos)

- Campaña `auto1000`: 1.000/1.000 en ~1.372 s (~23 min), pico ~170 MB.
- Piloto de 50 de `auto10000`: 196 s en total, media 3,92 s por experimento,
  máximo 17,85 s (un random forest), pico de proceso 236,6 MB; 0 fallos y
  0 pliegues omitidos.
- MLP en el piloto: 2,1–7,2 s por experimento; el coste depende de la
  arquitectura, el solver y el early stopping.
- Campaña de 10.000 estimada: ~9–13 h en este equipo, dominada por random
  forest, extra trees, hist gradient boosting y MLP. Se ejecuta por tandas y
  se reanuda desde el registro SQLite.

Un solo entrenamiento pesado a la vez. El runner adquiere un lock de archivo
(`data/rocklab/campaign.lock`) y comprueba la bandera de cancelación entre
experimentos y pliegues.

## 7. Validación y métricas

- Partición: `GroupKFold` por bloques espaciales (cuantiles de latitud y
  longitud), zona de exclusión de 500 m.
- Todas las métricas se calculan sobre puntos no vistos (fuera de pliegue).
- Umbral principal: 0,5. Umbral secundario: Youden, elegido **solo** en
  entrenamiento.
- IC 95 % del AUC por bootstrap por bloques (`protocol.block_bootstrap_auc`).
- Métricas no aplicables se registran como `null` (N/A), nunca como 0.
- AUC no es probabilidad temporal de ocurrencia.
- La referencia aleatoria (`aleatoria_referencia`) se informa aparte y **no**
  sirve para afirmar generalización.

## 8. Reanudación, pausa y cancelación

- `run` reanuda automáticamente los experimentos `planificado` e
  `interrumpido`.
- Si la RAM libre no alcanza el margen (150 MB por defecto), la campaña se
  pausa (`pausada_memoria`) y queda reanudable.
- `cancel` escribe `data/rocklab/cancel.flag`; el runner la comprueba entre
  experimentos y pliegues, marca el experimento actual como `interrumpido` y
  detiene la campaña (`cancelada`).
- `recover_stale` convierte `en_proceso` abandonados en `interrumpido`.

## 9. Pruebas

```text
python scripts\comprobar.py
```

Ejecuta la suite completa de pytest (244 pruebas tras esta entrega) con
`PYTHONPATH=backend\.deps;backend`. Las pruebas de `test_rocklab.py` (17)
cubren: plan de 1.000, plan de 10.000, hashes, validación, métricas N/A,
registro, reanudación, lock, cancelación, comparación e informe, MLP y
datasets canónicos (omitidos si no se ha ejecutado `build-data`).

## 10. Notebooks

En `notebooks/NEURO_ROCK/`:
- `01_construccion_y_auditoria_datos.ipynb` — datasets, manifiestos, cobertura,
  duplicados.
- `02_plan_y_ejecucion_piloto.ipynb` — plan, composición, resultados del piloto.
- `03_evaluacion_y_limites.ipynb` — grupos comparables, calibración, límites.

Se ejecutan con `nbclient`/`nbconvert`, sin JupyterLab. No lanzan la campaña:
la ejecución real se hace por CLI. Una celda opcional `RUN_PILOT = False` queda
desactivada por defecto.

## 11. Estado actual

- Campaña `auto1000`: **1.000/1.000 completados**, 0 fallidos, 0 omitidos;
  informe en `data/rocklab/reports/auto1000_informe.md`.
- Campaña `auto10000`: plan de 10.000 registrado en
  `data/rocklab/plans/auto10000.json` y
  `datasets/rocklab/manifests/plan_auto10000.json`; piloto de 50/50 completado
  (0 fallidos, 0 pliegues omitidos). La campaña completa se ejecuta por tandas
  con `run --limit 200 --min-free-mb 0` y se reanuda automáticamente.
- El piloto inicial de la campaña de 1.000 (31 experimentos) se archivó en
  `data/rocklab/archive/piloto_plan_v1_2026-11-25/` para conservar la evidencia.
- El informe de 10.000 se genera al terminar; no se declara completado hasta
  que el registro SQLite tenga los 10.000 estados finales.

## 12. Límites que no cambian con los resultados

- No hay prueba independiente fuera del recorte de Huaraz.
- Las ausencias son pseudo-ausencias.
- El inventario mezcla procesos; los códigos no están confirmados.
- El NDVI es posterior a los eventos (posible fuga temporal).
- Litología/geomorfología pueden ser circulares.
- El ranking interno no sustituye una validación externa.
