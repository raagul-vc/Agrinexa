# AgriNexa – Datasets & Live Demo Guide

For a technical / academic reviewer. Every number below is copied from an evaluation file, an audit
report in this repository, or a count from the live database (`C:\AgriNexaData\agrinexa.db`, checked
2026-12-07). Nothing here is estimated. Where something is unknown, it says so.

---

## 1. Estates in the app (2-estate setup since 2026-12-07)

The platform holds exactly two estates. Estate names are kept short in the app; where each estate's data
came from is recorded here, and the region is stored in the estate's `region` field.

| App name | Earlier name | Data class | Region (stored) | What it holds (live DB counts, 2026-12-07) | Used by |
|---|---|---|---|---|---|
| **Estate 1** | Division A Historical Estate | `real` | Central Kalimantan, Indonesia | 42 blocks (B001–B042), 6,552 block-months of yield (T1, 2012–2024), 156 weather months (W1), 294 leaf and 8 soil records; plus 12 Module 1 **sample** captures, 12 palms, 9 tagged inflorescences, 15 census visits and 4 bunch analyses on B001–B004 (see below) | Modules 1–5 (monthly) |
| **Estate 2** | PHC Yaligimba Estate | `real` | Tshopo (Yaligimba), DR Congo | 66 cohorts, 198 cohort-years of yield (2021–2023), 137 fertiliser logs | Modules 2–5 (annual) |

**Consolidation on 2026-12-07** (`app/scripts/consolidate_two_estates.py`, one transaction, idempotent;
backup `C:\AgriNexaData\agrinexa.backup-20261207-112130-pre-2estate.db`):

- The former **Demo Estate** captures are D1 images / videos analysed by the evaluated detector (`best.pt`).
  They and their census records were moved onto Estate 1 blocks B001–B004 (BLK-A1→B001, A2→B002, B1→B003,
  B2→B004). They keep `data_class = "demo"`, their notes start with *"[Sample D1 media analysed by best.pt;
  moved from Demo Estate - not an Estate 1 field capture]"* (census tags: *"[Sample census entry moved from
  Demo Estate]"*), they are **never used for retraining** (retraining now also checks the observation's own
  data class) and they are **never joined to the T1 yields**. The dossier and the Module 1 screens show the
  `demo` badge next to them.
- The Demo Estate's cached daily weather (21 days for the demo coordinates) was deleted.
- **Estate 3** (PHC Lokutu: 234 blocks, 937 fertiliser logs, 40 leaf and 65 soil labs, no yield data) was
  removed from the live database. Its source files are untouched, and it can be re-imported on purpose
  with `POST /api/feature2/import-phc-lokutu` (agronomist / admin); the app no longer offers a button for it.

The importers in `feature2_service.py` find an estate by its app name first, then by its earlier name, so
re-importing never creates a duplicate estate. The Module 2 page offers *Import Estate 2* only when Estate 2
is missing, and *Estate 1 (Monthly)* only when Estate 1 is missing.

---

## 2. Datasets

