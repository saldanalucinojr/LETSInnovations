# Build from the repository root: the image needs backend/ and frontend/.
FROM python:3.14-slim
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
ENV PYTHONUNBUFFERED=1
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev
COPY backend/ ./
COPY frontend/ /app/frontend/
RUN useradd --create-home app
USER app
# Migrations are not run here: run them as a release step.
CMD ["sh", "-c", "exec .venv/bin/gunicorn config.wsgi:application --bind 0.0.0.0:${PORT:-10000} --workers 2 --timeout 120"]
