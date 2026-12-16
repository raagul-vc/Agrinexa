# AgriNexa – Progress Log

## 2026-11-30 – Feature 1 (Pollination Intelligence)

### Done
- Phase 1 dataset audit: `docs/phase1_dataset_audit.md` (D1 license CC BY 4.0 user-checked; T1 = real
  estate data prepared by user; leakage verified by decoding all 440 videos).
- Phase 2 feasibility: `docs/phase2_pollination_feasibility.md` (only flower detection + counting feasible now).
- Phase 3 design: `docs/phase3_mvp_design.md` (torchvision Faster R-CNN chosen by default for licence safety).
- Phase 4 model: `docs/phase4_model_report.md`. Run `C:\AgriNexaData\runs\feature1\frcnn_mbv3_v4\best.pt`.
  Test: box AP50 0.544 (CI 0.37–0.74), image F1 0.68, tree count MAE 0.54 (baseline 0.74). Prototype only.
- Environment: `C:\AgriNexaData\venv` (Python 3.13, torch 2.14.1+cu130, torchvision, opencv-headless).

## 2026-12-01 – Feature 1 app (Phases 5–7)
- Agronomist review kit: `docs/agronomist_review_kit/` (answer key in `reports/review_kit/`).
- App: backend `app/backend/agrinexa`, frontend `app/frontend`, CLI `app/scripts/manage.py`. Report: `docs/phase5_app_report.md`.
- Tests: 22 unit/API pass; E2E 16/16 with real model (app counts == offline counts).
- GPU access dropped briefly, then recovered: GPU photo 0.1 s, video 8–16 s (E2E 16/16 again).
- Added field census module (inflorescence tags, visits with weevil counts, bunch analysis / fruit-set) + tests (27 pass).
- Browser check with Playwright + Edge: 18 page views desktop/phone, 0 errors after 4 UI fixes.
- Weather context added (user approved sending estate coordinates to Open-Meteo): 7-day rain/temp/humidity on
  observation and tag pages, cached; 29 tests pass; live check OK; browser check 20/20.
- UI rebuilt after user feedback ("not a proper UI"): React + TypeScript platform shell for all 5 modules,
  dashboards, redesigned pages; browser check 24/24, 30 backend tests pass. Old vanilla UI removed.
- Second redesign (user chose "Map / field first"): "Field paper" visual language (warm sand, Fraunces serif,
  top navigation, no sidebar). Home = schematic estate block map with layers (inflorescences/capture, captures,
  review, weevils, fruit set; locked Yield layer for Module 2), block side panel, period filter. New endpoint
  /api/feature1/block-summary (blocks without data return nulls, not zeros). Blocks are a schematic grid until
  block boundaries (GIS) are supplied. 31 backend tests, browser check 27/27.
- Third UI revision (user: v1 was good, but no sidebar and different colours, no dark): v1 pages kept, white top
  navigation, "Ocean blue" light-only theme, block map as a tab.
- Feature 1 completion: first-run admin setup screen, start.bat / backup.bat, tools/backup.py, requirements.txt,
  app/.env.example, "Get started" checklist, USER_GUIDE.md, FEATURE1_COMPLETION_REPORT.md.
  Final tests: 32 backend, 16 E2E (real model), 29 browser – all pass.
- Real database not created yet: on first `start.bat` the app asks to create the administrator.
- Remaining user inputs: agronomist review, real estate names/blocks/coordinates, local photos, create real admin user.
- Licence notes: free Open-Meteo API is non-commercial (paid key for commercial); detector is torchvision (BSD).
- Real database not created yet - user must create their admin user (see report §5).

### Agreed plan for next session (2026-11-30, now done) (proposed, user to confirm "OK, start pannu")
1. Agronomist review kit (instructions + sample sheets + CSV form) – Flower vs Abnormal, male/female.
2. Phase 5 app (minimal common AgriNexa foundation): upload photo/video, detect (labelled "prototype"),
   save with estate/block/palm/date, history, expert review screen to collect labels + estate photos.
3. Retrain when expert labels / local photos arrive.

### Open questions for the user
- Detector licence: torchvision (current) vs Ultralytics YOLO (AGPL / paid).
- Agronomist availability; who will take estate photos.

