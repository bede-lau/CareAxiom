FROM node:24.21.0-bookworm-slim AS frontend-build

WORKDIR /app
COPY package.json package-lock.json ./
COPY frontend/package.json frontend/package.json
RUN npm ci
COPY frontend frontend
RUN npm run build

FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS backend-dependencies

WORKDIR /app
COPY pyproject.toml uv.lock ./
# Use locked versions for the offline API. Connected adapters load their SDKs only when enabled.
RUN uv export --frozen --no-dev --no-emit-project --no-hashes --no-header --no-annotate \
        --output-file /tmp/constraints.txt \
    && uv venv /opt/venv \
    && uv pip install --no-cache --python /opt/venv/bin/python --constraint /tmp/constraints.txt \
        fastapi pydantic-settings pyyaml "uvicorn[standard]"

FROM python:3.12-slim-bookworm

WORKDIR /app
ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONPATH="/app/src" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MEDICAL_DESERT_ENVIRONMENT=public-demo \
    MEDICAL_DESERT_IDENTITY_MODE=public_demo \
    MEDICAL_DESERT_DATABASE_PATH=/tmp/careaxiom/public-demo.db
COPY --from=backend-dependencies /opt/venv /opt/venv
COPY config config
COPY src/medical_desert src/medical_desert
COPY --from=frontend-build /app/src/medical_desert/presentation/static src/medical_desert/presentation/static

USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=5s \
    CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + (os.getenv('PORT') or '8000') + '/api/health', timeout=3).close()"]
CMD ["python", "-c", "from medical_desert.api.main import run; run()"]
