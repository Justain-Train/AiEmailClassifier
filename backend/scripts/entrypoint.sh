#!/bin/sh
# Container entrypoint: apply migrations, then serve. Only Dev 3 writes migrations (TASKS.md).
set -eu
alembic upgrade head
exec uvicorn app.main:app_factory --factory --host 0.0.0.0 --port "${PORT:-8000}"
