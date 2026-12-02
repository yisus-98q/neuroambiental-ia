#!/bin/sh
# Arranque en Railway: migraciones (solo añaden tablas), admin inicial si se definió NEURO_ADMIN_PASSWORD, servidor.
set -e
mkdir -p /data/uploads /data/rocklab
cd /app/backend
python -m app.cli migrate
if [ -n "$NEURO_ADMIN_PASSWORD" ]; then
  python -m app.cli create-admin --username "${NEURO_ADMIN_USER:-admin}" || true   # ya existe: no se toca
fi
exec python -m uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --workers 1 --proxy-headers --forwarded-allow-ips='*'
