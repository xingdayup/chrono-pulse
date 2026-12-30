#!/bin/sh
set -eu

echo "[jiumai-api] running alembic upgrade head..."
alembic upgrade head

echo "[jiumai-api] starting uvicorn (single worker) on 0.0.0.0:${API_PORT:-8800}..."
exec uvicorn app.main:app --host 0.0.0.0 --port "${API_PORT:-8800}" --workers 1
