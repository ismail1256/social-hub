# Social Hub - production image (FastAPI backend + PWA frontend in one)
# Build context: the social-hub/ repo root (render.yaml sets it)
FROM python:3.12-slim

WORKDIR /app

COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/app/ ./app/
COPY frontend/ ./frontend/

# videos land here; attach a disk on Render to keep uploads across redeploys
VOLUME /app/uploads

EXPOSE 8000

# Render sets $PORT; bind to 0.0.0.0 so the container is reachable
CMD uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}
