# Agent service. Dependencies are installed from uv.lock, so the image matches local dev exactly.
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.11.32 /uv /uvx /bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PYTHONUNBUFFERED=1

WORKDIR /app

# 1. Dependencies only (cached layer while code changes)
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

# 2. Application code
COPY src ./src
RUN uv sync --frozen --no-dev \
 && useradd --system --create-home app \
 && mkdir -p /data && chown app:app /data

USER app
ENV PATH="/app/.venv/bin:$PATH" \
    DATABASE_PATH=/data/app.db

EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --retries=6 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz')"

CMD ["rbac-agent"]