| Dataset | Module | Source / file | Size used | Coverage | Licence | Evaluation | Known limits |
|---|---|---|---|---|---|---|---|
| **D1** Oil Palm Fruits in Plantations (images + videos) | 1 | ScienceDB `10.57760/SCIENCEDB.12647` (images), `.12657` (videos); paper `10.1038/s41597-025-05227-x` | 379 videos (trees) rebuilt into 7,596 frames: train 265 / val 57 / test 57 trees, 0 trees shared between splits; 1,600 Flower boxes | Young palms (1–3 m), Central Kalimantan, 2023 smartphone video | CC BY 4.0 for 12647 (read on the ScienceDB page, 2026-11-30); 12657 assumed the same, **not separately checked** | Test (57 trees): box AP50 **0.544** (95 % CI 0.372–0.737), P / R / F1 **0.57 / 0.58 / 0.57** at score 0.75; tree flower-count MAE **0.54** (CI 0.33–0.81) vs 0.74 for an "always 0" baseline | "Flower" vs "Abnormal" label boundary unclear; no male / female label; errors cluster in 5 of 57 test trees; the counting gain over baseline is **not statistically established** |
| Sample captures and census (on Estate 1, B001–B004) | 1 | D1 media analysed in the app during development; census entered by hand | 12 captures, 9 tags, 15 visits, 4 bunch analyses | Nov–Dec 2026 | D1 licence (see above) / own data | Not an evaluation set | Sample data (`demo` class): never used for training, never matched to T1 trees |
| **T1** block productivity, leaf and soil | 2, 3 | Unpublished Mendeley draft ("DOI to be added"); file `Long-Term Block-Level Oil Palm Productivity Datase.zip` | 6,552 block-months (42 blocks); 256 leaf events; 23 soil events | 2012–2024 yield; leaf 2015–2022; soil 2017 and 2020 | **None stated.** Real, anonymised estate records supplied by the user; must not be redistributed until the owner agrees | Ridge (alpha 10), causal features. Validation 2023 (504 block-months): MAE **0.2388** t/Ha/mo, R² 0.5675. Test 2024 (504): MAE **0.2689**, RMSE 0.3294, R² **0.4313**, 83.7 % within ±0.50 t/Ha. Best baseline (3-month mean) test MAE 0.2908 | All blocks share one weather point; no leaf samples in 2023–2024 (model uses last-known with a staleness feature); soil only on 7 of 42 blocks |
| **W1** NASA POWER monthly weather | 2, 3 | `POWER_Point_Monthly_20120101_20241231_002d21S_113d91E_LST.csv` | 156 months | 2012–2024, one grid point (−2.207, 113.913) | NASA POWER public data; terms **not separately verified here** | Input only | One point for all 42 blocks (time variation only); rainfall column header says mm/day but values are monthly totals (7.8–573.4 mm) |
| DRIS reference norms | 2 | `DRIS_Nutrient_Reference_3700.csv` (earlier Palm_AI project) | 3,700 rows, N P K Ca Mg | – | **Not recorded** | Beaufils DRIS scoring in `ml/feature2/dris.py` | The source sheet had an inverted P/Mg vs Mg/P norm, corrected in code |
| **PHC Yaligimba** production and yield summary | 2, 3 | `Summary Production & Yield Budget 2024-Yaligimba.xlsx` | 66 cohorts × 3 years = 198 cohort-years; 137 fertiliser logs | Actuals 2021–2023 (the 2024 column is a budget and is excluded) | Internal commercial export; **no public licence recorded** | Ridge (alpha 5 by LOO-CV), trained 2021→2022, tested 2022→2023 (66 cohorts): MAE **2.6214** t/Ha/yr, RMSE 3.2846, R² **0.6546**, bias −1.55 (persistence: MAE 2.7461, R² 0.5953) | Only one training year-pair; only 9 % of test errors within ±0.50 t/Ha. **Learned water-deficit response is counter-agronomic**: the standardised coefficient on `prev_water_deficit_mm` is −0.11, and deficits are stored as negative mm, so a bigger deficit raises the forecast. Module 3 shows a caveat; do not use its drought response for decisions |
| **PHC Lokutu** fertiliser, leaf and soil | 2 | `Fertilizer Application by Block - LOKUTU.xlsx`, `LeafAnalysis - LOKUTU.xlsx`, `SoilAnalysis - LOKUTU.xlsx` | Audit: 939 fertiliser rows (2,942 t across 247 blocks); 937 loaded into the app; 40 IITA leaf (frond 17); 65 IITA soil | Fertiliser 2020–2023; leaf 2023; soil 2021 | Internal commercial export; **no public licence recorded** | No yield data, so no yield model | Only 17 blocks appear in all three tables. **Not loaded since 2026-12-07** (re-import on request) |
| Open-Meteo 7-day weather | 1, Home | open-meteo.com API (sends estate latitude / longitude; approved 2026-12-01) | Last 7 days per estate | Live | CC BY 4.0; the free tier is for non-commercial use | Context only | – |
| Rejected files (never used) | – | `Yield_50rows.csv`, `Tenera_Csv.csv`, `Fertilizer Application.csv`, `Nutrients Deficiency CSV.csv` | – | – | – | – | Synthetic or template data (deterministic formulas, placeholder values, no provenance) |

Sources: `docs/phase1_dataset_audit.md`, `docs/phase4_model_report.md`, `docs/module2_data_audit.md`,
`C:\AgriNexaData\runs\feature2\yield_baseline_v1\eval_summary.json`,
`C:\AgriNexaData\runs\feature2\phc_annual_v1\phc_eval_summary.json`.

**Not in the platform, on purpose:** prices, costs and ROI (no audited price data); fruit-set
*prediction* (disabled until enough linked field outcomes exist).

---

