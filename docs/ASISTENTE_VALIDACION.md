# Asistente NEUROVOICE con esfera 3D · Validación contra los criterios de aceptación

Fecha: 2026-12-02 · Rama: `integracion/asistente` (= `feature/redes-voz` + `feature/simulacion-territorial` + fases B–H) · Equipo de desarrollo: laptop de 4 GB.
Pruebas automáticas: backend **358 pasan, 1 omitida** (la omitida solo corre sin PyTorch) · frontend **23 pasan** (`node --test`) · `tsc` y `vite build` sin errores.
La verificación en pantalla se hizo en Chrome contra una **base de datos de prueba aparte** (no la real) con un usuario de prueba.

Leyenda: ✅ comprobado con evidencia · 🟡 comprobado en parte · ❌ no comprobado.

| # | Criterio | Estado | Evidencia | Qué falta o limita |
|---|---|---|---|---|
| 1 | La esfera aparece y funciona en pantalla | ✅ | Chrome: lienzo WebGL real de 200×200 (`canvas` con contexto `webgl`), vista central translúcida sobre el mapa, botón flotante con la esfera; respaldo CSS verificado | Los **fps del 3D no se midieron** (el Chrome de pruebas tiene «reducir movimiento» activo y el equipo está en modo rendimiento, que usa la esfera CSS). Medir en la laptop de 16 GB |
| 2 | La esfera cambia de estado según la actividad real | 🟡 | 9 de 10 estados observados en una conversación real: IDLE, PROCESSING, THINKING (≥1,5 s de espera real), EXECUTING (acción confirmada en curso), SPEAKING, SUCCESS, ERROR (fallo de red provocado), INTERRUPTED (botón Detener) y CONFIRMING. Lógica de derivación con 5 pruebas | **LISTENING con micrófono real no se probó** (hay que hablar). Cada estado visual con movimiento tampoco se vio animado en el Chrome de pruebas (reducir movimiento); se verificó con la animación forzada y con la variante estática |
| 3 | El chat intercambia mensajes con el backend | ✅ | Conversaciones reales por la interfaz y por la API; 358 pruebas | — |
| 4 | El contexto se conserva entre interacciones | ✅ | Conversación persistente (20 mensajes), «repite», contexto de simulación y de punto geográfico por conversación; sobrevive al cambiar de pantalla; pruebas `test_contexto`, `test_territorial`, `test_geo` | El contexto de simulación vive en el mensaje de la conversación; el **resultado completo** (para verlo en 3D) solo se guarda en memoria del servidor y se pierde al reiniciarlo |
| 5 | Puede explicar los módulos existentes | ✅ | `explain_module` desde el descriptor de NEUROCORE (código) y `explain_platform` desde `AGENTS.md` y los conteos reales; pruebas `test_conocimiento` | La explicación es extractiva (no redacta libremente): sin un modelo de lenguaje no puede responder preguntas fuera de esos textos |
| 6 | Puede solicitar y ejecutar simulaciones reales | ✅ | Chrome: «simula un aluvión con 8 viviendas» → prepara → «sí, hazlo» → el motor NEUROSIM calcula A/B/C | **El terreno es sintético**, no un territorio real. Requiere rol analista. La simulación sobre un DEM real (fase 7 de NEUROSIM) no existe todavía |
| 7 | Los resultados se visualizan en 3D | ✅ | El asistente se minimiza y NEUROSIM carga el resultado en 3D con el formulario coincidente (captura revisada) | Ver el punto 1 sobre rendimiento |
| 8 | Puede explicar coordenadas y factores de riesgo | 🟡 | `get_coordinates`: lat/lon (WGS84), altitud y pendiente del DEM que cubra el punto (prueba con un DEM real escrito en disco); dice cuándo no hay DEM; matriz con amenaza/exposición/vulnerabilidad/riesgo | **No hay capa de ríos ni de uso del suelo**: no hay distancia a cauces. El punto con coordenadas **no se vincula** al terreno sintético (el informe lo dice) |
| 9 | Puede comparar medidas preventivas | 🟡 | Escenarios A (sin medidas), B (alerta temprana), C (alerta + reforestación/desagüe/drenaje); `get_prevention_measures` explica el efecto medido | Solo las medidas **modeladas**, con magnitud hipotética; no evalúa reubicación, refuerzo de viviendas ni obras de cauce |
| 10 | Puede generar informes técnicos | ✅ | Informe de 20 secciones + anexo de matriz de riesgo, descargable en Markdown; exportación CSV y JSON trazables; 8 pruebas | **Económico y ambiental figuran como «no evaluados»** con el motivo: no hay datos de costos ni capas ecológicas. No hay informe sobre un territorio real |
| 11 | Los errores se gestionan correctamente | ✅ | Estado ERROR ante fallo de red; mensajes claros sin datos (sin DEM, sin simulación, sin permiso del rol lector, trabajo ocupado); la respuesta de una solicitud interrumpida se descarta | — |
| 12 | La interfaz mantiene un rendimiento aceptable | ❌ | La esfera usa una sola `Mesh` de 48×36, 180 partículas y sin texturas; se pausa si la pestaña no se ve; el equipo de 4 GB cae solo al respaldo CSS | **No se midió el rendimiento real** en la laptop de 16 GB |
| 13 | La arquitectura de voz está lista para la prueba final | 🟡 | Interfaces `SttProvider`/`TtsProvider`, registro, proveedor del navegador, panel comparativo (latencia medida de una voz local: 282 ms) y documento de evaluación | **El micrófono real no se probó**, ni la precisión en español peruano. La voz definitiva queda pendiente, como se pidió |

