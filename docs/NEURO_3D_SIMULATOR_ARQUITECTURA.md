# NEURO 3D SIMULATOR: arquitectura

Módulo NEUROCORE `simulator` (versión 1.0.0, motor `rockfall-lumped-mass 1.0.0`), API `/api/simulator`, página
`#/simulador`. Amplía NEURO 3D LAB sin modificarlo: reutiliza su DEM, su malla visual y sus convenciones.

## Componentes

| Componente lógico | Archivo | Responsabilidad |
|---|---|---|
| NEURO_3D_SCENE / NEURO_VOXEL_RENDERER | `frontend/src/maps/SimScene3D.tsx`, `simGeometry.ts` | Escena Three.js a demanda; modo vóxel (una `InstancedMesh`) y científico (superficie, curvas de nivel); trayectorias, rocas animadas, vectores, zona alcanzada, obstáculos y barreras. Misma geometría y mismas coordenadas en ambos modos |
| Terreno físico | `backend/app/modules/simulator/terrain.py` | Ventana del DEM a resolución completa en un sistema local métrico; superficie bilineal con normal exacta; pendiente, orientación, rugosidad (TRI), curvatura |
| NEURO_SIMULATION_VALIDATOR | `terrain.validate_dem`, `params.py` | CRS, resolución, faltantes, rango, punto, procedencia; parámetros con unidades, rangos físicos y fuente; estado científico |
| NEURO_ROCKFALL_ENGINE | `rockfall.py` | Masa concentrada: vuelo exacto, contacto por bisección, rebote, fricción, rodadura, despegue, parada; balance de energía |
| Trayectorias múltiples + NEURO_IMPACT_ANALYZER | `impact.py` | Dispersión con semilla; envolvente por celda del DEM; acumulación; exposición geométrica; cruce de barreras hipotéticas |
| NEURO_OBSTACLE_ENGINE | `obstacles.py` | OSM (Overpass) y ESA WorldCover por recorte, con estimación previa de tamaño; elementos con procedencia y sin efecto físico |
| NEURO_SCENARIO_MANAGER | `service.py`, tabla `sim_scenarios` | Escenarios con id y versión (familia, padre), parámetros congelados por SHA-256, ejecución, cancelación, historial, reproducción, comparación, informes |
| API | `backend/app/api/simulator.py` | Rutas REST con los roles existentes |
| NEUROVOICE | `neurovoice/simulator_answers.py` | Respuestas con la ejecución activa (`context_ref`) |

## Flujo de una simulación

1. El usuario elige un DEM de NEURODATA y un punto en la escena (la escena usa la malla visual).
2. `POST /terrain/check`: el servidor lee la ventana física y valida el DEM.
3. `POST /scenarios`: valida parámetros y unidades, congela la configuración (SHA-256) y crea la versión.
4. `POST /scenarios/{id}/run`: `jobs.exclusive` (un trabajo pesado, control de memoria), `Run(run_type=escenario_rockfall)`, progreso con `jobs.set_progress` y cancelación con `jobs.check_cancel` (también por `POST /api/system/jobs/cancel`).
5. Resultado: JSON en `uploads/simulator/AAAA/MM/<run>.json` con SHA-256 del archivo y del resultado. El `Run` guarda el resumen, el estado científico y las etiquetas.
6. NEURO PREDICTION lo cataloga como **simulación** con su estado científico; nunca como predicción.

## Reutilizado, no duplicado

Sistema de trabajos (`core/jobs.py`, ampliado con `set_progress`), perfiles de hardware, NEURODATA (`DataRecord`, fuentes, SHA-256), `Run`, auditoría, roles, `Report`, `HttpsOpener` y TLS con AIA, `terrain_vars` (ampliado con `aspect_deg` y `roughness_tri`), malla `/api/neuro3d/terrains/{id}/mesh`.

## Datos y migración

- Tabla nueva `sim_scenarios` (migración aditiva `c7a1f0d93e52`; copia previa en `data/backups/neuroambiental_antes_sim_scenarios_20261125.db`).
- Entradas: siempre `DataRecord` del catálogo. Los obstáculos descargados se registran como `geojson` (OSM) y `raster_cobertura` (WorldCover), con licencia, atribución, fecha, CRS y SHA-256.
- Los resultados no se registran como dataset nuevo (evita duplicar): su linaje (ids y SHA-256 de entradas) está en el archivo y en el `Run`.

## Rendimiento y memoria

| Perfil | Trayectorias máx. por escenario | Visor |
|---|---|---|
| ligero (4 GB) | 200 | ≤ 65 536 vóxeles, malla 256 px, ≤ 50 trayectorias dibujadas, sin sombras |
| estándar | 1 000 | — |
| potente (32 GB) | 5 000 | ≤ 262 144 vóxeles, ≤ 500 trayectorias |

El modo ligero solo reduce la representación; la física no cambia. No se usa GPU para la física (CPU, Python/NumPy); el navegador usa WebGL si está disponible y lo informa si no.

## Permisos

Lector: consultar estado, preset, terreno, escenarios, ejecuciones, informes y comparaciones. Analista: crear y duplicar escenarios, ejecutar, reproducir, estimar y descargar obstáculos. Administrador: además, todo lo administrativo existente. Acciones auditadas: `obstaculos_descarga`, `simulador_escenario_crear`, `simulador_ejecutar`, `simulador_reproducir`, `simulador_informe`.
