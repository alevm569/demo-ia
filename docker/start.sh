#!/bin/sh
# Arranque del contenedor: migra la base (si hay DATABASE_URL) y levanta el API.
# Se usa en lugar del "Pre-Deploy Command" de Render, que el plan gratuito no ofrece.
set -e

if [ -n "$DATABASE_URL" ]; then
  echo '{"nivel": "INFO", "logger": "arranque", "mensaje": "Aplicando migraciones"}'
  alembic upgrade head
else
  echo '{"nivel": "WARNING", "logger": "arranque", "mensaje": "DATABASE_URL no definida: se omiten migraciones"}'
fi

exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8080}" \
  --proxy-headers --forwarded-allow-ips="*"
