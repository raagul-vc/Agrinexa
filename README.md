---
title: AgriNexa
emoji: 🌴
colorFrom: green
colorTo: emerald
sdk: docker
app_port: 8600
pinned: false
---

<div align="center">
  <img src="docs/assets/agrinexa-banner.svg" alt="AgriNexa — Tech Stack Circuit Hub" width="100%"/>
  <br/><br/>

  **AI-Powered Oil Palm Plantation Intelligence Platform**  
  *Live scope: **Modules 1–4** (Field Vision · Field Environment & Nutrition · Solutions & Impact Simulator · Inspection & Field Record) with four portals (Admin · Manager · Agronomist · Worker). Module 5 (Plantation Network) is behind the `AGRINEXA_ENABLE_MODULE_5` / `VITE_ENABLE_MODULE_5` flags.*
</div>

<p align="center">
  <img src="docs/assets/circuit-divider.svg" alt="" width="100%"/>
</p>

## System Circuit & Data Flow

```mermaid
flowchart LR
  A["📱 Field Capture<br/>Photo / 20–60s Video"] --> B["⚡ FastAPI Core<br/>Auth · Roles · Audit"]
  B --> C["🧠 Background Worker<br/>Faster R-CNN MobileNetV3<br/>+ IoU Video Tracker"]
  C --> D["🗄️ SQLite + Local Media<br/>Crops · Detections · Counts"]
  E["🌴 Field Census<br/>Tags · Weevil Counts<br/>Bunch Analysis"] --> D
  F["🌦️ Open-Meteo API<br/>7-Day Estate Weather"] --> B
  D --> G["🖥️ React + TS Web App<br/>Block Map · Dashboard<br/>Expert Review"]
  G -->|Verified Labels| H["🔁 Retrain Pipeline<br/>ml/feature1/"]
```

<p align="center">
  <img src="docs/assets/circuit-divider.svg" alt="" width="100%"/>
</p>

## Platform Modules

| # | Module | Status | Scope |
|---|---|---|---|
| **1** | **Pollination Intelligence** | **Live (Prototype)** | Inflorescence detection & counting (photo/video), field census (male/female tags, weevil counts, measured fruit-set), 7-day weather context, block map, expert review |
| **2** | **Self-Learning Intelligence** | **Live (Prototype)** | Block yield & age-peer analytics, causal next-month yield forecast, Beaufils DRIS leaf nutrient scoring, treatments & verified field feedback loop, candidate retraining |
| **3** | **Scenario Simulator** | **Live (Prototype)** | Counterfactual what-if yield modelling for rainfall / water deficit, fertiliser / DRIS balance, and harvest round recovery using Module 2 Ridge models, residual uncertainty bands, and OOD warnings |
| **4** | **Inspection Agent** | **Live (Prototype)** | Rule-based, evidence-ranked block inspection queue from worker field reports (with photos) plus Module 1 fruit set and Module 2 leaf / yield / treatment signals; assigned inspections, recorded findings, second-person verification, audited rules, measured hit rate |
| **5** | **Plantation Network** | **Live (Prototype)** | Cross-estate matrix (real vs demo kept apart, monthly vs annual units never mixed, DRIS nutrient alignment), exact federated Ridge (FedRidge) from per-estate sufficient statistics with a measured equivalence check, edge model packages (on-disk size + SHA-256), downloadable edge manifests, CPU benchmark of the Ridge packages, and edge-node registry with reported heartbeats |

### Estates

| Estate | Data | Modules |
|---|---|---|
| **Estate 1** (real) | 42 blocks, 6,552 block-months of yield (2012–2024), 156 weather months, 294 leaf + 8 soil labs; 12 **sample** D1 captures with census on B001–B004 (marked `demo`, never used for training) | M1–M5 (monthly Ridge) |
| **Estate 2** (real) | 66 cohorts, 198 cohort-years (2021–2023), 137 fertiliser logs | M2–M5 (annual Ridge) |

