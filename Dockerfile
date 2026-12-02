# Backend de NEUROAMBIENTAL IA para la nube (Railway). La interfaz se publica aparte (Vercel).
# Datos persistentes en el volumen /data: BD SQLite, archivos subidos y ROCK LAB.
FROM python:3.14-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONUTF8=1 PYTHONPATH=/app/backend \
    NEURO_DATABASE_URL=sqlite:////data/neuroambiental.db \
    NEURO_UPLOADS_DIR=/data/uploads \
    NEURO_ROCKLAB_DIR=/data/rocklab \
    NEURO_LLM_ENABLED=0
COPY backend/requirements-lock.txt backend/requirements-lock.txt
RUN pip install --no-cache-dir -r backend/requirements-lock.txt
COPY backend backend
COPY datasets datasets
COPY data/samples data/samples
COPY scripts/railway_start.sh scripts/railway_start.sh
# Un solo worker: el Job Manager y su candado viven en este proceso.
CMD ["sh", "scripts/railway_start.sh"]
