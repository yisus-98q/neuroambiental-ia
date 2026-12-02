# Despliegue futuro: frontend en Vercel, backend aparte

Estado: **preparado, no desplegado** (requiere autorización explícita). Revisado el 2026-12-02.

## Por qué el backend NO va a Vercel

- El backend es un proceso **persistente**: el Job Manager ejecuta entrenamientos y campañas en un hilo propio y
  los recupera al reiniciar. Las funciones serverless de Vercel terminan con cada petición: los trabajos morirían.
- Usa SQLite en disco (`data/neuroambiental.db`), archivos subidos, modelos y checkpoints locales.
- Debe correr con **un solo worker** (`--workers 1`): el candado de trabajos es por proceso.
- Piper y llama.cpp son ejecutables locales opcionales.

Opciones para el backend: el equipo principal con un túnel (p. ej. Cloudflare Tunnel), o un servicio con disco
persistente (Railway, Render, Fly.io) con un volumen para `data/`. Si se usa Postgres (Supabase ya está integrado
para sincronización), revisar antes la configuración de `NEURO_DATABASE_URL`.

## Frontend en Vercel

El frontend es una SPA de Vite con rutas por hash (`#/...`): no necesita reescrituras para las rutas.
Llama a la API con rutas relativas `/api/...`, así que hay que reenviar `/api` al backend:

```json
// frontend/vercel.json  (crear cuando exista la URL pública del backend)
{
  "rewrites": [{ "source": "/api/:path*", "destination": "https://<URL-DEL-BACKEND>/api/:path*" }]
}
```

Configuración del proyecto en Vercel: raíz `frontend`, build `npm run build`, salida `dist`.

## Antes de publicar (lista de comprobación)

- [ ] `CORS`: añadir el dominio de Vercel a `cors_origins` del backend.
- [ ] HTTPS de extremo a extremo (los tokens viajan en la cabecera Authorization).
- [ ] No hay secretos en Git: `.env` está en `.gitignore` (comprobado el 2026-12-02 con `git ls-files` y búsqueda
      de patrones de claves: sin resultados).
- [ ] Datos: `data/` (BD, cargas, ROCK LAB) está ignorado. `datasets/rocklab/manifests/` solo tiene metadatos
      (hashes, rutas relativas, conteos), sin datos personales; `plan_auto10000.json` pesa 9 MB.
- [ ] La foto de fondo `frontend/public/fondo-montanas.jpg` tiene licencia desconocida: confirmarla antes de un
      despliegue público.
- [ ] Modelos y voces (`D:\neuro_runtime`) no se versionan: se instalan en el equipo que ejecuta el backend.
