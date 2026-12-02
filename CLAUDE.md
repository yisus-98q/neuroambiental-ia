@AGENTS.md

## Específico de Claude Code
- Al empezar: `git pull` (si hay remoto accesible), `git status` y lee `docs/claude/HANDOFF.md`.
- Las reglas por área están en `.claude/rules/` y se cargan solas según los archivos que toques.
- Para investigar el repositorio a fondo usa un subagente de exploración; lee por rangos, no archivos enteros grandes (`hazards.py`, `service.py` y `SimulatorPage.tsx` superan 20–40 KB).
- Al terminar una tarea: actualiza `docs/claude/HANDOFF.md` (secciones fijas) y deja el commit preparado en la rama; el push lo decide el responsable.
- Responde en español.
