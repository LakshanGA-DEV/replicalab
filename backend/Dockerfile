# API and workers. The sandbox image is separate: see runner/Dockerfile.
ARG BASE_IMAGE=python:3.12-slim-trixie
ARG DOCKER_CLI_IMAGE=docker:29-cli
FROM ${DOCKER_CLI_IMAGE} AS docker-cli

FROM ${BASE_IMAGE} AS build
ENV UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1 UV_PYTHON_DOWNLOADS=never
RUN python3 -m pip install --no-cache-dir uv==0.11.32
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY . .
RUN uv sync --frozen --no-dev

FROM ${BASE_IMAGE} AS app
RUN apt-get update && apt-get install -y --no-install-recommends postgresql-client \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --uid 10001 --create-home replicalab \
    && install -d -o 10001 -g 10001 /data/storage /data/runtime
COPY --from=build --chown=root:root /app /app
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    REPLICALAB_STORAGE_DIR=/data/storage REPLICALAB_RUNTIME_DIR=/data/runtime
WORKDIR /app
USER 10001:10001
EXPOSE 8000
CMD ["replicalab", "serve", "--host", "0.0.0.0"]

# Only this image contains a Docker client. It starts the sandbox containers.
FROM app AS runner
COPY --from=docker-cli /usr/local/bin/docker /usr/local/bin/docker
CMD ["replicalab", "worker", "--queues", "execution"]
