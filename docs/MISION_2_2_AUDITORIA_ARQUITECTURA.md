# Misión 2.2 — Fase 1: auditoría de arquitectura y diseño de NEURO 3D SIMULATOR

- **Fecha:** 24 nov. 2026, según el reloj del equipo.
- **Equipo:** el secundario de 4 GB. No hay ninguno de 32 GB disponible; los trabajos pesados pueden ir a GitHub Actions.

## 1. Estado del repositorio

| Elemento | Valor |
|---|---|
| Commit de referencia de la misión | `56424de` |
| **Commit actual** | **`2142039`** (+7 commits: misión 2.1, GitHub Actions, TLS AIA, segunda zona). Todos aditivos; no cambian NEURO 3D LAB |
| Pruebas | **192 pasan**, frontend compila |
| Cambios sin confirmar | Ninguno |

## 2. Lo que ya existe y se reutilizará

| Pieza pedida | Existe en | Estado | Decisión |
|---|---|---|---|
| Escena Three.js | `frontend/src/maps/Terrain3D.tsx` (226 líneas): malla de alturas con OrbitControls, paletas, renderizado a demanda | Funciona; Three.js 0.187 | **Ampliar** con un modo vóxel y capas de trayectorias. No se reemplaza NEURO 3D LAB |
| Página 3D | `frontend/src/pages/Neuro3DLab.tsx` (451 líneas): DEM, escenarios heurísticos, flujo D8, capas NDVI y cambio | Funciona | El simulador será una **página nueva** que reutiliza `Terrain3D` |
| DEM y malla | `modules/neuro3d/dem.py` (lectura, remuestreo, pendiente, D8), `service.build_mesh` (malla reducida ≤ 512 px **para visualizar**; alturas `int16` redondeadas a 1 m) | Funciona | **La física usará el DEM completo en `float32` del backend**, nunca la malla visual |
| Variables del terreno | `modules/disasters/terrain_vars.py` (curvatura, TPI, cauces) | Funciona | Reutilizar (orientación y rugosidad se añaden ahí) |
| Escenarios hipotéticos | `modules/neuro3d/scenarios.py`: banner SIMULACIÓN, registro `raster_escenario`, comparación | Funciona | Reutilizar las convenciones (etiquetas, `Run`, auditoría) |
| Trabajos pesados | `core/jobs.py`: uno a la vez, estimación de memoria, cancelación cooperativa, recursos; perfiles en `core/hardware.py` | Funciona | **Ampliar**, no duplicar: el motor llama a `check_cancel()` por trayectoria |
| NEUROCORE | `neurocore/registry.py` (16 módulos) y `/api/neurocore/overview` | Funciona | Registrar el módulo `simulator` |
| NEURODATA | Registros, manifiestos, catálogo, SHA-256 y linaje | Funciona | Todas las entradas salen del catálogo; los resultados se registran como derivados |
| NEURO PREDICTION | `ledger.py`, con 8 tipos y `estado_cientifico` | Funciona | Añadir los estados de simulación pedidos (§11 de la misión) |
| Permisos y auditoría | `require_role` (lector, analista, admin) y `audit()` | Funciona | Mismos roles |
| NEUROVOICE | `neurovoice/service.py`, contexto de pantalla, asistente flotante | Funciona | Respuestas desde el escenario activo (Fase 9) |

## 3. Hallazgos que condicionan el diseño (antes de programar)

1. **Resolución del DEM.** El único disponible es GLO-30 (≈30–35 m de celda). La caída de rocas depende de escarpes, canales y bermas de metros, por lo que suele modelarse con DEM de 1–5 m (LiDAR o fotogrametría).
   - A 30 m los escarpes se suavizan y las trayectorias tienden a seguir la pendiente media.
   - **Consecuencia:** con estos datos, **ningún escenario podrá pasar de «ESCENARIO NO CALIBRADO / DEMOSTRACIÓN»**. El validador lo dirá de forma automática.