## 3. Live demo script (about 25 minutes)

Start the app (see README), sign in, and pick the estate in the top-left estate selector.

### Step 1 – Estate 1 · Module 1 (Pollination Intelligence)

1. **Home** – "How the modules connect" shows the five live modules in order, with this estate's counts.
2. **Pollination → Dashboard** – detections per week, inflorescences by block, 7-day weather, and field
   census: male / female tags 4 / 5, 15 visits, 3.6 weevils per spikelet, 79.8 % mean fruit set (from 4
   bunch analyses). Point out the `demo` badge: these 12 captures are **sample D1 media** analysed by the
   detector, placed on B001–B004 so the full pipeline can be shown inside Estate 1. They are not field
   captures of Estate 1.
3. **Captures** – open a **video** capture: the detector runs on every 5th frame with an IoU tracker to
   count flowers per tree. Open a **photo** capture: boxes with scores, and the expert-review buttons.
4. **Block map** – a schematic grid (not a GIS map) coloured by inflorescences per capture.
5. State the honest numbers: test box F1 0.57, count MAE 0.54 vs 0.74 baseline, gain not yet
   statistically established.

### Step 2 – Estate 1 and Estate 2 · Module 2 (Self-Learning Intelligence)

1. **Estate 1 → Self-Learning → Yield & Forecasts** – monthly mode. 42 blocks, next-month forecast per
   block with a range (validation: 89.7 % of errors within ±0.50 t/Ha). Age-peer curve against the
   Estate 1 trained reference. Click a row for block history; the block window has **Simulate in M3**
   and **Flag for Inspection (M4)** buttons (the table's *M3 / M4* links do the same). Each block also links
   to its pollination captures.
2. **Leaf & DRIS Diagnostics** – Beaufils DRIS indices, NBI and the most limiting nutrient per block,
   from the leaf labs.
3. **Treatments & Feedback** – log a treatment, then a field feedback. Mark the feedback as verified
   (improved / no change / worse, with a measured yield).
4. **Self-Learning Models** – the active model and its metrics (test MAE 0.2689). *Retrain* builds a
   **candidate** from the database (newest 20 % of months held out); it is never activated
   automatically, and an admin activates it by hand. Note: this writes a candidate model record to the
   live database, so run it only when you want one recorded.
5. **Switch to Estate 2** – the page changes to annual mode (t/Ha/yr, cohort-years), using the annual
   Ridge model (test MAE 2.62, R² 0.65), with a "±held-out MAE" range because no percentile coverage
   was recorded.

### Step 3 – Estate 1 and Estate 2 · Module 3 (Scenario Simulator)

1. **Estate 1 → Scenario Simulator**, scope "All mature blocks". The KPI strip has four cards: baseline,
   ML model forecast (with its band), net operational yield, and estate FFB change in tonnes.
2. Preset **Severe Drought** (rainfall −50 % for the simulated months). Live result on 2026-12-04:
   model change **−0.28 t/Ha over 6 months, −258 t FFB** across 42 blocks. The first month does not move,
   because rain acts through lagged features, exactly as the model was trained.
3. Preset **Delayed Harvest Stress** (90 % harvest recovery). The *model* forecast is unchanged; only
   the **operational** line moves (−0.75 t/Ha, −694 t). This shows the separation between the trained
   prediction and the operational multiplier.
4. **What moved the yield** – Ridge attribution (weight × change in standardised input) in kg/Ha:
   climate, nutrition, autoregressive carryover, and harvest recovery (marked "operational").
5. **Out-of-range guardrail** – drag rainfall to +150 % or the DRIS NBI shift far up: an amber banner
   names each driver outside the estate's observed range ("the model is extrapolating"). The slider
   shading shows the observed range.
6. **Switch to Estate 2** (annual). Water deficit and fertiliser sliders, one year ahead. Run Severe
   Drought: the model *raises* yield (+0.63 t/Ha). The amber **Model caveat** explains that this
   counter-agronomic response comes from the small training split. This is the honesty check: the tool
   shows the model as it is, rather than hiding it.
7. **Save and compare** – save two scenarios, tick both to see them side by side, export CSV. Saved
   results are always recomputed on the server from their settings.

### Step 4 – Estate 1 · Module 4 (Inspection Agent)

1. **Estate 1 → Inspection Agent → Priority queue** (read-only). Blocks are ranked by points for evidence
   already in the database: B031, B030, B029, B028 and B002 are *Medium* because each has a DRIS-low leaf
   nutrient **and** 12-month yield more than 10 % below age peers (Module 2). Open a row: each item names its
   module, its points and the measured value, for example "Mg low in 2022 leaf sample (4 years old)".
   State clearly that this is rule-based triage with agronomist-set weights, not a trained model.
2. The write steps below create real records. For a demo, run them on a **copy** of the database (see
   section 4) so the live estates stay clean. Sign in as a field user: **Report an issue** on B004. The
   **Dictate** button next to "What did you see?" uses the browser's own speech recognition (Chrome / Edge)
   to append spoken notes; where the browser has no speech recognition it is disabled with a tooltip.
3. As an agronomist: **Raise inspection** on B004 and assign the field user. The evidence is saved with
   the task.
4. As the field user: **Record finding** (for example, issue confirmed · nutrient, 6 of 30 palms).
5. As the agronomist who raised it (or an admin, but **not** the person who recorded the finding):
   **Verify**. Show that the recorder cannot verify their own finding. After verification the linked
   report is resolved, the block drops out of the queue for the cool-down period, and the task window shows
   **Log Treatment (M2)** (opens Module 2 with the treatment form pre-filled for B004) and **Test Yield
   Impact (M3)** (opens the simulator with B004 selected).
6. **Rules & hit rate**: show that the weights are editable (and audited), and that the hit rate is
   measured from verified inspections only, with a "fewer than 10" warning.

### Step 5 – Both estates · Module 5 (Plantation Network)

1. **Network → Cross-Estate Matrix** (read-only). Estate 1 (monthly, median 1.468 t/Ha/mo for 2024) and Estate 2
   (annual, median 14.67 t/Ha/yr for 2023) sit side by side; the two yield figures stay in their own units.
   Each row has *Open* buttons only for the modules that estate's data supports, plus **Dossier**.
2. **Federated Learning**: only Estate 1 can be ticked; Estate 2 shows "annual schema — cannot mix with monthly
   weights". Run a preview: the amber note says this is a single-estate local baseline, and the weight difference
   vs the pooled fit is about 1e-13 (exact). Explain that each estate would send only aggregates, never rows.
   Do not press **Save candidate model** during a demo unless you want a candidate model file recorded.
3. **Edge Nodes & Deployment**: file sizes and SHA-256 of the three packages, which device tiers each supports
   and why, download a manifest, run the CPU benchmark (labelled as this server). Registering a node and
   recording a heartbeat write records to the database; use a database copy if you show it.

### Step 6 – Executive estate dossier (all modules)

From **Home** (*Executive estate dossier (M1–M5)*) or a **Dossier** button in the Network matrix, open
`/report`. One page per estate summarises: M1 captures, detections and census (with the detector's test
metrics); M2 median yield, next forecast, blocks below age peers and the most limiting DRIS nutrients (with
the model's test metrics); M3 saved scenarios (horizon totals in t/Ha); M4 priority bands, open reports,
active inspections and the verified hit rate; M5 FedRidge status, federated rounds and registered edge nodes.
**Print / Save PDF** uses the browser's print dialog (navigation hidden); **Export JSON summary** downloads
exactly the data on screen. Every value comes from `GET /api/report/executive`, which reuses the module
services; a missing value shows "–".

---

## 4. Reproducing the checks

```
C:\AgriNexaData\venv\Scripts\pytest.exe tests -q          # all tests use temporary databases
cd app\web ; npm run build                                  # tsc --noEmit + vite build
```

The end-to-end UI audit (headless Edge, 24 routes including the Inspection and Network tabs, the executive
dossier, the Module 1 report, settings and four `?block_id=` deep links, plus the three extra Module 2 tabs, ×
2 estates × desktop 1360×900 and mobile 390×844 = 108 page views) runs against a temporary copy of the
database, so it never writes to the live database. It also checks that the header estate selector lists exactly
*Estate 1* and *Estate 2* on single-estate pages and is hidden on `/network`, `/modules` and `/settings/*`.

To demo the write steps safely, copy the database and point a second server at the copy:

```
copy C:\AgriNexaData\agrinexa.db C:\AgriNexaData\demo_copy.db
set AGRINEXA_DB_URL=sqlite:///C:/AgriNexaData/demo_copy.db
C:\AgriNexaData\venv\Scripts\python.exe -m uvicorn --app-dir app\backend agrinexa.main:app --port 8601
```
