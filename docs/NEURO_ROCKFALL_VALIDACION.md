# NEURO ROCKFALL: verificación y validación

> **Estado científico actual: ningún resultado está validado.** Las pruebas siguientes VERIFICAN que el código resuelve correctamente el modelo de masa concentrada. **No VALIDAN** el modelo frente a caídas de rocas reales: eso exige evidencia independiente (trayectorias o depósitos observados) que hoy no existe en NEURODATA.

## 1. Verificación con soluciones analíticas (`tests/backend/test_rockfall_engine.py`, 18 pruebas)

| Caso | Referencia analítica | Tolerancia |
|---|---|---|
| Caída libre | t = √(2h/g), v = √(2gh), z(t) = z0 + h − ½gt² | 10⁻⁴ s, 10⁻³ m/s, 10⁻⁹ m |
| Energía cinética | E = ½mv² en el impacto | 10⁻⁴ relativo |
| Rebote en llano | v' = Rn·v; tiempo entre impactos 2v'/g; ápice Rn²·h; pérdida (1 − Rn²)·E | 10⁻⁶; 2·10⁻³ |
| Impacto oblicuo con fricción | \|v't\| = vt − μi(1+Rn)\|vn\| | 10⁻⁴ |
| Deslizamiento en plano inclinado | a = g(sin θ − μ cos θ); v = a·t; s = ½at² | 10⁻⁶ en v; 2·10⁻³ en s (Euler semi-implícito, error O(Δt)) |
| Bloque retenido por la fricción | tan θ < μr ⇒ no se mueve | exacto |
| Ladera que termina en llano | se detiene en el llano, energía no crece, sin penetración | — |
| Terreno rugoso aleatorio | energía mecánica no crece; penetración ≤ 1 mm; valores finitos | 10⁻⁶ relativo |
| Sensibilidad al paso temporal | v máx. con Δt = 0,01 y 0,005 s | < 2 % |
| Depresión en V | detención por estancamiento, no por tiempo máximo | — |
| Casos límite | salida del área, inicio fuera o sin dato, dirección de máxima pendiente | — |
| Unidades y parámetros | unidad incompatible, fuera de rango, faltantes en modo científico, relleno en demostración, masa derivada | — |

## 2. Integración (`tests/backend/test_simulator.py`, 20 pruebas)

DEM sintético (ladera de 40° que termina en un llano) y obstáculos de prueba, sin red: lectura del DEM y coordenadas (pendiente 40°, orientación 180°), validación del DEM, permisos (lector 403), límite por perfil, objetos simulados obligatoriamente etiquetados, ejecución completa, catálogo de NEURO PREDICTION como simulación, informe Markdown/JSON con todas las secciones, **reproducibilidad por SHA-256**, semillas distintas ⇒ resultados distintos, versionado e historial, comparación A–D (física idéntica, cambios y constantes, barrera cruzada, exposición de una vivienda y de celdas arbóreas), **cancelación** (estado «cancelado»), descarga de obstáculos con confirmación de tamaño, NEUROVOICE con la ejecución activa y sin inventar, registro en NEUROCORE.

## 3. Frontend (`frontend/tests/simGeometry.test.ts`, `node --test`, 10 pruebas)

Coordenadas escena ↔ lon/lat, vóxel (límite de instancias, sin terreno inventado, altura solo visual, ≥ 64 niveles), curvas de nivel, **alternancia de modos** (trayectoria, vóxel y superficie comparten coordenadas y alturas), paleta con leyenda, interpolación de la reproducción, marcas de leyenda.

## 4. Prueba con datos reales (25 nov. 2026)

- DEM GLO-30 de Huaraz (`32108f1b…`, celda ≈34,6 m). Inicio en lon −77,492, lat −9,531 (ladera de 39,6°, 3 331 m), 40 trayectorias, semilla 2026, preset de demostración.
- Validación del DEM: CRS ok, sin faltantes; **advertencia de resolución** (34,6 m > 5 m) y de precisión vertical.
- Resultado (escenario A, tras el criterio de estancamiento): 36 detenidos y 4 detenidos en depresión; alcance P50 48 m, P95 93 m, máx. 100 m; ángulo de alcance P50 27,9°; velocidad máx. P95 22 m/s; energía máx. P95 707 kJ; 11 celdas alcanzadas (0,013 km²). Energía sin ganancia y sin penetración. 1,9–3,7 s y ≈120–136 MB de pico por escenario en el perfil ligero.
- A–D: física **idéntica** entre A y D (mismo SHA-256); solo cambian obstáculos y barrera. B: 5 celdas arbóreas en la zona alcanzada; C y D: ninguna vivienda ni vía alcanzada; la barrera hipotética a 880 m no fue cruzada.
- Reproducción del escenario A: **idéntica** (SHA-256 `b9effa1c…`).
- La primera ejecución real reveló que 4 trayectorias agotaban el tiempo oscilando en una depresión en V: se añadió el criterio de estancamiento y su prueba.

**Lectura honesta:** que el alcance sea de ~100 m depende sobre todo de μr = 0,45 (supuesto) y del DEM de 35 m, que suaviza la ladera. No se ha contrastado con ningún evento: es un ESCENARIO HIPOTÉTICO.

## 5. Qué haría falta para validar

1. DEM de 1–5 m (LiDAR o fotogrametría) de la ladera.
2. Eventos documentados con punto de salida, depósito y tamaño de bloque (INGEMMET da puntos de «caída» sin dimensiones ni alcance).
3. Calibrar con una parte de los eventos y contrastar con otra independiente (alcance, ángulo de alcance, dispersión lateral), con un protocolo prerregistrado como en la misión 2.1.
4. Solo entonces: SIMULACIÓN CALIBRADA y, tras el contraste, VALIDADA BAJO ALCANCE DEFINIDO.
