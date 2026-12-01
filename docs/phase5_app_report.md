# Feature 1 – Phases 5–7: Application, Integration and Testing

Date: 2026-12-01 · Status: **prototype app working end-to-end; awaiting expert labels and local photos**

## 1. What was built

| Part | Where | Notes |
|---|---|---|
| Agronomist review kit | `docs/agronomist_review_kit/` (send this folder) | 80 numbered crops (40 Flower + 40 Abnormal, mixed, labels hidden), 7 sheets, `review_form.csv`, instructions. Answer key kept apart in `reports/review_kit/answer_key.csv`. Generator: `tools/review_kit/make_kit.py` |
| Backend API | `app/backend/agrinexa/` | FastAPI + SQLAlchemy (SQLite now, PostgreSQL-compatible). Shared context (users, estates, blocks, palms, media, model versions, audit log) + Feature 1 tables. |
| Inference service | `agrinexa/inference.py`, `worker.py` | Loads the Phase 4 model; thresholds and tracker settings read from the run's validation-chosen files (nothing hard-coded). Background worker so uploads never block. |
| **Estate map (home, 2nd redesign 2026-12-01)** | `app/web/src/pages/EstateMap.tsx`, `GET /api/feature1/block-summary` | User chose a map-first design. Top navigation (no sidebar), "Field paper" palette, Fraunces headlines. Every block is a tile coloured on a single-hue sequential ramp by the chosen layer; blocks without data are hatched "No data" (never shown as zero). Side panel per block: counts, latest captures, review alert, actions that open Capture / Captures / Census pre-filtered to the block. **Layout is schematic, not to scale** (stated on screen) until block boundary files are provided. |
| Web app (**redesigned 2026-12-01**) | `app/web/` – React 18 + TypeScript + Vite, built to `app/web/dist`, served by the backend at `/` | Platform shell for all 5 modules: sidebar (Module 1 live, Modules 2–5 "Soon" with data prerequisites), global estate switcher, Overview (hero KPIs, module cards, weather, today's work), Pollination dashboard (KPIs, weekly trend, inflorescences by block, census, weather, recent captures), New capture (3-step with preview), Observations (search, filters, thumbnails, review progress), Observation detail, Field census + tag timeline + fruit-set ring, Expert review (one item at a time, keyboard 1–8 + Enter), Settings (Estates & blocks, Users, AI models – technical metrics moved here, behind "Technical details"). Light + dark mode, Inter font bundled (works offline), custom SVG charts (single validated hue, nice axis ticks, hover tooltips). `node_modules` lives outside OneDrive via a junction to `C:\AgriNexaData\web_node_modules`. Old basic UI (`app/frontend`) removed. |
| Admin CLI | `app/scripts/manage.py` | create-user (password from env var or hidden prompt), add-estate (`--demo` flag), add-block, list. |
| **Weather context** (added 2026-12-01, user approved sending estate coordinates to Open-Meteo) | `agrinexa/weather.py`, table `weather_daily`, `GET /api/weather/estates/{id}?end=&days=`, `PATCH /api/estates/{id}` | 7-day rain / temperature / humidity before each observation and census visit, cached per estate-day. Archive (reanalysis) for days older than 6 days, forecast-model data for recent days (labelled, upgraded to archive later). Variable names verified with a live call. Shown with the note "gridded, not a rain gauge" + CC BY 4.0 attribution. Off switch `AGRINEXA_WEATHER=0`; **free Open-Meteo API is non-commercial** – set `AGRINEXA_OPENMETEO_API_KEY` (paid plan) for commercial use. Weather is context only; it is not used in any prediction. |
| **Field census** (added 2026-12-01) | `agrinexa/models_census.py`, `routers/census.py`, UI page "Field census" | Records the ground truth that pollination / fruit-set work needs: tagged inflorescence (male/female) → visits (stage; weevils counted / spikelets sampled, male only) → bunch analysis at harvest (female only: fertile, parthenocarpic, aborted fruits → measured fruit-set %). Block summary shows measured means; fruit-set **prediction stays disabled** and the page says why. CSV export for future modelling. |

### Roles
| Role | Can |
|---|---|
| field | upload, view observations / summary / model |
| agronomist | review detections and observations, view everything |
| admin | everything + estates, blocks, users, reprocess, CSV export of expert reviews |

### Data rules enforced in code
* Every estate and observation carries `data_class` = real / demo / test; shown as a badge in the UI.
* Uploads are validated by **decoding** the file (not by extension only), size-limited (200 MB), videos ≤ 180 s;
  rejected files are deleted. Stored under random names (path traversal impossible) with SHA-256.
* Each result stores the model version (name + checkpoint SHA-256), so results stay traceable after retraining.
* Reprocessing an observation that already has expert reviews is refused (would discard expert work).
* Passwords: PBKDF2-SHA256 (240k iterations); session tokens stored only as SHA-256; audit log for logins,
  uploads, reviews, user/estate changes.
* Wording: results say "flowering structures detected", never pollination or fruit-set.

## 2. Tests

| Test | Result |
|---|---|
| Unit: metrics (6), tracker (6) | **12 / 12 pass** |
| API with fake detector + synthetic test images (`tests/test_api.py`): auth, roles, upload image/video, 4 invalid-file cases, context validation, review flow, export, summary, failure handling | **10 / 10 pass** (22 total with unit tests) |
| End-to-end, real server + real model + D1 **test-split** media (`tools/e2e/run_e2e.py`) | **16 / 16 pass** → `reports/phase5/e2e_results.json` |
| Census API (`tests/test_census.py`): full tag→visit→bunch flow, fruit-set calculation, male/female rules, date rules, roles, export | **5 / 5 pass** |
| Weather (`tests/test_weather.py`, fake fetcher – no network): missing coordinates, caching, archive vs forecast split, forecast→archive upgrade, future-date clipping, offline service, switch-off, roles | **2 / 2 pass** (29 total) |
| Live weather check (public D1 coordinates −2.21, 113.91, not an estate of yours) | 7 / 7 days returned, 81.1 mm rain, sources labelled correctly |
| Browser check of the React UI (`tools/e2e/ui_check.py`, Playwright + installed Edge, headless): 10 routes + observation detail × desktop 1440 px + phone 390 px; census tag + bunch analysis (fruit-set ring shows 90.0%), keyboard expert review, weather panel | **pass – 24 checks, 0 JS errors, 0 failed requests, no horizontal overflow** → `reports/phase5/ui/` (screenshots + `ui_check.json`) |
| Frontend type check + production build (`npm run build`) | pass (JS 81 KB gzip) |

Issues found during the redesign and fixed: thumbnails missing for observations analysed before thumbnails existed
(now generated on demand + test), uneven chart axis ticks, weather tiles wrapping in narrow columns, cramped KPI cards
on phones, a placeholder "Reviewed" column (replaced by real review counts from the API).

Problems found by the browser check and fixed: missing favicon (404), Model page wider than a phone screen (long
checksum), phone menu taking half the screen, table words split mid-word on phones.

E2E highlights:
* **App video counts equal the offline Phase 4 counts** for all 3 test videos (0, 0, 4) → the app reproduces the
  evaluated pipeline exactly. (Ground-truth names said 0, 1, 2 – the app inherits the model's measured errors.)
* Photos: 1 / 1 and 0 / 0 flowering structures on the two test frames.
* Security: no-token request 401, `../../../evil.jpg` stored safely as `evil.jpg` under a random name, fake JPEG rejected, unknown id 404.

## 3. Performance (measured)

| Input | GPU (RTX 3050) | CPU fallback |
|---|---|---|
| Photo (352×640) | **0.1 s** | 0.7 s |
| Video 23.5 s / 35.8 s / 42.4 s | **8.7 s / 15.6 s / 8.3 s** | 174 s / 271 s / 138 s |

E2E re-run on GPU: 16 / 16 pass (`reports/phase5/e2e_results_gpu.json`).
Note: for a short period on 2026-12-01 the GPU was not accessible (`nvidia-smi`: insufficient permissions); it
recovered without changes. The app falls back to CPU automatically (device shown on the Model page). Video stride and
tracker settings were **not** changed for speed, because the count accuracy was validated with them.

## 4. Known limitations
* Model quality is prototype level (test image F1 0.68, box F1 0.57; Phase 4 report).
* Not validated on local / tall palms. Flower vs Abnormal label definition pending expert review.
* No male/female, stage, pollinator or fruit-set output (no ground truth yet) – the review screen collects the labels needed.
* Single-machine deployment: SQLite, local file storage, one worker. PostgreSQL / object storage / Docker are for later.
* Weather is gridded reanalysis/model data for one point per estate, not block-level gauge data; estate rain gauges would be better.
* The UI passed an automated browser check, but has not yet been used by real field staff or agronomists.
* Fruit-set definition (fertile ÷ all fruits) and the census stages are first proposals – to confirm with the agronomist.

## 5. How to run
```
# one time: create the real database and first admin (password asked hidden)
C:/AgriNexaData/venv/Scripts/python.exe -I app/scripts/manage.py create-user <your-name> admin
C:/AgriNexaData/venv/Scripts/python.exe -I app/scripts/manage.py add-estate "<Estate name>" --region ... --country Malaysia
C:/AgriNexaData/venv/Scripts/python.exe -I app/scripts/manage.py add-block "<Estate name>" <BLOCK-CODE>

# start
C:/AgriNexaData/venv/Scripts/python.exe -I -m uvicorn --app-dir app/backend agrinexa.main:app --host 127.0.0.1 --port 8600
# open http://127.0.0.1:8600

# tests
C:/AgriNexaData/venv/Scripts/python.exe -I -m pytest tests -q -p no:cacheprovider

# frontend (after changing app/web/src): rebuild, then restart/refresh
cd app/web && npm install && npm run build      # dev mode with hot reload: npm run dev (proxies /api to :8600)
```
Data lives in `C:\AgriNexaData\` (`agrinexa.db`, `media\`, `crops\`). The e2e test database is separate (`C:\AgriNexaData\e2e\`).

## 6. Next steps
1. Send `docs/agronomist_review_kit/` to an agronomist; enter estate names/blocks; collect 100–300 local photos through the app.
2. Restore GPU access (see §3) for practical video processing times.
3. When labels arrive: rebuild the dataset with expert labels, retrain, re-evaluate on local photos, register as a new model version.
