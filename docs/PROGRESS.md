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