Details, provenance and the 2026-12-07 consolidation: [docs/DATASETS_AND_DEMO_GUIDE.md](docs/DATASETS_AND_DEMO_GUIDE.md).

### Cross-module flow

- **M2 → M3 / M4:** a block's window in Self-Learning has *Simulate in M3* (`/simulator?block_id=…`) and *Flag for Inspection (M4)* (`/inspection?block_id=…&tab=queue`).
- **M4 → M2 / M3:** a verified, confirmed inspection offers *Log Treatment (M2)* (`/learning?block_id=…&tab=treatments`, form pre-filled) and *Test Yield Impact (M3)*.
- **M4 field reports:** a browser-native *Dictate* button (Web Speech API, no extra library) appends spoken notes; it is disabled with a tooltip where the browser has no speech recognition.
- **Executive estate dossier** (`/report`, linked from Home and the Network matrix): one printable page per estate across M1–M5, with *Print / Save PDF* and *Export JSON summary*; data from `GET /api/report/executive`.

> Every number displayed in the platform is either **detected by an evaluated model** or **measured in the field**. Fruit-set *prediction* stays disabled until sufficient linked field outcomes exist.

<p align="center">
  <img src="docs/assets/circuit-divider.svg" alt="" width="100%"/>
</p>

## Interface Preview

<table>
  <tr>
    <td width="50%" align="center">
      <img src="reports/phase5/ui/desktop_overview.png" alt="Platform Overview"/><br/>
      <sub><b>Platform Overview</b> — Modules & live status</sub>
    </td>
    <td width="50%" align="center">
      <img src="reports/phase5/ui/desktop_pollination.png" alt="Pollination Dashboard"/><br/>
      <sub><b>Pollination Dashboard</b> — KPIs, weekly trend & census</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="reports/phase5/ui/desktop_map_selected.png" alt="Estate Block Map"/><br/>
      <sub><b>Schematic Block Map</b> — Layered metrics & hatched no-data blocks</sub>
    </td>
    <td width="50%" align="center">
      <img src="reports/phase5/ui/desktop_observation_detail.png" alt="Observation Detail"/><br/>
      <sub><b>Capture Detail</b> — Annotated detections, crops & 7-day weather</sub>
    </td>
  </tr>
</table>

<p align="center">
  <img src="docs/assets/circuit-divider.svg" alt="" width="100%"/>
</p>

## Measured Model Performance (Prototype)

Live detector **`frcnn_mbv3_v5`** (Faster R-CNN MobileNetV3-Large FPN, BSD-3), trained on D1 tree-video frames plus
Roboflow close-up flower boxes (Sawit Deteksi 2 v5 + hunch v1, CC BY 4.0). Each domain is scored on its own held-out
test split with a threshold chosen on validation only (`ml/feature1/evaluate.py`, `eval_domains.py`, `count_videos.py`):

| Metric | v4 (previous) | **v5 (live)** | Notes |
|---|---|---|---|
| **D1 tree videos: box AP50** | `0.544` | **`0.557`** | 57 unseen trees · AP50 95% CI `0.38 – 0.74` |
| **D1: box F1 / photo presence F1** | `0.57` / `0.68` | **`0.64` / `0.71`** | |
| **D1 video count MAE** | `0.54` | **`0.44`** | within ±1: `89%` → **`95%`** · baseline "always 0": `0.74` |
| **Close-up photos: box AP50** | `0.073` | **`0.665`** | 368 Roboflow test photos, 556 boxes |
| **Close-up: box F1 / photo presence F1** | `0.14` / `0.70` | **`0.64` / `0.90`** | |
| **Inference speed (RTX 3050)** | `0.1 s` photo · `8–16 s` video | same | CPU: `0.7 s` photo · `2–4.5 min` video |

Stage-2 **female / male / male-dead** classifier (`sex_classifier_v2`, MobileNetV3-Large): 93.2 % test accuracy, macro-F1 0.924,
96.5 % female-vs-male on held-out Roboflow photos; not yet validated on this estate's images.

