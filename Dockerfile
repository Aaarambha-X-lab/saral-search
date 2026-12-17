# ==============================================================================
# Multi-Stage In-VPC Production & Evaluation Container for Anvi Search (`csearch`)
# Stage 1: Build Next.js Static Warm-Paper Showroom (`web/out`)
# Stage 2: Python 3.12 + uv + FastAPI + Mounted Wagtail Merchandiser Workbench
# ==============================================================================

FROM node:22-bookworm-slim AS web-builder
WORKDIR /build/web
RUN corepack enable && corepack prepare pnpm@10.15.1 --activate
COPY web/package.json web/pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile
COPY web/ ./
ENV NEXT_PUBLIC_API_URL=""
RUN pnpm run build

FROM python:3.12-slim-bookworm AS runtime
WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    ca-certificates \
    zip \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.6.6 /uv /uvx /usr/local/bin/

COPY pyproject.toml uv.lock README.md LICENSE NOTICE manage.py ./
COPY src/ ./src/
COPY ops/ ./ops/
COPY tools/ ./tools/
RUN uv sync --frozen --no-dev

COPY --from=web-builder /build/web/out ./web/out

RUN .venv/bin/python manage.py collectstatic --noinput

EXPOSE 8080
CMD [".venv/bin/uvicorn", "csearch.api.app:app", "--host", "0.0.0.0", "--port", "8080"]
