# HANDOFF — NEUROAMBIENTAL IA

Última actualización: 2026-12-02 · Rama de trabajo: `integracion/asistente` (local, sin publicar) = `feature/simulacion-territorial` + `feature/redes-voz` · Base: master 781341e

## Objetivo actual
Evolucionar el proyecto hacia un sistema integrado de inteligencia territorial predictiva: IA (con validación
espacial) → simulación ambiental física en un mundo de bloques 3D → escenarios de prevención (A/B/C), incluidas
viviendas tradicionales peruanas y El Niño. Sin reemplazar lo que ya funciona.

## Arquitectura
Ver `docs/architecture/README.md` (diagrama) y `docs/simulation-3d/README.md` (motor `neurosim`).

## Módulos terminados (existentes antes de esta integración)
- Simulador de caída de rocas con física sobre DEM real (`modules/simulator`).
- Escenarios sintéticos 64×64 y renderizado vóxel (`modules/neuro3d`, `maps/*Scene3D.tsx`).
- NEURODATA, entrenamiento por dominio, Experiment Manager, validación espacial con INGEMMET (`modules/disasters`).

## Módulos pendientes (plan aprobado)
- [x] Fase 1 — Auditoría · [x] Fase 2 — Diseño · [x] Fase 3 — Documentación (este commit)
- [x] Fase 4 — Núcleo `neurosim` (backend): terreno por capas y sectores + agua somera + lluvia
- [x] Fase 4b — Visor 3D de bloques `#/neurosim` (compila; **falta la revisión visual en el navegador**)
- [x] Fase 5 — Aguas someras completas, aluvión, huayco (talud infinito + Voellmy), erosión/depósito; UI con 3 modos
- [x] Fase 6 — Viviendas (daño potencial ilustrativo), evacuación (niños/adultos), escenarios A/B/C; UI
- [ ] Fase 7 — Conexión IA ↔ simulación
- [ ] Fase 8 — Validación (física, visual, rendimiento)
- [ ] Fase 9 — Push (requiere autorización) · [ ] Fase 10 — Informe

## Decisiones técnicas
- Se mantiene Three.js (no Babylon). Física en el backend (NumPy vectorizado); el frontend solo representa.
- Mundo 2,5D por capas dibujado como bloques; sectores de 32×32; dominio 128²/256²/512² según perfil.
- Agua: local-inercial (Bates 2010 / de Almeida 2012) para lluvia; aguas someras completas (`swe.py`) para
  frentes rápidos. Detritos: Voellmy. Deslizamiento: talud infinito.
- `modules/simulator` no se modifica (adaptador). `landlab` solo en pruebas. numba solo si se mide la necesidad.
- Estética de bloques con paleta propia (sin recursos de Minecraft).
- `AGENTS.md` es el documento canónico; `CLAUDE.md` lo importa.

- Fase 4: `/api/neurosim/lluvia` exige rol **analista** (trabajo pesado, como las ejecuciones del simulador);
  `/config` y `/mundo` son de lectura. Usa `core.jobs.exclusive` (un trabajo a la vez + control de memoria).
- Límites por perfil (lado del dominio / minutos simulados / fotogramas): ligero 128/120/30,
  estándar 256/360/40, potente 512/720/60.

## Archivos modificados
Fase 3 (docs): `AGENTS.md`, `CLAUDE.md`, `.claude/rules/*.md`, `docs/{architecture,simulation-3d,
environmental-models,github-integration,claude}/`.
Fase 4 (código):
- Nuevos: `backend/app/modules/neurosim/{__init__,materials,world,hydro,engine,descriptor}.py`,
  `backend/app/api/neurosim.py`, `tests/backend/test_neurosim.py`.
- Modificados (mínimo): `main.py` (incluye el router), `neurocore/registry.py` (registra NEUROSIM al final),
  `tests/backend/test_modules.py` (17 → 18 módulos), `tests/backend/test_core.py` (añade la clave `neurosim`).

