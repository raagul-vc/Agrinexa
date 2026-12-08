# AgriNexa – User Guide (Modules 1–5)

The app holds two estates: **Estate 1** (monthly yield history, Modules 1–5) and **Estate 2** (annual cohorts,
Modules 2–5). Pick the estate in the selector at the top left; it is hidden on the Network, Modules and Settings
pages because those cover all estates. Estate 1's 12 pollination captures (blocks B001–B004) are **sample**
D1 media marked `demo`: they show how Module 1 works and are never used to train a model.

## 1. Start and stop
* **Start:** double-click `start.bat` in the project folder. A black window opens and the browser opens
  `http://127.0.0.1:8600` after a few seconds. Keep the black window open while using the app.
* **Stop:** close the black window.
* **Back up:** double-click `backup.bat` (database + photos/videos → `C:\AgriNexaData\backups`, newest 10 kept).
  Do this at least weekly and copy the newest backup folder to another drive.

## 2. First time only
1. On the first start the sign-in page shows **Create the administrator**. Choose a username and a password
   (10+ characters). This screen never appears again.
2. **Settings → Estates & blocks** (avatar menu, top right): add your estate, its location
   (latitude/longitude – needed for weather), and its blocks.
3. **Settings → Users:** add field staff (role *Field*) and agronomists (role *Agronomist*).

## 3. Roles
| Role | Can do |
|---|---|
| Field | New captures, field census, yields / treatments / feedback (M2), save scenarios (M3), report issues and record own inspection findings (M4), edge heartbeats (M5), view everything |
| Agronomist | All of Field, plus expert review (M1), leaf labs and imports (M2), delete any scenario (M3), raise / verify / cancel inspections and edit the rules (M4), register nodes, benchmark and FedRidge preview (M5) |
| Admin | Everything, plus estates, blocks, users, retraining and model activation (M1, M2), saving FedRidge candidates and deleting nodes (M5) |

Two-person rule (M4): the person who recorded an inspection finding can never verify it.

## 4. Daily use
| Task | Where | Notes |
|---|---|---|
| Capture a palm | **New capture** (blue button) | One photo of the inflorescence area, or a 20–60 s video walking once around one palm. Add the palm tag. Result appears in seconds. |
| See results | **Captures** → click a row | Photo shows numbered boxes; video shows each detected inflorescence as a crop. Weather of the 7 days before is shown. |
| Field census | **Field census** → *Tag inflorescence* | Tag male/female inflorescences; add visits (stage; on male at anthesis: weevils counted and spikelets sampled); for females record the bunch analysis after harvest → measured fruit set. |
| Expert review | **Expert review** | One detection at a time. Keys **1–8** choose the label, **Enter** saves. These labels train the next model. |
| Overview | **Overview**, **Dashboard**, **Block map** | Block map colours each block by the chosen layer; hatched = no data (not zero). |
| Pollination conditions | **Conditions** | Per block: weevils per male spikelet, male inflorescences at anthesis, measured fruit set, rain in the last 7 days, each compared with the estate median. *OK / Watch / Risk* appears only after the agronomist sets thresholds (**Thresholds** button) – there is no published threshold to build in. Guidance, not a prediction. |
| Reports | **Reports** | Choose the period → **Print / Save PDF** for managers, or **Blocks (Excel)** / **Captures (Excel)** downloads. |
| Improve the AI (admin) | Avatar menu → **AI models** → *Learn from expert reviews* | Shows how many expert-verified photos are usable (50 needed). **Start retraining** builds a *candidate* model (1–2 h). Compare it with the live model on the same tests, then **Review & activate**. You can roll back to an earlier version the same way. |

## 4a. Male / female check (Beta, Module 1)
- **Capture page → "Male / female check":** upload a close-up photo of ONE inflorescence. You get Female / Male (live) / Male (dead) / Bunch with probabilities. The photo is **not saved**.
- **Observation page:** under each detected inflorescence crop there is a chip, for example "AI β: Female 70%". Hover over it to see all probabilities.
- **This is a suggestion only.** The model was trained on public Roboflow photos (Sawit Deteksi 2 v5 + hunch v1, CC BY 4.0).
  - **Measured accuracy:** 93.2% overall and 96.5% male vs female, on a held-out set of those public photos.
  - **On our own D1 video crops** it was right only 15 of 34 times. Those labels are not expert-verified.
  - Do not rely on it for blurry or distant frames. The agronomist's review label remains the record.
- The server loads the model from `AGRINEXA_F1_SEX_RUN` (default `C:\AgriNexaDataunseature1\sex_classifier_v2`). If the model is missing, the card says it is not installed and no chips appear.

## 4b. Module 2 – Self-Learning Intelligence (`/learning`)
| Task | Where | Notes |
|---|---|---|
| Yield & forecasts | **Yield & Forecasts** tab | View monthly (`t/Ha/mo`) or annual (`t/Ha/yr`) estate trends, age-peer curves, next-period Ridge forecast, Feature 1 pollination context (`fl/cap`, `wv/sp`, `fruit set %`), and search/attention filters. |
| Leaf & DRIS | **Leaf & DRIS Diagnostics** tab | Enter foliar lab values (`N, P, K, Ca, Mg, B`) to auto-compute Beaufils DRIS NBI & most-limiting nutrient alongside soil `pH / CEC`. |
| Treatments & feedback | **Treatments & Feedback** tab | Log fertiliser/biological treatments (`kg/palm`) and field outcomes; use **Verify** on pending items when harvest results arrive. |
| CSV import & export | **Upload CSV** / **Export CSV** | Download sample CSV templates (`yields`, `leaf_samples`, `treatments`), upload estate CSVs, or export the full block analytics table. |
| Send a block to M3 / M4 | Click a block row → **Simulate in M3** or **Flag for Inspection (M4)** (or the small *M3 / M4* links in the table) | Opens the simulator with that block selected, or the inspection queue with the block highlighted and *Raise inspection* / *Report an issue* ready. |
| Candidate retraining | **Self-Learning Models** tab | Admins can retrain a candidate yield model on held-out estate history and approve/activate it manually. |

