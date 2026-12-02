# AGENTS.md — NEUROAMBIENTAL IA

Instrucciones para cualquier agente de IA (Claude Code u otros) que trabaje en este repositorio.
Es el documento **canónico**: `CLAUDE.md` lo importa y `.claude/rules/` lo complementa por áreas. No dupliques estas reglas en otros sitios.

## Qué es
Sistema de inteligencia territorial predictiva (Perú, piloto en Huaraz): datos geoespaciales → modelos de IA con
validación espacial → simulación de escenarios ambientales en 3D → medidas de prevención.
**Las métricas son experimentales: no son alertas oficiales ni sustituyen a INDECI/COEN.**

## Arquitectura (resumen; detalle en docs/architecture/)
| Capa | Tecnología | Dónde |
|---|---|---|
| Interfaz | React 19 + Vite 8 + TypeScript + Three.js (3D) + MapLibre (mapas) | `frontend/src/` |
| API | FastAPI (una sola app, puerto 8000, sirve también `frontend/dist`) | `backend/app/api/` |
| Módulos | Un paquete por dominio con `descriptor.py` (contrato ModuleDescriptor) | `backend/app/modules/` |
| Datos | SQLite + SQLAlchemy + Alembic (`backend/migrations`); archivos en `data/` (no versionados) | `backend/app/models/` |
| Cálculo | NumPy, SciPy, rasterio, scikit-learn, OpenCV | — |
| Perfiles de hardware | `ligero` (<8 GB) / `estandar` (8–24 GB) / `potente` (≥24 GB) | `backend/app/core/hardware.py` |

Piezas 3D y de simulación existentes (**no se reemplazan**; se extienden o se envuelven con adaptadores):
- `modules/simulator/` — caída de rocas con física de masa concentrada sobre un DEM real (SI, validación del DEM).
- `modules/neuro3d/hazards.py` — ciudad sintética 64×64 con fenómenos simplificados y medidas paramétricas.
- `modules/neuro3d/scenarios.py`, `dem.py` — susceptibilidad heurística, inundación «bañera», D8.
- `frontend/src/maps/SimScene3D.tsx`, `ScenarioScene3D.tsx` — renderizado vóxel con InstancedMesh; **solo visual**.
- En diseño: `modules/neurosim/` — motor territorial (agua, erosión, barro, deslizamientos, viviendas, evacuación). Ver docs/simulation-3d/.

## Comandos
Desde la raíz del repo, con `PYTHONPATH=backend\.deps;backend` (lo fija `scripts\_entorno.bat`):
- Arrancar todo: `ABRIR_NEUROAMBIENTAL.bat` (o `scripts\iniciar.bat`); desarrollo con recarga: `scripts\iniciar-desarrollo.bat`.
- Verificación completa (pytest + tipos + build del frontend): `python scripts\comprobar.py`.
- Solo backend: `python -m pytest` (configurado en `pytest.ini`).
- CLI: `cd backend && python -m app.cli <migrate|create-admin|load-samples|importar-ingemmet|descargar-dem|...>`.
- Migraciones: `python -m app.cli migrate` (solo añaden; nunca borran datos).

## Reglas científicas (obligatorias)
1. **Cada resultado declara su procedencia**: `medido`, `historico`, `simulado` o `predicho`. Nunca se mezclan sin etiqueta.
2. **Cada modelo declara su estado** (p. ej. «ESCENARIO ILUSTRATIVO · NO CALIBRADO») y sus aproximaciones en el docstring y en docs/environmental-models/.
3. **La física se calcula en el backend; el frontend solo representa.** Nada de «física» hecha con animaciones.
4. Cada módulo documenta **entradas, salidas, unidades (SI), supuestos y métricas**.
5. La validación honesta es la **espacial**; una métrica aleatoria alta no es un buen modelo.
6. Las viviendas: los resultados son **daño potencial ilustrativo**, nunca una certificación estructural.
7. No inventes parámetros sin fuente: si no hay referencia, márcalo como «supuesto declarado».

## Reglas de trabajo
- **Audita antes de modificar.** No reemplaces módulos que funcionan; extiende.
- Cambios de código **en una rama** (`feature/...`), nunca directamente en `master`.
- **No hagas `git push`** sin autorización explícita del responsable. Para publicar se usa `scripts\sincronizar_github.bat`.
- No borres datos (`data/`), ni bases `.db`, ni migraciones existentes.
- **Secretos**: nunca leas, muestres ni versiones `.env`, claves de Supabase, n8n o API. El `.env` está en `.gitignore`.
- No envíes datos a servicios externos (LLM, APIs) sin autorización expresa.
- Código externo: solo licencias compatibles (MIT, BSD, Apache). **El repo no tiene LICENSE: no incorporar GPL.**
- Si algo falla dos veces, para y explica el error exacto.

## Continuidad entre sesiones
- Estado vivo del trabajo: **`docs/claude/HANDOFF.md`**. Léelo al empezar; actualízalo al terminar.
- Sincronización: `git pull` al empezar, commits pequeños y descriptivos, y `HANDOFF.md` actualizado en el mismo commit.
  Las sesiones **no** se comunican en tiempo real: solo a través de Git y de este archivo.
