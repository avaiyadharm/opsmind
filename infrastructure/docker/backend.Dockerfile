# syntax=docker/dockerfile:1.7
# Multi-stage build for the API and the worker processes (same image, different command).
FROM python:3.11.11-slim AS builder
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /build
COPY requirements.txt requirements-dl.txt requirements-observability.txt ./
ARG WITH_DL=false
ARG WITH_OBSERVABILITY=false
# CPU-only torch wheels keep the image small enough for laptops
RUN python -m venv /venv && /venv/bin/pip install -r requirements.txt && \
    if [ "$WITH_DL" = "true" ]; then /venv/bin/pip install --extra-index-url https://download.pytorch.org/whl/cpu -r requirements-dl.txt; fi && \
    if [ "$WITH_OBSERVABILITY" = "true" ]; then /venv/bin/pip install -r requirements-observability.txt; fi

FROM python:3.11.11-slim
ENV PATH=/venv/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/app/backend:/app
RUN useradd --system --uid 10001 --home /app opsmind && apt-get update && apt-get install -y --no-install-recommends curl && rm -rf /var/lib/apt/lists/*
COPY --from=builder /venv /venv
WORKDIR /app
COPY agent ./agent
COPY ml_engine ./ml_engine
COPY rag_engine ./rag_engine
COPY ai_engine ./ai_engine
COPY backend ./backend
COPY knowledge_base ./knowledge_base
COPY scripts ./scripts
COPY reports ./reports
COPY infrastructure/docker/entrypoint.sh /entrypoint.sh
RUN mkdir -p /app/data /app/artifacts/models && chown -R opsmind /app/data /app/artifacts /app/reports && chmod +x /entrypoint.sh
USER opsmind
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --retries=5 CMD curl -fsS http://localhost:8000/health || exit 1
ENTRYPOINT ["/entrypoint.sh"]
CMD ["api"]