### What counts as expert-verified (for retraining)
A photo is used only when every detection on it was reviewed as *clear* with a definite label, and the expert check on
the photo says **0 missed inflorescences**. Videos, "not sure" labels and test/demo estates are never used.

## 4c. Module 4 – Inspection Agent (`/inspection`)
- **Report an issue** (everyone): block, optional palm tag, kind of issue, how serious, date seen, what you saw, optional photo. **Dictate** (next to "What did you see?") types what you say, using the browser's own speech recognition (Chrome / Edge; allow the microphone). Press it again to stop. If the browser cannot do speech recognition, the button is greyed out — type the note instead. A report on a block that already has an active inspection joins that inspection.
- **Priority queue**: blocks ranked by points for recorded evidence. Each badge shows its source module and points; click a row for details. This is rule-based triage, not a prediction.
- **Raise inspection** (agronomist / admin): choose the inspector and, optionally, the due date (empty = default for the priority band). The evidence at that moment is saved with the task.
- **Record finding** (assigned inspector): issue confirmed / no issue / could not access, categories, palms checked / affected, notes, recommended action, optional photo.
- **Verify or send back** (agronomist / admin, never the person who recorded the finding). Verifying resolves the linked field reports. A verified, confirmed finding shows **Log Treatment (M2)** (opens Self-Learning with the treatment form filled in for that block) and **Test Yield Impact (M3)** (opens the simulator on that block).
- **Rules & hit rate**: agronomists can change the points (audited). The hit rate shows how often each kind of evidence led to a confirmed issue; it needs at least 10 verified inspections before it means much.

## 4d. Module 5 – Plantation Network (`/network`)
- **Cross-Estate Matrix**: one table row per estate (Estate 1 and Estate 2): yield baseline in its own unit (`t/Ha/mo` or `t/Ha/yr`, never compared directly), non-zero agronomy counts, live activity, FedRidge readiness, and *Open* buttons only for the modules that estate has data for, plus **Dossier**. Below it, the DRIS card compares which nutrient is most often limiting.
- **Federated Learning**: tick the pool-ready estates, set alpha, **Run preview** (agronomist / admin). The result shows held-out metrics, each estate's own local model for comparison, and the weight difference against a pooled fit (should be close to 0). **Save candidate model** (admin) adds it to Module 2 → Self-Learning Models as a candidate; activate it there only after review.
- **Edge Nodes & Deployment**: model file sizes and SHA-256, supported device tiers, **Edge manifest (JSON)** download, **Run CPU benchmark** (agronomist / admin; times this server, not a device), **Register node** (agronomist / admin), **Assign** a packaged model (checksum, device tier and estate schema are checked), **Heartbeat** (anyone; enter only what the device reports), delete (admin).

## 4e. Executive estate dossier (`/report`)
Open it from **Home → Executive estate dossier (M1–M5)** or the **Dossier** button on an estate row in the Network
matrix. It summarises the selected estate on one page: Module 1 captures, detections and census; Module 2 median
yield, next forecast, blocks below age peers and the most limiting leaf nutrients; Module 3 saved scenarios (totals
over each scenario's horizon); Module 4 priority, open reports, inspections and the verified hit rate; Module 5
federated status and registered edge nodes. **Print / Save PDF** prints without the menus; **Export JSON summary**
downloads the same figures. A dash (–) means there is no recorded value; nothing is estimated.

## 5. How to read the results
* The AI counts **visible inflorescences**. It does **not** say male/female, pollination success or fruit set.
* It is a **prototype**: in testing on 57 unseen palms it found the inflorescence in a photo about 7 times in 10
  and gave the exact count for 61 % of palms (89 % within ±1). See **Settings → AI models** for details.
* It was trained on young palms in Indonesia; results on tall Malaysian palms are not yet validated – your
  expert reviews and captures are what will validate and improve it.
* Weather is gridded model data for the estate location, not a rain gauge.

## 6. Problems
| Problem | Fix |
|---|---|
| Browser says "cannot connect" | Is the black `start.bat` window open? Start it again. |
| Upload rejected | Use JPG/PNG/MP4/MOV, ≤ 200 MB, video ≤ 3 minutes. |
| Weather "no coordinates" | Admin: Estates & blocks → *Location*. |
| Analysis "Failed" | Admin can press *Retry* on the capture page; if it repeats, keep the file and report it. |
| Video analysis slow (minutes) | The computer is using the CPU instead of the GPU; restart the computer and `start.bat`. |

## 7. Installing on a new computer (IT)
1. Install Python 3.13 and Node.js 20+.
2. `python -m venv C:\AgriNexaData\venv`, then install PyTorch (see `requirements.txt` header) and
   `C:\AgriNexaData\venv\Scripts\pip install -r requirements.txt`.
3. Copy the model run folder to `C:\AgriNexaData\runs\feature1\frcnn_mbv3_v4\`.
4. `cd app\web && npm install && npm run build`.
5. Double-click `start.bat`. Settings: `app\.env.example`.