## Huecos respecto al texto de la ampliación que la tabla de arriba NO recogía

Detectados al releer el documento contra el prompt (2026-12-02). Resueltos el primero y el de diseño adaptable.

| Pedido en la ampliación | Estado real |
|---|---|
| «La esfera debe aparecer **inicialmente en el centro**» | **Resuelto**: se abre centrada la primera vez que se entra en cada sesión del navegador; si se cierra, no vuelve a abrirse sola al recargar (queda el botón flotante) |
| TTS con «reproducción progresiva cuando sea posible» | No: se sintetiza la respuesta completa de una vez (el navegador no da streaming) |
| «Detección de inicio y fin de voz» propia | No: se usa la del reconocedor del navegador |
| «Diseño adaptable a diferentes resoluciones» | **Resuelto y comprobado** con Chrome sin interfaz (Playwright) en 320×568, 360×740, 414×896, 740×360 (horizontal) y 1366×768: la página mide lo mismo que la pantalla y ningún control de la esfera ni del panel se sale. Se corrigió: botones de cabecera que se salían, alturas con `dvh` (barra del navegador móvil), barra superior e indicadores que ensanchaban la página a 423 px, panel casi transparente en modo rendimiento y botón flotante encima de la tarjeta. No se probó en un teléfono físico |
| Preguntas de justificación (¿por qué se seleccionó esta zona?, ¿por qué se considera vulnerable?) | Parcial: `explicar_vulnerabilidad` y el informe explican con los datos de la simulación; **no existe «selección de zona»** porque el terreno es sintético |
| Viviendas: representar **cimientos, muros, techos, entorno y drenaje** | No: NEUROSIM tiene 5 tipologías con umbrales de daño, no una representación por elementos constructivos. El material «piedra con barro / ladrillo / madera» se limita a las tipologías existentes |
| «Simula el efecto del Fenómeno El Niño» | Se representa como lluvia intensa y prolongada, y el asistente lo dice; no hay un modelo del fenómeno |
| Aclaraciones cuando falta información | Solo se pregunta por lo esencial (el fenómeno); el resto usa valores por defecto declarados, no se pregunta cada parámetro |
| Distinguir «modelo simplificado» de «modelo físico validado» | Todo lo simulado se etiqueta «prototipo, no calibrado»; **no hay ningún modelo validado** que mostrar |

## Fallos reales encontrados y corregidos durante la validación

1. La voz anterior pisaba el estado tras confirmar una acción (volvía a «esperando confirmación» con la acción ejecutándose).
2. La expresión regular de coordenadas **perdía el signo** (latitud −9,53 se leía +9,53 y habría ubicado Perú en el hemisferio equivocado).
3. NEUROSIM dejaba la página en blanco por un `dt` negativo en el primer fotograma de la animación (fallo previo a esta integración).
4. La tarjeta central del asistente era casi transparente en el tema oscuro (usaba `--surface` en vez de `--surface-solid`).
5. Las explicaciones traían marcas de Markdown que el sintetizador podía leer en voz alta.

## Riesgos y límites que conviene tener presentes

- **No hay modelo de lenguaje autorizado.** La conversación es por intenciones, preguntas de aclaración y herramientas reales; no es conversación libre.
- **Todo lo simulado es sintético y no calibrado**; el daño de viviendas es ilustrativo. Nada de esto es una alerta ni una evaluación estructural.
- La rama `feature/neuro-rock-lab` también modifica el registro de NEUROCORE y los conteos de módulos: al fusionarla con esta rama habrá que ajustar `test_core.py` y `test_modules.py` (19 módulos).
- Nada de esto se ha publicado en `master`; el push y la fusión los decide el responsable.
