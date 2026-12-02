# Integración con GitHub y entre sesiones de Claude Code

Complementa (no sustituye) a [../ESTRATEGIA_GITHUB_Y_VERSIONADO.md](../ESTRATEGIA_GITHUB_Y_VERSIONADO.md).

## Estado del repositorio (auditado el 1 dic. 2026)
- Remoto: https://github.com/yisus-98q/neuroambiental-ia — **actualmente público** (el documento de estrategia dice
  «privado»: discrepancia pendiente de decidir por el responsable; no se ha cambiado nada).
- `master`: 64 commits (781341e). Tag: `mision-2.0-congelada`. Sin issues, PR ni releases.
- Ramas remotas: `feature/fases-pendientes` (ya fusionada), `feature/neuro-rock-lab` (3 commits por delante de master).
- Rama de esta integración: `feature/simulacion-territorial` (local hasta que se autorice el push).
- **Sin archivo LICENSE** → solo se incorpora código externo MIT/BSD/Apache; nada GPL.

## Cómo se comunican los dos ámbitos de Claude Code
No hay comunicación en tiempo real. Todo pasa por Git y por archivos versionados:

| Ámbito | Qué contiene | Archivo |
|---|---|---|
| Global (usuario, cada equipo) | Solo reglas generales y un **puntero** a este repositorio | `%USERPROFILE%\.claude\CLAUDE.md` |
| Proyecto (versionado) | Instrucciones, reglas por área y estado del trabajo | `AGENTS.md`, `CLAUDE.md`, `.claude/rules/`, `docs/claude/HANDOFF.md` |

Ciclo de una sesión:
1. `git pull` → `git status` → leer `docs/claude/HANDOFF.md`.
2. Trabajar en la rama `feature/...`.
3. Actualizar `HANDOFF.md` y hacer commit (cambios + HANDOFF en el mismo commit).
4. Push **solo con autorización** (`scripts\sincronizar_github.bat`). La otra sesión lo recibe con su próximo `git pull`.

## Repositorios externos evaluados (1 dic. 2026)
| Proyecto | Licencia | Decisión |
|---|---|---|
| three.js | MIT | Se mantiene (ya integrado) |
| BabylonJS/Babylon.js | Apache-2.0 | No: reemplazaría una tecnología que funciona |
| gkjohnson/three-mesh-bvh | MIT | Opcional (selección de bloques en mallas grandes) |
| landlab/landlab | MIT | Solo como dependencia de **pruebas** (comparar agua somera y erosión); arrastra ~30 paquetes |
| numba/numba | BSD-2-Clause | Opcional si NumPy resulta lento (instala en Python 3.14) |
| jblindsay/whitebox-tools | MIT | Opcional para preprocesar el DEM |
| pysheds, richdem | GPL-3.0 | **No** (incompatible con un repositorio sin licencia) |
| anuga_core | sin licencia clara | No |
| fenomas/noa (motor vóxel) | MIT | No: sin actividad desde 2023 y duplica el renderizador actual |
