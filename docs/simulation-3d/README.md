# Motor de simulación territorial 3D (`modules/neurosim`) — diseño

Estado: **DISEÑO APROBADO · NO IMPLEMENTADO** (fase 3 de la integración, dic. 2026).

## 1. Representación del mundo
- **Mapa de alturas 2,5D con capas por columna**, dibujado como bloques. La física opera sobre columnas
  continuas; los bloques son solo la apariencia (como en `SimScene3D`, donde el vóxel «solo cambia la apariencia»).
- Capas por celda (float32): `z_roca`, `espesor_suelo`, `material` (índice), `h_agua`, `qx`, `qy` (caudal unitario),
  `c_sed` (concentración de sedimento), `veg` (cobertura 0–1), `estructura` (índice de vivienda/medida).
- **Sectores (chunks) de 32×32 celdas** para el renderizado y el envío incremental de fotogramas.
- Tamaño de dominio por perfil: 128² (ligero), 256² (estándar), 512² (potente). Memoria ≈ 9 capas × 4 B × celdas
  (256² ≈ 2,4 MB): el límite real es la CPU, no la RAM.

## 2. Materiales (parámetros declarados con fuente en docs/environmental-models/)
| Material | Propiedades usadas |
|---|---|
| Roca/piedra | densidad, resistencia (no erosionable en la escala del escenario), fricción y restitución (simulador de rocas) |
| Tierra | cohesión, ángulo de fricción, conductividad hidráulica, τc de erosión, Manning |
| Arena | sin cohesión, τc bajo, transporte por arrastre |
| Barro | estado de flujo: agua + sedimento con concentración > umbral → reología Voellmy |
| Vegetación / árboles | rugosidad extra, cohesión de raíces, intercepción e infiltración |
| Construcciones | perfil de vivienda (ver §5) |

## 3. Procesos y acoplamiento (un paso de tiempo)
1. Lluvia del hietograma → infiltración (SCS-CN u Horton según material) → lluvia efectiva.
2. **Agua somera local-inercial** (Bates et al., 2010; de Almeida et al., 2012): actualiza `qx`, `qy`, `h_agua`; Δt por CFL.
3. Erosión/depósito por exceso de esfuerzo cortante; actualiza `espesor_suelo` y `c_sed` (conservación de sedimento).
4. Si `c_sed` > umbral → la celda pasa a **flujo de detritos** (fricción Voellmy).
5. Saturación → factor de seguridad de talud infinito; FS < 1 → deslizamiento (masa liberada al flujo de detritos).
6. Rocas: inicio desde celdas inestables → adaptador a `modules/simulator` (lumped mass existente).
7. Viviendas: ingreso de agua, socavación, daño potencial. Evacuación: rutas recalculadas por fotograma clave.

## 4. Protocolo de fotogramas (backend → frontend)
- Cada N pasos físicos se emite un **fotograma**: por sector modificado, `h_agua`, `c_sed`, `Δz` cuantizados (cm).
- El frontend interpola **solo visualmente** entre fotogramas; los valores mostrados en tablas son los calculados.
- Metadatos obligatorios: `modelo`, `estado`, `procedencia="simulado"`, `parametros`, `semilla`, `dt_medio_s`, `balance_masa`.

## 5. Viviendas tradicionales
Perfil configurable: material de muros (adobe, tapial, quincha, piedra, albañilería, madera), techo
(calamina, teja, paja, losa), altura de sobrecimiento (m), profundidad de cimentación (m), revoque (sí/no),
drenaje perimetral (sí/no), pisos. Salidas: profundidad y duración del agua en la vivienda, socavación en el cimiento,
**daño potencial ilustrativo** (ninguno/leve/moderado/grave). Aviso fijo: *no es una evaluación estructural*.

## 6. Evacuación y zonas seguras
- Zonas seguras: celdas sobre la inundación máxima del escenario y con FS alto (umbral declarado).
- Rutas: camino de menor coste en la rejilla; celdas intransitables si `h·v` supera el umbral para adultos
  y otro **más estricto para niños** (umbrales con referencia en docs/environmental-models/).

## 7. Escenarios de prevención
A = sin medidas · B = medidas elegidas por el usuario · C = búsqueda acotada de combinaciones dentro de un
presupuesto que minimiza la exposición. Se registran todos los parámetros de cada escenario.

## 8. Renderizado (frontend)
Extiende `maps/SimScene3D.tsx` / `ScenarioScene3D.tsx`: InstancedMesh por sector y material, LOD 2×2/4×4 en
sectores lejanos, agua translúcida actualizada por fotograma, calidad baja/media/alta, render bajo demanda,
WebGL2 (WebGPU opcional, sin depender de él). Paleta de bloques propia.

## 9. Verificación prevista
Balance de masa; rotura de presa 1D frente a la solución analítica de Ritter; comparación con `landlab`
(OverlandFlow) como dependencia **solo de pruebas**; tiempo por paso y memoria en perfiles estándar y ligero.
