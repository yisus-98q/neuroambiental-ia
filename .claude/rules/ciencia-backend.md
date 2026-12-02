---
paths:
  - "backend/app/modules/**"
  - "backend/app/api/**"
---

# Reglas para modelos y simulación (backend)

- Unidades **SI** en todo cálculo (m, s, kg, m³/s, Pa). Conversiones solo en la frontera con la interfaz.
- Cada función física indica en su docstring: ecuación o método, referencia bibliográfica, supuestos, límites de validez.
- Simulaciones **deterministas por semilla** (`numpy.random.Generator(seed)`); nunca `np.random.*` global.
- Conservación: los solucionadores de agua y sedimento deben tener una prueba de **balance de masa** (error relativo < 1e-6 con contornos cerrados).
- Paso de tiempo **adaptativo con condición CFL** documentada; nunca un Δt fijo que pueda volverse inestable.
- Cálculo **vectorizado con NumPy** (sin bucles Python por celda en dominios > 64×64). numba solo si se mide la necesidad.
- Respeta los límites del perfil (`core/hardware.detect_profile()`): tamaño de dominio, `n_jobs`, `ram_max_gb`. Un trabajo pesado a la vez (`core/jobs`).
- Todo resultado guardado lleva `procedencia` (`medido|historico|simulado|predicho`) y `estado` del modelo.
- `modules/simulator/` (caída de rocas) **no se modifica**: se usa desde otros módulos mediante adaptadores.
- Cada fenómeno nuevo se documenta en `docs/environmental-models/` (entradas, salidas, unidades, supuestos, métricas, referencias).