2. **Coeficientes de restitución y fricción.** No hay datos de calibración (ni ensayos ni trayectorias observadas). Se exigirán como **parámetros explícitos con unidades y su fuente**. Si se usan valores de la literatura como rango ilustrativo, se etiquetarán como **SUPUESTO EXPERIMENTAL** con su referencia. No habrá valores ocultos.
3. **Obstáculos reales: NO hay ninguno en NEURODATA** (ni árboles, ni viviendas, ni carreteras, ni muros).
   - **OpenStreetMap** (edificios y vías; licencia ODbL, que exige atribución y compartir igual) y **ESA WorldCover** (cobertura arbórea a 10 m; CC BY 4.0) son candidatos gratuitos. **Requieren autorización de descarga.**
   - Sin ellos, los escenarios B y C solo pueden mostrar objetos **SIMULADOS** y etiquetados como tales.
   - Un píxel de 10 m de «árbol» no permite representar árboles individuales.
4. **Inventario de desprendimientos.** INGEMMET tiene 33–72 «caídas» (código 1100) por zona como **puntos**, sin dimensiones de bloque, trayectorias ni alcance. Sirven para elegir **puntos de inicio plausibles**, pero **no para calibrar ni validar el alcance**.
5. **Memoria.**
   - Un DEM de 1600×1600 en `float32` ocupa 10 MB.
   - Una trayectoria de lumped mass con paso adaptativo, de ≈10³–10⁴ pasos, ocupa pocos KB.
   - 1000 trayectorias caben en el perfil ligero, con un pico estimado de 200 MB y CPU de un solo hilo.
   - En el navegador, el modo vóxel usará `InstancedMesh`: un solo objeto, ≤ 65 536 instancias en ligero y ≤ 512² en potente.
6. **GPU.** No se usa para la física (NumPy en CPU). El navegador usa WebGL; en el equipo de 4 GB, Chrome usa renderizado por software y el modo ligero reduce las instancias y las sombras.

## 4. Diseño propuesto (modular, sin romper NEURO 3D LAB)

### Backend: `app/modules/simulator/` (módulo NEUROCORE `simulator`, API `/api/simulator`)

| Componente lógico de la misión | Implementación |
|---|---|
| NEURO_ROCKFALL_ENGINE | `rockfall.py`: masa concentrada en SI; superficie del DEM interpolada bilinealmente; normal por gradiente; integración en vuelo con paso fijo y detección de cruce con la superficie por bisección; contacto con restitución normal Rn y tangencial Rt (o fricción de Coulomb al rodar o deslizar); parada por velocidad < umbral o salida del DEM. Registra posición, velocidad, E = ½mv², impactos y distancia. **Sin rotación ni fractura** |
| NEURO_SIMULATION_VALIDATOR | `validator.py`: DEM (CRS, resolución, faltantes en la zona), parámetros obligatorios con unidades y rangos físicos (0 ≤ Rn ≤ 1, masa > 0…), procedencia y existencia de datos de calibración. Asigna el **estado científico** (§11). Bloquea los escenarios «científicos» con parámetros faltantes y permite DEMOSTRACIÓN etiquetada |
| NEURO_SCENARIO_MANAGER | `scenarios.py` + tabla `sim_scenarios` (id, versión, padre, parámetros congelados por SHA-256, DEM, obstáculos, estado). Ejecución como `Run` (`run_type=rockfall`) con `jobs.exclusive` y cancelación. Duplicar, comparar y reproducir |
| NEURO_IMPACT_ANALYZER | `impact.py`: envolvente de alcance a la resolución del DEM (nunca más fina), percentiles de velocidad y energía por celda, distancia de alcance, **frecuencia relativa de paso** (no «probabilidad»), elementos expuestos cuya geometría está dentro del alcance. **Sin daño ni riesgo** |
| NEURO_OBSTACLE_ENGINE | `obstacles.py`: elementos con geometría, fuente, calidad, fecha, confianza y validación. Fase 1 del motor: **solo para visualizar y medir exposición**. Sin interacción física hasta que exista un modelo, parámetros y validación. Barreras hipotéticas = **ESCENARIO DE DISEÑO NO VALIDADO** |
| Dispersión (§5.4) | Muestreo reproducible (semilla) de masa, punto de inicio, velocidad inicial y Rn/Rt dentro de **rangos declarados**. Se informa la distribución usada |
| Informe | JSON + Markdown por simulación (id, fecha, zona, datos con SHA, parámetros, supuestos, versión del motor, semilla, resultados, limitaciones, estado). Se exporta como los informes existentes |

### Frontend: página «NEURO 3D SIMULATOR»

