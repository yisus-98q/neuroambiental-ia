# Datos, secretos y Git (aplica a todo el repositorio)

- Nunca leas ni muestres `.env`, claves (`SUPABASE_SECRET_KEY`, `N8N_API_KEY`, `N8N_WEBHOOK_SECRET`) ni tokens.
- No versionar: `.env`, `data/*.db`, `data/uploads/`, `*.joblib`, `*.tif`, datos de INGEMMET (sin licencia abierta).
  Los datasets se **reproducen** con los comandos de descarga y se verifican con el SHA-256 del manifiesto.
- Trabajo en ramas `feature/<tema>`; commits pequeños con mensaje en español que diga qué y por qué.
- `git push` **solo con autorización explícita**, y preferiblemente con `scripts\sincronizar_github.bat`
  (bloquea secretos y archivos > 50 MB, ejecuta las pruebas y nunca hace force push).
- Antes de publicar: `python scripts\comprobar.py` en verde.
- Ningún dato se envía a servicios externos (LLM, APIs) sin autorización expresa.
