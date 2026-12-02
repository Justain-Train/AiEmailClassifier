# BE-7: backend image. Build from the repo root (the uv workspace needs contracts/, ml/, agents/):
#   docker build -f backend/Dockerfile -t ai-email-backend .
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

# Dependencies first, so code edits don't invalidate this layer.
COPY pyproject.toml uv.lock .python-version ./
COPY contracts/pyproject.toml contracts/pyproject.toml
COPY ml/pyproject.toml ml/pyproject.toml
COPY agents/pyproject.toml agents/pyproject.toml
COPY backend/pyproject.toml backend/pyproject.toml
RUN uv sync --frozen --no-dev --package backend --no-install-workspace

COPY contracts contracts
COPY ml ml
COPY agents agents
COPY backend backend
RUN uv sync --frozen --no-dev --package backend

RUN useradd --create-home --uid 10001 app && chown -R app /app
USER app

WORKDIR /app/backend
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=20s --retries=5 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/api/v1/health', timeout=2)"

ENTRYPOINT ["sh", "scripts/entrypoint.sh"]