## 2026-12-02 / 2026-12-03 – Module 2 (Self-Learning Intelligence)
- Data & leakage audit: `docs/module2_data_audit.md` (`tools/audit/m2_audit.py`, `tools/audit/m2_phc_audit.py`). Separated genuine commercial datasets (**T1 Division A** `6,552` block-months, **PHC Yaligimba** `66` cohorts `2021–2023`, **PHC Lokutu** `939` fertilizer records / `40` IITA leaf / `65` soil labs) from synthetic toy CSVs (`Yield_50rows.csv`, `Tenera_Csv.csv`, etc.).
- Corrected Beaufils DRIS calculator (`ml/feature2/dris.py`) fixing an inverted `P/Mg` vs `Mg/P` norm in the source reference sheet.
- Monthly causal forecasting (`ml/feature2/train_eval.py`, `train <= 2022`, `val = 2023`, `test = 2024`): Ridge (`alpha=10`) reached **Test MAE `0.2689` t/Ha/mo** (`R² 0.4313`), beating persistence baselines and MLP.
- Annual PHC Yaligimba fertilizer-yield forecasting (`ml/feature2/train_phc.py`, `2021->2022` train, `2022->2023` test): Ridge reached **Test MAE `2.6214` t/Ha/yr** (`R² 0.6546`), with a positive fertilizer coefficient. Correction (2026-12-04): its water-deficit coefficient (standardised −0.11 on deficits stored as negative mm) means a *larger* deficit raises the forecast, which is counter-agronomic; Module 3 shows this as a model caveat.
- Backend & UI (`models_f2.py`, `feature2_service.py`, `routers/feature2.py`, `LearningDashboard.tsx`): SQLite schema (`m2_block_yields`, `m2_cohort_annual`, `m2_leaf_samples`, `m2_soil_samples`, `m2_treatments`, `m2_feedback`, `m2_weather_monthly`), one-click T1/Yaligimba/Lokutu imports, custom CSV upload, pending feedback outcome verification (`PATCH /api/feature2/feedback/{id}`), and admin-gated candidate model retraining.
- Tests & UI verification: **45 backend tests**, clean `tsc --noEmit && vite build`, and live Edge Playwright checks (`0` console/page/HTTP 500 errors).

## 2026-12-04 – Module 3 (Scenario Simulator)
- Backend & Persistence (`models_f3.py`, `feature3_service.py`, `routers/feature3.py`): counterfactual simulation built directly on Module 2's loaded monthly and annual Ridge artifacts (`ridge_model.json`, `ridge_annual_model.json`) without training new models or fabricating financial assumptions; server-recomputed `m3_scenarios` CRUD + area-weighted estate rollups.
- Scientific Guardrails: cleanly separates trained ML forecast (`model_t_ha`) from post-model operational harvest round recovery (`harvest_adjusted_t_ha`), computes standardized Ridge driver attributions (`climate`, `nutrition`, `interaction`, `carryover`, `harvest_recovery`), flags out-of-distribution (OOD) inputs outside observed estate history, and surfaces sign caveats where learned climate weights oppose agronomic expectation.
- Frontend (`SimulatorDashboard.tsx`, `Shell.tsx`, `main.tsx`): live debounced what-if sliders & 4 domain presets, monthly/annual mode adaptation, inline SVG baseline-vs-scenario trajectory chart with residual uncertainty bands, driver attribution bars, estate block sensitivity table, side-by-side saved scenario compare & CSV export.
- Tests & UI verification: **54 passed** (`pytest tests -q`, including 6 new tests in `tests/test_feature3.py` on isolated tmp_path DBs with fixture Ridge artifacts), clean `tsc --noEmit && vite build`, and headless Edge Playwright run on `/simulator` (scratch copy of the real DB, `AGRINEXA_DATA_DIR=C:\AgriNexaData`) across Division A (monthly) and PHC Yaligimba (annual): presets, block switch, save / compare / delete, empty-estate prompt; `0` console / page errors, `0` HTTP 5xx, `0` API 4xx.
- Known limitation: the real PHC annual model learned that a larger water deficit raises next-year yield (opposite to agronomy); the simulator shows it as-is with a visible caveat rather than altering it.