*Primary error source:* `74%` of false positives overlap `"Abnormal"` labels in the public D1 dataset — see [docs/phase4_model_report.md](docs/phase4_model_report.md) and [docs/agronomist_review_kit/](docs/agronomist_review_kit/README.md).

<p align="center">
  <img src="docs/assets/circuit-divider.svg" alt="" width="100%"/>
</p>

## Quick Start (Windows)

Heavy data, Python environment, model weights, and SQLite database live outside OneDrive in `C:\AgriNexaData\`.

1. **One-click start:** Double-click `start.bat` (starts FastAPI + built React UI at `http://127.0.0.1:8600`).
2. **First run:** Browser opens the **Create the administrator** screen (10+ char password), followed by the **Get started** checklist.
3. **Backup:** Double-click `backup.bat` (saves DB + media to `C:\AgriNexaData\backups`, keeping the newest 10).

<details>
<summary><b>Manual Setup, Admin CLI & Tests</b></summary>

```powershell
# 1. Python environment (install PyTorch CUDA first — see requirements.txt)
python -m venv C:\AgriNexaData\venv
C:\AgriNexaData\venv\Scripts\pip install -r requirements.txt

# 2. Build React + TypeScript frontend
cd app\web
npm install
npm run build
cd ..\..

# 3. Run backend tests (FakeDetector, no GPU required)
C:\AgriNexaData\venv\Scripts\python.exe -I -m pytest tests -q

# 4. Admin CLI
C:\AgriNexaData\venv\Scripts\python.exe -I app\scripts\manage.py list
```

See [docs/USER_GUIDE.md](docs/USER_GUIDE.md) and [docs/phase5_app_report.md](docs/phase5_app_report.md) for full instructions.

</details>

## Repository Structure

```text
app/backend/agrinexa/   FastAPI backend (core, M1 pollination, M2 self-learning, M3 simulator, M4 inspection, M5 network, executive report)
app/web/                React 18 + TypeScript + Vite web application
app/scripts/manage.py   Admin CLI (users, estates, blocks)
app/scripts/export_deploy_bundle.py    Export slim ~146 MB portable runtime bundle (/data) for Docker/cloud
Dockerfile / docker-compose.yml / render.yaml / railway.toml   Container & cloud deployment configs
ml/feature1/            Leakage-free dataset prep, Faster R-CNN training, evaluation, video counting
ml/feature2/            Beaufils DRIS scoring, monthly & annual (PHC) causal Ridge yield forecasting
tools/                  Dataset audits, agronomist review kit generator, E2E & Playwright UI checks
tests/                  Unit & API tests (pytest, temporary databases only)
docs/                   Phase 1–5 reports, PROGRESS.md, USER_GUIDE.md, DATASETS_AND_DEMO_GUIDE.md, Module 2 audit
reports/                Measured outputs, confusion sheets, E2E & UI screenshots
```

## Documentation & Citations

- **Deployment:** [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) (slim `/data` bundle export, Docker Compose with SQLite/PostgreSQL, Render & Railway blueprints)
- **Reviewers / live demo:** [docs/DATASETS_AND_DEMO_GUIDE.md](docs/DATASETS_AND_DEMO_GUIDE.md) (estates, datasets, licences, metrics, demo script)
- **Start here:** [docs/PROGRESS.md](docs/PROGRESS.md) · [docs/FEATURE1_COMPLETION_REPORT.md](docs/FEATURE1_COMPLETION_REPORT.md) · [docs/USER_GUIDE.md](docs/USER_GUIDE.md)
- **Phase reports:** [Phase 1 Audit](docs/phase1_dataset_audit.md) · [Phase 2 Feasibility](docs/phase2_pollination_feasibility.md) · [Phase 3 Design](docs/phase3_mvp_design.md) · [Phase 4 Model](docs/phase4_model_report.md) · [Phase 5 App](docs/phase5_app_report.md)
- **Dataset citation (D1, CC BY 4.0):** `doi:10.1038/s41597-025-05227-x`, `doi:10.57760/SCIENCEDB.12647`, `doi:10.57760/SCIENCEDB.12657`
