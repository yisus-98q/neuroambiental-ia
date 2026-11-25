# Misión 2.2: informe final de NEURO 3D SIMULATOR (caída de rocas)

- **Fecha:** 25 nov. 2026. Equipo: el secundario de 4 GB (perfil ligero); no hubo uno de 32 GB disponible.
- **Fases:** 1–11 completadas. Las fases 3–11 se hicieron seguidas porque el usuario pidió terminar todas las tareas pendientes tras apagarse el equipo.
- **Estado científico:** **ningún resultado está calibrado ni validado.** Con el DEM GLO-30 (≈35 m) y sin trayectorias observadas, toda simulación es como máximo ESCENARIO HIPOTÉTICO o SIMULACIÓN EXPERIMENTAL, siempre etiquetada ESCENARIO NO CALIBRADO.

## Componentes creados

| Archivo | Contenido |
|---|---|
| `backend/app/modules/simulator/terrain.py` | Ventana física del DEM, superficie bilineal, derivados (pendiente, orientación, TRI, curvatura), validador del DEM |
| `…/simulator/params.py` | Parámetros con unidades y fuente, preset SUPUESTO EXPERIMENTAL, validador, estados científicos |
| `…/simulator/rockfall.py` | Motor de masa concentrada |
| `…/simulator/impact.py` | Dispersión con semilla, envolvente de alcance, acumulación, exposición, barreras hipotéticas |
| `…/simulator/obstacles.py` | OSM (Overpass, con reintento y espejo) y ESA WorldCover por recorte |
| `…/simulator/service.py` | Gestor de escenarios, ejecución, reproducción, comparación, informes, estado |
| `backend/app/api/simulator.py` | API `/api/simulator` (20 rutas) |
| `backend/app/models/simulator.py` + migración `c7a1f0d93e52` | Tabla `sim_scenarios` |
| `backend/app/modules/neurovoice/simulator_answers.py` | NEUROVOICE con la ejecución activa |
| `frontend/src/services/activeContext.ts` | Contexto activo para NEUROVOICE |
| Pruebas | `test_rockfall_engine.py` (18), `test_simulator.py` (20), +4 en `simGeometry.test.ts` |
| Documentos | Los 7 exigidos por la misión |

## Componentes reutilizados (ampliados sin romper nada)

`core/jobs.py` (+`set_progress`), `terrain_vars.py` (+`aspect_deg`, `roughness_tri`), `remote.py` (+host de WorldCover), ledger de NEURO PREDICTION (estado científico de la simulación), NEUROVOICE (`context_ref`), `ChatIn`, `main.py`, `SimScene3D.tsx`, `simGeometry.ts`, `SimulatorPage.tsx`, `FloatingAssistant.tsx`, descriptor de NEUROCORE (7/7 capacidades: **operativo**), lista blanca de POST de solo lectura en la prueba de seguridad. NEURO 3D LAB no se tocó.

## Dependencias añadidas

Ninguna (NumPy, SciPy, rasterio y Three.js ya estaban).

## Descargas realizadas (autorizadas el 24 nov., tamaño informado antes)

| Fuente | Recorte | Estimado | Descargado | SHA-256 |
|---|---|---|---|---|
| OpenStreetMap (Overpass, ODbL) | [−77,52, −9,55, −77,47, −9,51] | 0,57 MB (667 elementos) | 772 KB: 233 edificaciones, 5 viviendas, 201 carreteras, 224 caminos, 4 muros | `2db1d518…` |
| ESA WorldCover 2021 (CC BY 4.0) | mismo recorte, tesela S12W078 | 0,33 MB | 36 KB (GeoTIFF, clases originales) | `47f12579…` |

Total ≈0,8 MB. Resultados de simulación en disco: ≈1,8 MB (JSON).

## Memoria y tiempo

Perfil ligero (4 GB): por escenario real de 40 trayectorias, 1,9–3,7 s y 119–136 MB de pico del proceso. Descarga de obstáculos: 115 s (sobre todo por los reintentos ante la saturación de Overpass).

## Pruebas

- **Backend: 227 pasan, 0 fallan** (antes de la misión: 192). **Frontend:** 10 de geometría (`node --test`) y compilación de tipos y producción correcta.
- Verificación analítica del motor, reproducibilidad, cancelación, permisos y prueba con datos reales: ver `NEURO_ROCKFALL_VALIDACION.md`.
- Hallazgo y corrección durante la prueba real: 4 de 40 trayectorias agotaban el tiempo oscilando en una depresión en V del DEM. Se añadió un criterio de estancamiento declarado y su prueba.

## Resultados de la prueba real (ladera al este de Huaraz, 39,6°)

40 trayectorias del preset de demostración: alcance P50 48 m, P95 93 m; velocidad máx. P95 22 m/s; energía máx. P95 707 kJ; 11 celdas alcanzadas. A y D físicamente idénticos (mismo SHA-256); la reproducción da el mismo SHA-256. Ninguna vivienda ni vía de OSM quedó en la zona alcanzada; 5 celdas arbóreas sí. Es un ESCENARIO HIPOTÉTICO: el alcance depende del μr supuesto y del DEM de 35 m.

## Limitaciones principales

Ver `NEURO_3D_SIMULATOR_LIMITACIONES.md`: masa concentrada, DEM de 35 m, coeficientes sin calibrar, obstáculos sin física, sin daño ni riesgo, frecuencia ≠ probabilidad.

## Pendiente

1. **Verificación visual en el navegador con sesión iniciada.** El sistema de permisos de esta sesión no permitió crear un usuario de prueba, así que la página no se recorrió con un usuario autenticado. Compila, y el servidor sirve la página de acceso.
2. Datos para calibrar: DEM de 1–5 m e inventario de trayectorias o depósitos con tamaños de bloque.
3. Modelos de interacción con obstáculos (árboles, barreras) solo cuando haya parámetros y validación.
4. Ejecutar escenarios grandes (miles de trayectorias) en el equipo de 32 GB o en GitHub Actions.

## Commits

`0821209` (Fase 1), `e469a58` (Fase 2), `050f858` (Fases 3–5), `cebb3dd` (Fases 6–9), `404ce61` (frontend) y el commit de cierre de las Fases 10–11. Pendientes de publicar: la misión exige confirmación antes de subirlos a GitHub.