## 2026-12-05 – Module 4 (Inspection Agent)
- Backend (`models_f4.py`, `feature4_service.py`, `routers/feature4.py`): `m4_reports` (worker field reports, optional JPG/PNG photo) and `m4_tasks` (inspection lifecycle open → in_progress → completed → verified, with reopen and cancel). Priority is a **rule-based triage, not a trained model**: points for evidence already in the database: open field reports (M4), DRIS leaf "low" (M2), yield >10 % below age peers (M2), measured fruit set <65 % (M1 census), and treatments 60–365 days old with no verified outcome (M2). Weights, bands, the follow-up window, a post-inspection cool-down and default due days are agronomist-editable and audited (`app_settings.m4_priority_rules`).
- Controls: only agronomist / admin raise, cancel, verify or dismiss; only the assignee (or a manager) starts or completes; **the person who completed an inspection cannot verify it**; one active inspection per block; no future report dates, no past due dates; image uploads are decoded and size-limited; every write goes to `audit_log`. The evidence that raised a task is a server-side snapshot.
- Connections: findings link to Module 2 (log a treatment), Module 1 (field census) and Module 3 (test the yield impact); Home shows the 1 → 2 → 3 → 4 flow with real counts. Hit rate (share of verified inspections that confirmed an issue, per evidence type) is measured from the database; fewer than 10 verified inspections is flagged as too few to judge.
- Real-data check (scratch copy of the live DB): Estate 1: 5 medium / 35 low / 2 no-evidence blocks; Estate 2: 12 low (below age peer); Estate 3: 40 low (2023 leaf labs); Demo Estate: none. Each priority call takes 0.03–0.2 s.
- Tests & UI verification: **64 passed** (6 new in `tests/test_feature4.py`, tmp_path DBs only), clean `tsc --noEmit && vite build`, headless Edge audit of 13 routes (including 4 Inspection tabs) × 4 estates × desktop / mobile plus Learning sub-tabs: **128 pages, 0 issues**.
- Limits: the weights are defaults, not validated; leaf labs in Estate 1 are 4–5 years old (the evidence text says so); report photos are stored for people to review and are **not** analysed by any model.

## 2026-12-07 – Module 5 (Plantation Network)
- Backend (`models_f5.py`, `feature5_service.py`, `routers/feature5.py`): `m5_edge_nodes` and `m5_fed_rounds`.
  - **Cross-estate matrix**: per-estate M1–M5 counts; real and demo/test estates listed apart (demo never enters real totals or pools); yields grouped by unit (`t/Ha/mo` vs `t/Ha/yr`), never on one scale; DRIS alignment from the latest leaf lab per block (share of blocks where each of N/P/K/Ca/Mg is most limiting, and share rated "low"); treatment focus mix; pooling readiness with the reason ("annual schema — cannot mix with monthly weights", "demo data excluded", "no monthly yield records").
  - **FedRidge**: each estate builds its causal Module 2 rows from its own data (own age-peer medians, weather, leaf labs; newest 20 % of its months held out) and sends only aggregates: count and feature sums, then X<sup>T</sup>X and X<sup>T</sup>y centred on the shared mean, then held-out error sums. The coordinator solves Ridge on the sums. Every round also fits the centralised pooled Ridge and reports the max weight difference. Promoting (admin only) writes `runs/feature5/<round>/` and registers a **candidate** Module 2 model, never activated automatically.
  - **Edge**: packages read from disk (detector `best.pt` 72.49 MB; monthly Ridge 3.2 KB; annual Ridge 1.1 KB, with SHA-256 and parameter counts), tier support stated (detector needs PyTorch: Jetson / gateway only; no ONNX / TFLite export in this build), downloadable JSON manifests with checksum, coefficients or thresholds and the offline sync contract, a NumPy CPU benchmark labelled "this server, not an edge device", and a node registry (register, assign with checksum + tier + schema checks, heartbeat with reported values only, delete). A node with no heartbeat shows "No heartbeat recorded".
