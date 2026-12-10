# Single-container build used by Render: dashboard, API and worker together.
# (docker-compose.yml runs them as separate containers instead.)

FROM node:24-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    STATIC_DIR=/app/static RUN_WORKER_IN_API=true
WORKDIR /app

COPY backend/requirements.txt .
# libatomic1 is needed by the Node runtime bundled with Playwright.
RUN apt-get update && apt-get install -y --no-install-recommends libatomic1 \
    && pip install --no-cache-dir -r requirements.txt && playwright install --with-deps chromium

COPY backend/alembic.ini ./
COPY backend/alembic ./alembic
COPY backend/app ./app
COPY --from=web /web/dist ./static

RUN useradd --create-home appuser
USER appuser

# Apply database migrations, then start. Render provides PORT.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
