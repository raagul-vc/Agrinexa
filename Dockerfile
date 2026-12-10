# syntax=docker/dockerfile:1

# ---- Stage 1: Build React + TypeScript frontend
FROM node:20-slim AS web-build
WORKDIR /build/app/web
COPY app/web/package.json app/web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY app/web/ ./
RUN npm run build

# ---- Stage 2: Lean Python API + PyTorch CPU inference runtime
FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    AGRINEXA_DATA_DIR=/data \
    AGRINEXA_F1_MODEL_RUN=/data/runs/feature1/frcnn_mbv3_v5 \
    AGRINEXA_F1_SEX_RUN=/data/runs/feature1/sex_classifier_v2 \
    AGRINEXA_F1_RUNS_DIR=/data/runs/feature1 \
    AGRINEXA_F1_BASE_DATASET=/data/datasets/d1_flower_v1 \
    AGRINEXA_D1_VIDEOS=/data/videos \
    AGRINEXA_WEATHER=1 \
    PORT=8600

RUN apt-get update && apt-get install -y --no-install-recommends \
      libglib2.0-0 libgl1 curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements-prod.txt ./
RUN pip install --index-url https://download.pytorch.org/whl/cpu torch torchvision \
    && pip install -r requirements-prod.txt

COPY app/ ./app/
COPY ml/ ./ml/
COPY --from=web-build /build/app/web/dist ./app/web/dist

RUN mkdir -p /data && chmod 777 /data
EXPOSE 8600

HEALTHCHECK --interval=30s --timeout=5s --start-period=25s --retries=3 \
  CMD curl -fsS "http://127.0.0.1:${PORT}/api/health" || exit 1

CMD ["python", "app/scripts/docker_entrypoint.py"]