## Pruebas realizadas
- Suite completa del backend: **295 pruebas, todas pasan** (≈3 min en esta laptop).
- `test_neurosim.py` (8 pruebas): lago en reposo (caudal espurio < 1e-12), balance de masa con lluvia,
  infiltración y contorno cerrado/abierto (error relativo ≈1e-15), Ritter, infiltración por material,
  mundo reproducible por semilla, el agua se concentra en el cauce, API (etiquetas, 403 lector, 422 límites).
- **Hallazgo honesto (Ritter)**: el perfil tiene error L1 ≈ 12 %, pero el frente avanza ~1/3 de lo analítico
  (106 m frente a 313 m a 50 s). Es la limitación conocida de la aproximación local-inercial (sin advección):
  válida para escorrentía/inundación gradual, NO para huaycos ni aluviones. Documentado en
  `engine.LIMITATIONS` y en la prueba. La fase 5 necesita un solucionador completo (p. ej. volúmenes finitos HLL).
- Rendimiento medido en esta laptop (lluvia 40 mm/h, 120 min simulados, 20 fotogramas):
  64² ≈ 1,5 s (respuesta 244 kB) · 128² ≈ 9 s (965 kB) · 256² ≈ 57 s (3,8 MB). Mundo: 52 / 209 / 847 kB.
- Fase 4b — dos fallos físicos hallados al medir y corregidos (con prueba de regresión cada uno):
  1. Velocidades absurdas (hasta 1 796 m/s): se dividía q por la h que quedaba en una celda que se vaciaba.
     Ahora u = q / h_f en las caras (la profundidad de la ecuación de cantidad de movimiento); máximos de
     2–3 m/s en el cauce (7,8 m/s en 256², cuenca de 2,5 km). El balance de masa nunca estuvo afectado.
  2. Pozas artificiales de ~5 m en el cauce por el ruido del terreno: el lecho del río ahora desciende siempre
     hacia el sur (≥ 0,5 %). h máx. en 64²: 5,27 m → 0,27 m.

## Fase 4b (frontend)
- Nuevos: `frontend/src/pages/NeurosimLab.tsx` (ruta `#/neurosim`, menú Laboratorio → «Mundo territorial»),
  `frontend/src/maps/NeurosimScene3D.tsx` (cargado con `lazy`, 3,5 kB), `frontend/src/maps/neurosimPalette.ts`.
- Modificados (añadir, sin quitar): `App.tsx` (ruta), `modules/menu.ts` (entrada y coincidencia de sección).
- Una InstancedMesh por sector y material + una para el agua; bloques de 2×2 si n > 256 o en modo rendimiento
  con n ≥ 128; render bajo demanda; `dispose()` al desmontar.
- Siempre visibles: estado «PROTOTIPO · ESCENARIO ILUSTRATIVO · NO CALIBRADO», procedencia y origen sintético.
- El espesor del agua se puede exagerar ×1/5/10/20 **solo en la vista** (se indica en la leyenda); la
  interpolación entre fotogramas es solo visual; las tablas muestran los valores calculados en el servidor.
- `npm run build` sin errores. No verificado en el navegador: requiere iniciar sesión (contraseña del admin).

## Fase 5 (backend + frontend)
- Nuevos: `neurosim/swe.py` (aguas someras completas), `stability.py` (talud infinito), `events.py` (aluvión,
  huayco), `sediment.py` (erosión/depósito); `tests/backend/test_neurosim_eventos.py` (14 pruebas).
- Modificados: `materials.py` (c', φ', γ por material con fuente), `api/neurosim.py` (`POST /api/neurosim/evento`,
  rol analista), `descriptor.py` (v0.2.0, capacidades implementadas), `NeurosimLab.tsx` (pestañas Lluvia /
  Aluvión / Huayco, vista de factor de seguridad), `NeurosimScene3D.tsx` (relieve con cicatriz/erosión, colores de
  detritos, capa FS), `neurosimPalette.ts`, `docs/environmental-models/README.md` (fichas → IMPLEMENTADO).
- Esquema: volúmenes finitos de 1.er orden, HLL, reconstrucción hidrostática de Chen y Noelle (2017) con término
  fuente centrado; fricción semi-implícita Manning / Voellmy; Coulomb detiene el material (y anula los flujos
  numéricos entre celdas detenidas).
