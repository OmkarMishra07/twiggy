FROM node:22-alpine AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.13.9 /uv /usr/local/bin/uv
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PATH="/app/.venv/bin:$PATH"
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev
COPY alembic.ini .
COPY migrations migrations
COPY twiggy twiggy
COPY data data
COPY --from=web /web/dist web/dist
EXPOSE 8000
CMD ["sh", "-c", "alembic upgrade head && python -m twiggy.seed && exec uvicorn twiggy.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
