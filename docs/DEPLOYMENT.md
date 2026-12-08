# AgriNexa — Production Deployment Guide

AgriNexa runs as a single FastAPI + prebuilt React container (`port 8600`) backed by a persistent `/data` directory (`agrinexa.db`, `media/`, `crops/`, `runs/`) or PostgreSQL (`AGRINEXA_DB_URL`).

## Hardware Sizing Notes
- **Full Vision + Analytics (`AGRINEXA_LOAD_MODEL=1`):** PyTorch CPU Faster R-CNN (`72.5 MB` weights) + OpenCV requires **>= 2 GB RAM** (Render `Standard`, Railway Pro, AWS `t3.small`/`t3.medium`, DigitalOcean `2 GB`, etc.).
- **Lightweight / Low-RAM Preview (`< 1 GB` RAM tiers):** Set `AGRINEXA_LOAD_MODEL=0`. Modules 2–5, Executive Dossier (`/report`), and all existing 48 Module 1 detections & census work cleanly; new photo/video inference uploads return `503` while the detector is disabled.

---

## Step 1: Export the Slim Runtime Data Bundle (~145 MB)

`C:\AgriNexaData` holds ~430+ MB including training checkpoints and pre-consolidation backup DBs. Export only what production needs:

```powershell
C:\AgriNexaData\venv\Scripts\python.exe app\scripts\export_deploy_bundle.py --src C:\AgriNexaData --out C:\AgriNexaDeployData --target-dir /data
```

This creates a clean SQLite snapshot, rewrites Windows `model_versions.run_dir` paths to `/data/...`, and copies `media/`, `crops/`, and active inference files (`best.pt` + Ridge JSON artifacts).

---

## Step 2: Run with Docker / Docker Compose

### Option A — SQLite Persistent Volume (Pre-loaded Estate 1 Data)
```bash
AGRINEXA_HOST_DATA=C:/AgriNexaDeployData docker compose up --build -d
```
Verify: `curl http://127.0.0.1:8600/api/health` -> `{"status":"ok","model_loaded":true,...}`.

### Option B — With PostgreSQL Container
```bash
AGRINEXA_HOST_DATA=C:/AgriNexaDeployData \
AGRINEXA_DB_URL=postgresql+psycopg://agrinexa:agrinexa@db:5432/agrinexa \
docker compose --profile postgres up --build -d
```

---

## Step 3: Cloud PaaS Blueprints Included

- **Render:** Connect `raagul-vc/Agrinexa` to Render using [`render.yaml`](../render.yaml), attach the `1 GB` `/data` disk, and upload/sync your `C:\AgriNexaDeployData` contents to `/data`.
- **Railway:** Connect `raagul-vc/Agrinexa` using [`railway.toml`](../railway.toml), mount a persistent volume at `/data`, set `AGRINEXA_DATA_DIR=/data` and `AGRINEXA_F1_MODEL_RUN=/data/runs/feature1/frcnn_mbv3_v4`.
- **Commercial Open-Meteo Weather:** Set `AGRINEXA_OPENMETEO_API_KEY` if deploying for commercial production use (the free Open-Meteo tier is non-commercial).