- **Tres problemas numéricos hallados y resueltos (medidos, con prueba cada uno):**
  1. Audusse (2004) en laderas empinadas: una masa con pendiente 0,4 > μ = 0,2 se detenía → Chen y Noelle.
  2. Chen y Noelle con Δz por celda > h: aplicaba la MITAD de la fuerza motriz (régimen uniforme: Voellmy 4,9
     frente a 10 m/s exactos). Corrección continua del término fuente cuando el vecino tiene superficie libre más
     alta y agua; el lago en reposo (también con islas) sigue exacto. Ahora: error 1–2 %.
  3. La difusión de HLL «derramaba» depósitos en reposo: se anulan los flujos entre celdas detenidas por Coulomb.
- Validación: Ritter L1 0,8 %, frente al 81 % de la distancia analítica (1.er orden; el local-inercial: 34 %);
  lago en reposo exacto (1e-15); simetría radial 1e-16; FS de arena seca = tan φ/tan β exacto; masa de agua y
  de sedimento conservadas a ~1e-15; agua quieta no erosiona; la roca no se erosiona.
- Rendimiento (64², perfil estándar): aluvión 200 000 m³, 15 min → 10–13 s; huayco → 3–5 s; erosión → ~9 s.
  Límites de eventos (lado/minutos/fotogramas): ligero 64/20/20, estándar 128/30/30, potente 256/60/40.
- Suite del backend: **309 pruebas, todas pasan**. `npm run build` sin errores. Sin revisión visual todavía.
- NEUROCORE: las nuevas palabras clave no desplazan a los módulos existentes («riesgo de huayco» → disasters).

## Fase 6 (backend + frontend)
- Nuevos: `neurosim/housing.py` (5 tipologías: adobe, tapial, quincha, piedra con barro, albañilería confinada;
  caserío sintético; 4 niveles de daño potencial ILUSTRATIVO), `evacuation.py` (umbrales Cox et al. 2010 niños/
  adultos, Tobler, zonas seguras, Dijkstra en el tiempo), `scenarios.py` (A sin medidas / B alerta / C alerta +
  medidas físicas), `tests/backend/test_neurosim_escenarios.py` (8 pruebas). `POST /api/neurosim/escenarios`.
- Modificados: `world.py` (**terraza aluvial** en el fondo del valle: antes no había terreno llano para viviendas;
  `apply_reforestation`), `engine.py` y `events.py` (parámetro `observer` por paso; medidas `reforestacion`,
  `drenaje`), `api/neurosim.py`, `descriptor.py` (v0.3.0), frontend (pestaña «Escenarios A/B/C»: viviendas por
  color de daño, rutas verdes/rojas, zonas seguras, tabla comparativa con niños y adultos a salvo, tabla por vivienda).
- Medidas de C (actúan sobre la física, magnitud hipotética): lluvia → reforestación; aluvión → desagüe de la
  laguna; huayco → reforestación + drenaje de laderas.
- Resultados de ejemplo (64², 30 viviendas, retraso 5 min, alerta a 0 min):
  aluvión: A 21 hogares atrapados, 21/60 niños a salvo → B 0 atrapados, 38/60 → C además daño severo 30 → 18.
  Efecto secundario honesto en lluvia: la reforestación frena el agua y una vivienda pasa a daño leve en C.
- Suite del backend: **317 pruebas, todas pasan**. `npm run build` sin errores. Sin revisión visual todavía.

## Ampliación: asistente con esfera 3D, voz y agente (plan aprobado 2026-12-02)
Plan completo (fases B–I, 14 herramientas, riesgos y pruebas) en la nota de Obsidian «Plan - Esfera 3D, voz y agente».
- [x] Fase 0 — Integración: `integracion/asistente` fusiona `feature/redes-voz` (redes con parámetros ajustables en
  `neurotraining/deepnet.py` con PyTorch opcional; asistente con conversación persistente de 20 mensajes, «repite»,
  memoria de 30 notas; esfera CSS `VoiceSphere`) con NEUROSIM. Fusión sin conflictos. Suite: **331 pruebas OK, 1 omitida**.
  `npm run build` sin errores.
