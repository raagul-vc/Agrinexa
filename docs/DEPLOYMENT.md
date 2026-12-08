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

## Step 3: Render Free Tier (512 MB RAM, Zero Card) & Paid Cloud Blueprints

- **Render Free Tier (`plan: free` via [`render.yaml`](../render.yaml) + [`Dockerfile.render`](../Dockerfile.render)):**
  1. Generate your lightweight tarball (`72.38 MB`, omits PyTorch & `best.pt`):
     ```powershell
     C:\AgriNexaData\venv\Scripts\python.exe app\scripts\export_deploy_bundle.py --lite --tar --out C:\AgriNexaDeployData\lite
     ```
     *(Tip: pass `--no-videos` for an ultra-small ~9 MB bundle keeping all 41 photos + thumbnails.)*
  2. Upload `C:\AgriNexaDeployData\lite.tar.gz` to a private file host / unlisted pre-signed URL / Google Drive direct download link. *(Never commit `T1` data into a public repo.)*
  3. On [Render Dashboard](https://dashboard.render.com/) -> **New + -> Blueprint** (or **Web Service**) -> select `raagul-vc/Agrinexa`. Render picks up [`render.yaml`](../render.yaml) (`Dockerfile.render`, `AGRINEXA_LOAD_MODEL=0`).
  4. Paste the bundle URL into Render Environment Variable **`AGRINEXA_DATA_BUNDLE_URL`** (optional: without it, Render still boots to First-Run Setup so you can upload fresh CSVs).
  5. Open `<your-app>.onrender.com` — all 48 existing M1 captures, M2/M3/M4/M5 analytics, and `/report` Executive Dossier work under 512 MB RAM!
- **Render Paid / Railway / VPS (Full PyTorch Vision):** Switch `dockerfilePath` to `./Dockerfile`, set `AGRINEXA_LOAD_MODEL=1`, attach a `/data` volume (`>= 2 GB RAM`).
- **Commercial Open-Meteo Weather:** Set `AGRINEXA_OPENMETEO_API_KEY` if deploying for commercial production use (the free Open-Meteo tier is non-commercial).
