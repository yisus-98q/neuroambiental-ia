---
paths:
  - "frontend/src/maps/**"
  - "frontend/src/pages/**"
---

# Reglas para el 3D (frontend)

- **El 3D solo representa**: reproduce fotogramas calculados por el backend. No calcules física en el navegador.
- Rendimiento (equipos de 4–16 GB, gráficos integrados, WebGL2):
  - Una `InstancedMesh` por sector (chunk) y material; nunca miles de `Mesh` sueltos.
  - Render **bajo demanda** (solo durante animación o interacción); sin bucle continuo en reposo.
  - Nivel de detalle: sectores lejanos con bloques agregados (2×2 o 4×4).
  - Calidad ajustable (baja/media/alta) guardada en `services/prefs.ts`.
  - Libera geometrías, materiales y texturas en el `cleanup` del `useEffect` (`dispose()`).
- Componentes 3D cargados con `lazy()` (no inflar el bundle inicial).
- Estética de bloques con **paleta propia** (`maps/terrainPalette.ts`, `maps/colors.ts`). No uses texturas, nombres ni recursos de Minecraft u otros juegos.
- Siempre visible en pantalla: estado del modelo (p. ej. «ESCENARIO ILUSTRATIVO · NO CALIBRADO») y procedencia de los datos.
- Viviendas: los colores de daño indican **daño potencial ilustrativo**, con aviso de que no es una evaluación estructural.
