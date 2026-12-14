FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
# Migra la base (si hay DATABASE_URL) y levanta uvicorn en $PORT.
CMD ["sh", "/app/docker/start.sh"]
