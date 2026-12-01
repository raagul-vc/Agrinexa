# AgriNexa – User Guide (Pollination Intelligence)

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
| Field | New captures, field census, view everything |
| Agronomist | Expert review, field census, view everything |
| Admin | Everything, plus estates, blocks, users, exports |

## 4. Daily use
| Task | Where | Notes |
|---|---|---|
| Capture a palm | **New capture** (blue button) | One photo of the inflorescence area, or a 20–60 s video walking once around one palm. Add the palm tag. Result appears in seconds. |
| See results | **Captures** → click a row | Photo shows numbered boxes; video shows each detected inflorescence as a crop. Weather of the 7 days before is shown. |
| Field census | **Field census** → *Tag inflorescence* | Tag male/female inflorescences; add visits (stage; on male at anthesis: weevils counted and spikelets sampled); for females record the bunch analysis after harvest → measured fruit set. |
| Expert review | **Expert review** | One detection at a time. Keys **1–8** choose the label, **Enter** saves. These labels train the next model. |
| Overview | **Overview**, **Dashboard**, **Block map** | Block map colours each block by the chosen layer; hatched = no data (not zero). |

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