- Controls: node registration / assignment / benchmark / FedRidge preview need agronomist or admin; promote and node delete need admin; heartbeats any role; every write is audited.
- Real-data check (scratch DB copy): only Estate 1 has the monthly schema, so FedRidge runs as a transparent single-estate baseline (2,904 train rows, max weight difference vs pooled fit 1.5e-13, held-out MAE 0.3205 t/Ha/mo on its newest 20 % of months: a different split from Module 2's 2024 test, so not comparable to 0.2689). Estate 2 and 3 and the Demo Estate are rejected with their reasons.
- Fixed in passing: `download()` failed for JSON files ("n.blob is not a function") because the API client parsed JSON bodies; added a `raw` option.
- Tests & UI verification: **68 passed** (4 new in `tests/test_feature5.py`, tmp_path DBs and fixture artifacts only; FedRidge vs pooled Ridge weights within 1e-9 for two synthetic monthly estates), clean `tsc --noEmit && vite build`, headless Edge audit of 16 routes (incl. 3 Network tabs) × 4 estates × desktop / mobile plus Learning sub-tabs: **152 pages, 0 issues**; interactive `/network` run (preview round, benchmark, register / assign / heartbeat node, manifest download) on desktop and mobile: 0 console / page / HTTP errors.
- Limits: a true cross-estate federated gain cannot be shown until a second monthly real estate exists; no on-device latency has been measured; the detector cannot run on Raspberry Pi or Android in this build.

## 2026-12-07 – 2-estate consolidation, cross-module flow, executive dossier
- **Live DB consolidated to Estate 1 + Estate 2** (`app/scripts/consolidate_two_estates.py`, one transaction, idempotent, timestamped backup `C:\AgriNexaData\agrinexa.backup-20261207-112130-pre-2estate.db`). The 12 Demo Estate captures (D1 media analysed by `best.pt`) and their 12 palms / 9 tags / 15 visits / 4 bunch analyses moved to Estate 1 B001–B004, keeping `data_class = demo` and a provenance prefix in their notes; Demo Estate weather cache (21 days) deleted; Demo Estate and Estate 3 (PHC Lokutu, no yield data: 234 blocks, 937 fertiliser, 40 leaf, 65 soil) removed. Estate 3 can still be re-imported via the API; the UI button was removed and *Import Estate 2* shows only when Estate 2 is missing.
- Counts after: **Estate 1** 42 blocks, 6,552 yield block-months, 156 weather months, 294 leaf, 8 soil, 12 sample captures, 12 palms, 9 tags; **Estate 2** 66 cohorts, 198 cohort-years, 137 fertiliser logs.
- Retraining now also requires the **observation's own** data class to be eligible, so sample captures inside a real estate are never used for training.
- Cross-module deep links (`useDeepLinkBlock`: switches to the block's estate, ignores unknown ids): M2 block window → *Simulate in M3* / *Flag for Inspection (M4)*; M4 verified + confirmed finding → *Log Treatment (M2)* (form pre-filled) / *Test Yield Impact (M3)*; M4 queue highlights and expands the flagged block.
- M4 *Report an issue*: browser-native **Dictate** button (Web Speech API, no library), disabled with a tooltip when unsupported.
- **Executive estate dossier** (`/report`, `GET /api/report/executive`, read-only): M1–M5 summary per estate from the module services, print CSS, JSON export; linked from Home and each Network matrix row.
- Tests & verification: **73 passed** (5 new: executive report, retrain exclusion of sample observations, consolidation script on a tmp DB; all tmp_path), clean `tsc --noEmit && vite build`; headless Edge audit on a scratch DB copy: **108 page views** (24 routes + 3 Module 2 tabs × 2 estates × desktop / mobile), 16/16 deep links pre-select the block, header selector shows exactly Estate 1 / Estate 2 and is hidden on global pages, **0** console / page / HTTP ≥400 errors, 0 NaN / empty charts, 0 horizontal overflow; RBAC + flow script **44/44** (M1 review / retrain, M2 retrain / activate / leaf labs, M3 scenario delete rights, M4 two-person verify, M5 node / FedRidge rights, dossier for all roles, M4 → M2 / M3 and M2 → M3 / M4 clicks, JSON export).
- **1-Estate Final Live DB (`app/scripts/consolidate_one_estate.py` & `app/scripts/seed_d1_test_captures.py`):** Backed up DB (`agrinexa.backup-20261207-174436-pre-1estate.db`) and removed Estate 2 (`198` cohort-years, `137` treatments, `66` blocks) so the live app focuses cleanly on **Estate 1**; removed the persistent *Import Estate 2* header button from `LearningDashboard.tsx`. Added `36` held-out D1 test photos/videos analysed via GPU `best.pt` (`48` total M1 sample captures across 16 blocks, `data_class="demo"`, excluded from retraining).
- **Verified (after final changes):** `tsc --noEmit && vite build` (`0` errors), headless Edge audit across **16 routes** (`/`, M1–M5, `/report`, `/settings`) on scratch DB copy (`0` console/page errors, `0` HTTP >=400 errors).

## 2026-12-08 – Production Deployment & Cloud Portability Kit
- **Cross-OS Model Resolution & Config (`config.py`, `feature2_service.py`, `feature3_service.py`, `feature5_service.py`):** Added `resolve_run_dir` fallback so Windows `model_versions.run_dir` entries seamlessly resolve under Linux `/data/runs/...`, and made `AGRINEXA_LOAD_MODEL` configurable via env var (`0` for low-RAM previews, `1` default).
- **Container & PaaS Blueprints (`Dockerfile`, `docker-compose.yml`, `.dockerignore`, `requirements-prod.txt`, `render.yaml`, `railway.toml`):** Multi-stage Node 20 frontend build + Python 3.13 slim CPU PyTorch runtime with `/api/health` check, persistent `/data` volume, and optional PostgreSQL Compose profile (`--profile postgres`).
- **Slim Runtime Bundle Exporter (`app/scripts/export_deploy_bundle.py`, `docs/DEPLOYMENT.md`):** Tested live export from `C:\AgriNexaData` to `C:\AgriNexaDeployData` (`146.26 MB`, rewriting 2 `model_versions.run_dir` paths to `/data/...`); **`pytest tests -q`: 73 passed**, `tsc --noEmit && vite build`: `0` errors (`2.96s`).
- **Render Free Tier Mode (`Dockerfile.render`, `render.yaml`, `app/scripts/docker_entrypoint.py`):** Configured Render `plan: free` without persistent disk/PyTorch (`AGRINEXA_LOAD_MODEL=0`, optional startup tarball fetch via `AGRINEXA_DATA_BUNDLE_URL`); verified `--lite --tar` (`72.38 MB` `lite.tar.gz`) and tested all M1–M5 & Executive Dossier APIs under `AGRINEXA_LOAD_MODEL=0` (`200 OK`); re-verified `pytest tests -q` (**73 passed**) and `npm run build` (`2.72s`).
- **Beta Male / Female Sex Classifier (`0da9f03`, `71822c0`, `ml/feature1/train_sex.py`, `SexCheck.tsx`, `inference.py`):** Trained 4-class Stage-2 MobileNetV3-Large classifier (`sex_classifier_v2`: `female`, `male`, `male_dead`, `other`) strictly on Roboflow `Sawit Deteksi 2` + `hunch` (`93.18%` test accuracy, macro F1 `0.924` on `n=689`); integrated `/api/feature1/sex-model`, `/detections/{id}/sex`, `/sex-classify`, and Beta UI chips (`Capture` + `ObservationDetail`), keeping agronomist review as the authoritative record.
- **Module 3 Guardrail (`03613c5`):** Capped `harvest_recovery_pct` strictly at `80–100%` across Pydantic schema, validation, React slider, and tests.

## 2026-12-09 – Sex-Ratio Analytics, UI Cleanup & Final Verification
- **Male/Female Sex Ratio & Assisted Pollination Focus (`feature1.py`, `conditions.py`, `reports.py`, `feature2_service.py`, `feature4_service.py`):** Added computed `sex_ratio_female_pct` across Module 1 dashboard, block map, conditions, CSV export, Module 2 context, and Executive Dossier; added assisted-pollination inspection guidance on Module 4 `low_fruit_set` flags when male pollen tags are scarce; removed manual weevil inputs/clutter from active UI views (`Dashboard`, `EstateMap`, `TagDetail`, `Conditions`, `Report`, `LearningDashboard`, `ExecutiveReport`, `Home`, `Login`) while preserving database and API compatibility.

## 2026-12-09 – 4-module flow, four portals, detector v5
- **4-module flow:** M1 Field Vision (persisted Stage-2 female/male per detection, whole-photo fallback ≥ 0.70, `POST /api/feature1/ingest/camera` for camera / Meta glasses) → M2 per-block deficits (`GET /api/feature2/deficits`) → M3 block solutions (`GET /api/feature3/solutions`: assisted pollination, moisture + MOP, capture, N/P/K/Mg/B fertiliser, yield-gap) → M4 assign-to-worker, worker field record, second-person verification logged to M2 treatments. Module 5 hidden behind a flag.
- **Four roles / portals:** Admin, Manager (assigns, rules, verifies), Agronomist (M1 expert review, DRIS labs, thresholds, verifies), Worker (tasks, captures, census, field record). Legacy `field` users read as Worker. Inspections can only be assigned to workers. The login page enforces the chosen portal (403 on mismatch, audited).
- **UI cleanup:** AI-models settings page, Module 1 7-day weather and the review queue removed from the UI (API endpoints unchanged).
- **Detector v5** (`ml/feature1/build_flower_det_v5.py`, `train.py --init`, `eval_domains.py`): D1 + Roboflow close-up boxes, D1 test split unchanged. D1 AP50 0.544 → 0.557, D1 video MAE 0.54 → 0.44 (±1: 89 % → 95 %), close-up AP50 0.073 → 0.665. Activated with `manage.py activate-model` (v4 retired, kept for rollback); `config.py`, Docker and Render defaults point to v5.
- Verified: `pytest tests -q` 84 passed; `npm run build` clean; Playwright role / login / Module 1 checks on a scratch DB copy.

## 2026-12-10 – Mandatory IDs, Role Inboxes, 42-Block M1 Coverage & Full Bundle
- **Module 1 Mandatory IDs & Batch Auto-Route (`Capture.tsx`, `feature1.py`):** Enforced non-empty `palm_tag` (and `device_id` for camera/Meta-glasses ingest, returning `422` when missing), confirmed automatic observation persistence after background inference, and added multi-file/ZIP batch auto-routing (`POST /api/feature1/ingest/batch`).
- **Role-Focused Landing Views & Ask Agronomist (`main.tsx`, `Shell.tsx`, `expert/`, `feature3.py`):** Dedicated `/expert` Agronomist inbox (M1 review captures, M2 DRIS/soil alerts, M3 Ask Agronomist questions, M4 pending verifications) and Manager priority landing, while keeping full modules in the header menu. Added M3 consultation persistence (`m3_consultations`).
- **42-Block M1 Coverage & M2 Exports:** Populated held-out sample M1 captures across all 42 Estate 1 blocks (`206` observations, `seed_m1_coverage.py`) using live `v5` + `v2` models, hid `"Demo data"` UI badges, and added M2 all-blocks / per-block CSV exports.
- **Full AI Deployment Packaging (`Dockerfile`, `export_deploy_bundle.py`, `README.md`):** Added `sex_classifier_v2` weights + `docker_entrypoint.py` + writable `/data` to full Docker packaging (`100` tests passing).

## 2026-12-15 – Issue-Adjusted Yield Prediction Module
- **Yield Prediction (`yield_prediction_service.py`, `routers/yield_prediction.py`, `YieldDashboard.tsx`, `tests/test_yield_prediction.py`):** Added `/yield` combining M2 Ridge baseline (`feature2_service`), Ridge counterfactual + documented M2 weights, and bounded rule-based M1 pollination adjustments to report baseline vs untreated predicted vs post-M3 recovery yield (`t/Ha/mo` and `t/Ha/yr`), interactive recovery simulator (`/api/yield/simulate`), and CSV export; fixed table alignment (`table.t`, right-aligned tabular numbers).

## 2026-12-16 – Full Module Verification & Plantation Reference Guide
- **End-to-End Verification:** Verified Render live deployment (`https://agrinexa-apz2.onrender.com`, `/api/health` returning `yield: true`, `m1..m4: true`), local Estate 1 real-DB smoke checks across all 42 blocks (M1–M4 + Yield Prediction), frontend `tsc --noEmit && vite build` (`5.15s`), and full backend suite (**`104 passed`**).
- **Plantation Playbook (`docs/PLANTATION_GUIDE.md`):** Documented oil palm lifecycle, Frond #17 DRIS sampling, flowering/weevil biological lag, nutrient/climate rules, harvest KPIs (`FFB`, `OER`), and direct AgriNexa module mapping.


