# syntax=docker/dockerfile:1
# Build from repo root. backend/Dockerfile.dockerignore admits only runtime source/manifests.
FROM python:3.12-slim-bookworm AS build
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv PIP_DISABLE_PIP_VERSION_CHECK=1
# Engine packages are git sources (Onolys/onolys @ engine-v0), so the build stage needs git + network.
RUN apt-get update \
    && apt-get install -y --no-install-recommends git ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir uv==0.13.4
WORKDIR /src
# Both workspace manifests are needed for the frozen lock.
COPY pyproject.toml uv.lock ./
COPY core/pyproject.toml core/pyproject.toml
COPY backend/pyproject.toml backend/pyproject.toml
RUN uv sync --frozen --no-dev --package onolys-eval-backend --no-install-workspace
COPY core/src core/src
COPY backend/src backend/src
COPY backend/prices.yaml backend/prices.yaml
RUN uv sync --frozen --no-dev --no-editable --package onolys-eval-backend

FROM python:3.12-slim-bookworm
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --system --uid 10001 --create-home onolys
COPY --from=build /opt/venv /opt/venv
COPY config /app/config
ARG GIT_SHA=dev
ENV PATH=/opt/venv/bin:$PATH PYTHONUNBUFFERED=1 PORT=8080 ENV=staging \
    GIT_SHA=${GIT_SHA} \
    LITELLM_LOCAL_MODEL_COST_MAP=True
WORKDIR /app
USER onolys
EXPOSE 8080
CMD ["sh", "-c", "exec uvicorn --factory onolys_eval_backend.app:create_app --host 0.0.0.0 --port ${PORT} --no-access-log --proxy-headers --forwarded-allow-ips='*'"]
