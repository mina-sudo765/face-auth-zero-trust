FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=8000 \
    FACE_AUTH_ENV=production \
    FACE_AUTH_DB_PATH=/data/face_auth.sqlite3

WORKDIR /app

# Create a dedicated non-root user and writable data directory for SQLite.
RUN addgroup --system --gid 10001 appgroup \
    && adduser --system --uid 10001 --gid 10001 --no-create-home appuser \
    && mkdir -p /data \
    && chown appuser:appgroup /data

COPY requirements.txt ./
RUN python -m pip install --upgrade pip \
    && pip install -r requirements.txt

COPY --chown=appuser:appgroup backend ./backend
COPY --chown=appuser:appgroup migrations ./migrations

USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import os, urllib.request; port = os.getenv('PORT', '8000'); urllib.request.urlopen(f'http://127.0.0.1:{port}/health', timeout=3)" || exit 1

CMD ["sh", "-c", "exec uvicorn backend.app:app --host 0.0.0.0 --port \"${PORT:-8000}\""]