- [x] Fase B — Esfera 3D: `frontend/src/components/assistant/{sphereStates.ts, Sphere3D.tsx, AssistantSphere.tsx}`.
  10 estados (los 9 pedidos + CONFIRMING) derivados de señales reales: fase del ciclo, acción autorizada en curso,
  espera al servidor (≥1,5 s = THINKING) y último resultado; nivel de sonido real (micrófono al escuchar, pulsos de
  palabra al hablar). Vista central translúcida (minimizar, expandir al historial, cerrar, detener; clic/Enter/Esc).
  Respaldo con la esfera CSS si no hay WebGL, en **modo rendimiento** (se activa solo con ≤4 núcleos y ≤4 GB: la
  laptop de 4 GB ve la esfera CSS) o con «reducir movimiento» (estados por anillo/brillo estáticos).
  Verificado en Chrome con un usuario y BD de prueba (`NEURO_DATABASE_URL`, no la real): WebGL real, secuencia
  Listo→Interpretando→Consultando modelos→Respondiendo→Listo: se completó, interrupción, error de red, confirmación
  (Ejecutando acción autorizada…), historial, contexto al cambiar de pantalla. Corregida una carrera: la voz vieja
  pisaba el estado tras confirmar. **No verificado**: LISTENING con micrófono real (requiere hablar) y el rendimiento
  (fps) del 3D en la laptop de 16 GB. Pruebas: `frontend/tests/sphereStates.test.ts` (5) + typecheck + build.
- [x] C — Contexto de la conversación: el agente guarda un `contexto` (fenómeno, parámetros, última simulación) en el
  `meta` del último mensaje del asistente y lo recibe solo en las herramientas con `needs_ctx` (no entra en el plan
  guardado). Cada conversación tiene el suyo (`orchestrator.run(..., context=)`, `api/neurovoice.py`).
- [~] D/E — Herramientas reales sobre NEUROSIM (`neurovoice/territorial_tools.py`): `simulacion_preparar` (completa lo
  que falta con valores por defecto declarados, pregunta el fenómeno), `simulacion_ejecutar` (rol analista; ejecuta
  `scenarios.run` A/B/C con `jobs.exclusive`, como el API), `simulacion_resultados`, `explicar_vulnerabilidad`
  (solo datos calculados). El resultado completo queda en memoria por usuario (`GET /api/neurosim/asistente/ultimo`) y
  NEUROSIM tiene el botón «Cargar la simulación del asistente» (también se carga solo al llegar desde el asistente).
  Honestidad: el territorio es un valle SINTÉTICO; no hay territorio real ni coordenadas todavía (fase G).
  Pruebas: `tests/backend/test_territorial.py` (7). Suite completa: **337 OK, 1 omitida**.
  Verificado de extremo a extremo en Chrome (BD de prueba): «simula un aluvión con 8 viviendas» → pregunta/prepara →
  «sí, hazlo» → ejecuta el motor real → el asistente se minimiza y NEUROSIM carga el resultado A/B/C en 3D con el
  formulario coincidente. Se corrigió un fallo PREVIO de NeurosimLab: el reloj de la animación podía dar `dt` negativo en
  el primer fotograma y `frames[-1]` rompía la página (pantalla en blanco); ahora `dt ≥ 0` y el índice está acotado.
  Las 14 herramientas pedidas existen ya (ver F y G): explain_platform, explain_module, get_project_status (= resumen_sistema /
  estado_modulos), get_territory_data, get_coordinates, get_risk_assessment, create_simulation (= simulacion_preparar),
  run_simulation (= simulacion_ejecutar), compare_scenarios (A/B/C), get_simulation_results (= simulacion_resultados),
  get_prevention_measures, generate_technical_report, export_simulation, inspect_vulnerable_area (= explicar_vulnerabilidad).
- [x] F — Explicaciones (`neurovoice/knowledge_tools.py`): `explain_platform` (AGENTS.md + conteos reales del registro
  + algoritmos reales del entrenador) y `explain_module` (descriptor de NEUROCORE: descripción, entradas, salidas,
  capacidades implementadas, dependencias, pendiente y limitaciones; fuente citada). Si el módulo no existe, pregunta.
  Pruebas: `tests/backend/test_conocimiento.py` (5). Precisión de intenciones en frases no vistas: **23/23** con 32 herramientas.
