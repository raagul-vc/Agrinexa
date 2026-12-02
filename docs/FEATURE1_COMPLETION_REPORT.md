# AgriNexa – Feature 1: Pollination Intelligence – Completion Report

Date: 2026-12-01 · Status: **complete as a working prototype; field validation pending**

## 1. Summary
Feature 1 detects and counts oil palm inflorescences from field photos and videos, records the field census
(weevil counts, measured fruit-set) and shows weather context, block by block, in one web application with
roles, expert review and audit trail. Every number shown is either detected by an evaluated model or measured
in the field; fruit-set **prediction** is deliberately disabled until real labelled outcomes exist.

## 2. Delivered (by phase)
| Phase | Deliverable | Evidence |
|---|---|---|
| 1 Data audit | 5 image datasets + videos + tabular data audited; licence (D1 CC BY 4.0) and origin confirmed; leakage verified by decoding 400,500 frames | `docs/phase1_dataset_audit.md` |
| 2 Feasibility | What the data can / cannot support for pollination | `docs/phase2_pollination_feasibility.md` |
| 3 Design | Model, evaluation and data plan | `docs/phase3_mvp_design.md` |
| 4 Model | Flower detector (Faster R-CNN MobileNetV3, BSD licence) on a leakage-free tree-level split; video counting with tracker | `docs/phase4_model_report.md` |
| 5–6 Application | FastAPI backend + React/TypeScript web app: capture, results, expert review, field census, block map, dashboard, weather, estates/blocks/users, exports, first-run setup, one-click start, backup | `docs/phase5_app_report.md`, `docs/USER_GUIDE.md` |
| 7 Testing | see §4 | `reports/phase4/`, `reports/phase5/` |

## 2b. Added 2026-12-02 (user-requested completion items)
| Item | What it does | Where |
|---|---|---|
| Self-learning loop | Expert-verified photos → local training set (strict rules) → retraining job → **candidate** model evaluated on the fixed D1 test set **and** the estate's own held-out palms → admin compares and activates; rollback = activate an older version. Never automatic. | `app/backend/agrinexa/retrain.py`, `routers/models_api.py`, `ml/feature1/retrain_pipeline.py`, Settings → AI models |
| Pollination conditions | Per block: weevils per male spikelet, male inflorescences at anthesis, measured fruit set, rain 7 days, each vs the estate median; OK/Watch/Risk only from agronomist-set thresholds (no validated published thresholds exist – verified by literature search) | `routers/conditions.py`, Conditions tab |
| Reports | Printable A4 estate report (browser PDF) + Excel-ready CSV for blocks and captures | `routers/reports.py`, Reports tab |
| Accuracy experiments | See §3b | `ml/feature1/train.py` (`--classes`, `--aug`) |

## 3. Measured model performance (test set: 57 unseen trees, evaluated once)
| Metric | Value | 95 % CI |
|---|---|---|
| Photo: inflorescence present (F1) | 0.68 | 0.56 – 0.77 |
| Box F1 / AP50 | 0.57 / 0.54 | AP50 0.37 – 0.74 |
| Video count: exact / within ±1 | 61 % / 89 % | – |
| Video count MAE (baseline "always 0") | 0.54 (0.74) | 0.33 – 0.81 |
| Speed (RTX 3050) | photo 0.1 s · 30–40 s video 8–16 s | CPU: 0.7 s / 2–4.5 min |

Main error source: the public dataset's "Flower" vs "Abnormal" labels overlap (74 % of false positives) →
agronomist review kit prepared (`docs/agronomist_review_kit/`).

## 3b. Accuracy experiments (2026-12-02, same 57-tree split)
| Run | Setup | Val AP50 | Test AP50 | Test Box F1 | Test Photo F1 | Video MAE / Exact |
|---|---|---|---|---|---|---|
| `frcnn_mbv3_v4` (live) | 2-class (`Flower`), basic aug | `0.826` | `0.544` | `0.573` | `0.678` | **`0.544`** / **`61.4 %`** |
| `e1_flower_strong` | 2-class (`Flower`), strong aug (`10` ep) | `0.807` | – | – | – | – |
| `e2_all_basic` | 5-class (`all`), basic aug (`10` ep) | **`0.832`** | **`0.618`** | **`0.608`** | **`0.736`** | `0.632` / `56.1 %` |

5-class training (`e2_all_basic`) improved unseen photo/box detection (`AP50 +0.074`, `Photo F1 +0.058`, `Box Recall 0.575 → 0.693`), while slightly raising video count MAE (`+0.088`) from higher recall (`0.923` tree-presence recall, mean signed error `+0.46`).

## 4. Test results (final run 2026-12-01 / 2026-12-02)
| Suite | Result |
|---|---|
| Backend unit + API tests (`pytest tests`) – auth, roles, uploads incl. invalid files, video, review, census rules, conditions, reports, retraining, weather caching, block map, dashboard, thumbnails, first-run setup | **37 / 37 pass** |
| End-to-end with the real model and server (`tools/e2e/run_e2e.py`) – app counts equal offline evaluated counts; security checks | **16 / 16 pass** |
| Browser check, desktop + phone (`tools/e2e/ui_check.py`, Edge) – all pages, map, census, conditions, reports, keyboard review, weather | **34 / 34 pass, 0 JS errors** |
| Frontend type check + build | pass |
| Backup tool (integrity check) | pass |
| First-run setup in browser (empty database) | pass |

## 5. Security and data handling
PBKDF2 password hashing, hashed session tokens, role checks on every write, audit log, uploads validated by
decoding, random storage names (no path traversal), first-run admin creation only while no user exists,
real/demo/test data labelled everywhere, no secrets in code (environment variables), weather sends only estate
coordinates (user-approved).

## 6. Known limitations
1. Model is prototype quality and trained on young Indonesian palms; not validated on local / tall palms.
2. No male/female, anthesis stage, pollinator or fruit-set **prediction** (no ground truth yet).
3. Block map is a schematic grid until block boundary files (KML/shapefile) are supplied.
4. Single computer deployment (SQLite, local files, one worker); no HTTPS – for use on this computer / trusted network.
5. Free Open-Meteo API is non-commercial; a paid key is needed for commercial use.
6. UI not yet used by real field staff.

## 7. To move from prototype to field-validated (needs the estate)
| # | Action | Owner |
|---|---|---|
| 1 | Agronomist completes the review kit (~40 min) | Estate / agronomist |
| 2 | Enter real estates, blocks, coordinates; create users | Admin |
| 3 | Capture 100–300 palms across blocks; expert-review the detections in the app | Field staff, agronomist |
| 4 | Run the field census (tags, weevil counts, bunch analysis) for at least one cycle | Field staff |
| 5 | Retrain with expert labels + local photos, re-evaluate, register new model version | AI team |
| 6 | When enough linked female records exist: build and validate the fruit-set model | AI team |