- Tres paneles y barra inferior, como pide la misión.
- Reutiliza `Terrain3D` y añade:
  - **modo vóxel** (`InstancedMesh` de columnas a resolución visual configurable, sobre la misma malla y las mismas coordenadas);
  - **modo científico** (superficie, curvas de nivel, trayectorias coloreadas por velocidad o energía con leyenda y escala, envolvente de alcance);
  - selección del punto de inicio sobre el terreno, reproducción animada de trayectorias y controles de pausa, reinicio y cancelación.
- **Modo ligero:** menos instancias, sin sombras, ≤ 50 trayectorias dibujadas a la vez. **No** cambia la física; si se reduce algo físico, se avisa.

### Estados científicos (NEURO PREDICTION y validador)

| Estado | Condición |
|---|---|
| SIMULACIÓN VISUAL | Solo representación, sin motor |
| ESCENARIO HIPOTÉTICO | Motor con parámetros válidos pero sin justificación de su origen |
| SIMULACIÓN EXPERIMENTAL | Parámetros con fuente documentada (literatura), sin calibración local |
| SIMULACIÓN CALIBRADA | Parámetros ajustados a eventos observados locales (hoy **imposible**: no hay datos) |
| SIMULACIÓN VALIDADA BAJO ALCANCE DEFINIDO | Calibrada **y** contrastada con eventos independientes (hoy **imposible**) |

Además, **siempre**: «El motor calcula consecuencias condicionadas a un desprendimiento supuesto; no predice cuándo ni si ocurrirá».

## 5. Plan por fases (la misión pide detenerse al final de cada una)

| Fase | Entregable | Descargas | Riesgo |
|---|---|---|---|
| 2 | Escena 3D híbrida (vóxel y científica) con el DEM existente | Ninguna | Rendimiento WebGL por software en 4 GB: modo ligero |
| 3 | Integración DEM y terreno (orientación, rugosidad, validador del DEM) | Ninguna | — |
| 4 | Obstáculos (modelo de datos, visualización, exposición) | **OSM / WorldCover solo con autorización**; si no, únicamente objetos SIMULADOS etiquetados | Licencia ODbL de OSM (atribución y compartir igual) |
| 5 | Motor rockfall básico + pruebas analíticas (caída libre, rebote en plano, fricción, energía, paso temporal) | Ninguna | Estabilidad numérica |
| 6 | Trayectorias múltiples, dispersión y análisis de impacto | Ninguna | — |
| 7 | Comparación de los escenarios A–D | Ninguna | No presentar diferencias visuales como mejoras de seguridad |
| 8 | NEUROCORE, NEURODATA y NEURO PREDICTION (migración `sim_scenarios`, con copia de la base) | Ninguna | Migración: copia previa |
| 9 | NEUROVOICE con el escenario activo | Ninguna | — |
| 10 | Pruebas y validación (las físicas ≠ validación científica) | Ninguna | — |
| 11 | Documentación (7 documentos) y paquete | Ninguna | — |

**Dependencias nuevas previstas: ninguna.** NumPy y SciPy en el backend y Three.js en el frontend ya están instalados.

## 6. Decisiones que necesitan al usuario

1. **Fase 4:** ¿autoriza descargar obstáculos reales por recorte, como edificios y vías de **OpenStreetMap** (ODbL) o cobertura arbórea de **ESA WorldCover** (CC BY 4.0)? Se informará el tamaño antes. Sin autorización, solo se usarán objetos SIMULADOS etiquetados.
2. **Parámetros de contacto:** ¿se aceptan rangos de la literatura como **SUPUESTO EXPERIMENTAL** (con su referencia) para las demostraciones? La alternativa es que el usuario los introduzca siempre.
3. **Migración de base** en la Fase 8 (tabla `sim_scenarios`, solo aditiva, con copia previa).

## 7. Decisiones del usuario (24 nov. 2026)

1. **Obstáculos:** autorizado OpenStreetMap (ODbL) + ESA WorldCover (CC BY 4.0) por recorte, informando el tamaño antes de descargar. Solo para visualizar y medir exposición; sin efecto físico.
2. **Parámetros de contacto:** rangos de la literatura etiquetados como **SUPUESTO EXPERIMENTAL**, con su referencia y editables por el usuario.
3. **Migración `sim_scenarios`:** autorizada, con copia previa en `data/backups/`.