- [x] G — Geoespacial, riesgo e informes. `neurovoice/geo_tools.py`: `get_coordinates` (lat/lon en WGS84; altitud y pendiente del DEM
  cargado que cubra el punto, con el tamaño de celda; dice cuándo no hay DEM y que no hay capa de ríos) y `get_territory_data`.
  `neurosim/report.py` + `neurovoice/report_tools.py`: `get_risk_assessment` (matriz de 5 dimensiones; amenaza, exposición,
  vulnerabilidad y riesgo se distinguen; **lo económico, social-servicios y ambiental figuran como «no disponible» con el motivo**,
  nunca como cifra), `get_prevention_measures`, `generate_technical_report` (20 secciones + anexo, Markdown) y `export_simulation`
  (CSV de viviendas y JSON trazable). Endpoints `GET /api/neurosim/asistente/{informe,exportar}`; descarga solo al pulsar el botón.
  Fallo detectado por una prueba y corregido: la regex de coordenadas perdía el signo (latitud −9,53 se leía +9,53).
  Pruebas: `test_geo.py` (7), `test_informe.py` (8). **Límite honesto**: el terreno de NEUROSIM es sintético; el punto con
  coordenadas reales no se vincula a él (el informe lo dice). Sin datos de costos no hay economía.
- [x] H — Arquitectura de voz intercambiable: `frontend/src/components/assistant/voice/{types,registry,webSpeech,index}.ts` (+ `VoiceCompare.tsx`
  en NEUROVOICE). El núcleo solo usa `SttProvider`/`TtsProvider`; añadir Vosk/Whisper/Piper = implementar la interfaz y registrarla.
  Pruebas: `frontend/tests/voiceProviders.test.ts` (8, con reconocedor/sintetizador simulados). Evaluación de alternativas, licencias
  (Piper: verificar GPL, el proyecto la prohíbe) y requisitos en `docs/VOZ_EVALUACION_PROVEEDORES.md`. Verificado en Chrome: TTS por proveedor,
  interrupción, panel comparativo (latencia medida 282 ms con una voz local). **No verificado: el micrófono real (STT)** ni la precisión en
  español peruano. **La voz definitiva queda pendiente**, como se pidió.
- [~] I — Validación integrada: ver `docs/ASISTENTE_VALIDACION.md` (criterios de aceptación con evidencia y huecos).
- Sin LLM autorizado: la conversación es por intenciones y preguntas de aclaración, no libre.
- La otra laptop tiene **16 GB (perfil estándar)**: campañas de hasta 200 experimentos y 10 semillas.

## Próximos pasos
1. Revisión visual de `#/neurosim` por el responsable (servidor con el `.bat`; simular requiere rol analista).
2. Fase 7: IA ↔ simulación (terreno desde DEM real con `neuro3d/dem.py`; susceptibilidad de NEUROPREDICTION
   para elegir zonas/parámetros; etiquetas medido/histórico/simulado/predicho).
3. Pendiente técnico: 2.º orden (MUSCL); arrastre de lecho en detritos; viviendas como obstáculos al flujo;
   umbrales de vivienda revisados con SENCICO / CENEPRED.
4. Retomar las órdenes 4–10 de puesta en marcha (servidor parado; ver «Problemas conocidos»).

## Problemas conocidos
- El repositorio es **público**, pero `docs/ESTRATEGIA_GITHUB_Y_VERSIONADO.md` dice «privado». Decide el responsable.
- **Sin archivo LICENSE**: limita el código externo reutilizable a MIT/BSD/Apache.
- En esta laptop (16 GB, perfil estándar): servidor parado tras cerrarse la ventana del `.bat`; `.sin_supabase`
  no se creó (el `.bat` volverá a preguntar por Supabase).
- Git de esta laptop sin `user.name`/`user.email`: no se pueden hacer commits hasta configurarlos.
- pytest y httpx (de `requirements-dev.txt`) se instalaron en `backend\.deps` (local, ignorado por git) para
  ejecutar las pruebas. El primer `pip install --target` dejó pytest sin instalar (carpetas ya existentes);
  el segundo intento funcionó.
