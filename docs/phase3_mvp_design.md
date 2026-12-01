# AgriNexa – Feature 1 – Phase 3: Technical Feasibility and MVP Design

Date: 2026-11-30 · Inputs: `phase1_dataset_audit.md`, `phase2_pollination_feasibility.md` ·
Status: **plan only – awaiting approval** (no training, no installs done in this phase)

## 1. MVP scope (from Phase 2)

| In scope | Out of scope (needs field data) |
|---|---|
| A. Detect flowering structures (inflorescences) in a phone photo | Male/female, anthesis stage |
| B. Count flowering structures per tree from a phone video | Pollinator detection / pollination assessment |
| C. Store each observation with estate, block, palm, date, weather context | Fruit-set % prediction |

Output wording is fixed: "flowering structure detected (confidence x)". Never "pollinated" or a fruit-set value.

## 2. Recommended approach

**One object detector, single class `Flower`, + a simple tracker for video counting.**

Why this is the simplest reliable option:
* The labels are bounding boxes → object detection is the direct fit. An image classifier
  ("flower yes/no") would throw away the boxes and cannot count.
* Single class: Feature 1 needs only Flower. Fruit boxes become background, so the model doesn't spend
  capacity on ripeness. (One ablation: 5-class model, to check whether Flower recall changes.)
* Counting per tree = detections linked across video frames by a tracker (IoU / ByteTrack-style),
  counting unique tracks. No extra model needed.

### Model options (decision needed – licence)

| Option | Licence | Effort | Fit for 4 GB GPU | Note |
|---|---|---|---|---|
| **Ultralytics YOLO (v8n/s or 11n/s)** | **AGPL-3.0** (or paid enterprise licence) | Lowest | Yes | AGPL: if AgriNexa is offered as a service, its source code must be published, or a commercial licence bought |
| torchvision Faster R-CNN / RetinaNet (MobileNetV3 or ResNet50-FPN) | BSD-3 (permissive) | Medium (own train/eval loop) | Yes (small batch) | Commercial-friendly; slower inference than YOLO |
| RT-DETR (official repo, Apache-2.0) | Apache-2.0 | Higher | Tight on 4 GB | Not justified for an MVP |

Recommendation: **YOLO-n/s if AGPL or a commercial licence is acceptable**; otherwise
**torchvision Faster R-CNN MobileNetV3** (permissive, slightly more code). This is a business decision.

## 3. Data preparation plan (Phase 4)

1. **Rebuild clean frames from the raw videos.** The processed images are stretched 352×640→640×640.
   Using the Phase 1 image→video map, take each confidently matched image's original frame at native
   352×640 and convert its boxes back (pure stretch → linear rescale). Train/infer with letterbox
   padding, so real phone photos are not distorted.
2. **Use originals only.** Drop the publisher's augmented copies (unmatched train images) and keep one
   image per (video, frame). Augment ourselves during training, inside the train split only.
3. **Strict video-level (tree-level) split**, grouped by video, stratified by "has flower":
   ~70 / 15 / 15 % of videos. Test videos have zero frames in train. The split is frozen with a
   manifest + hash.
4. **Expected size:** about 8,300 confidently matched images from 379 videos before de-duplication;
   the exact number will be measured, not assumed.
5. Record dataset version, split seed and source DOIs (CC BY 4.0 attribution) in a dataset card.

## 4. Evaluation plan

| Level | Metric | Ground truth |
|---|---|---|
| Box | AP50, AP50-95 (Flower), precision / recall / F1 at the chosen confidence threshold | Test-split boxes |
| Image | Flower present: precision, recall, F1 | Any Flower box in the image |
| Tree (video) | Count MAE, exact-count accuracy, presence recall | Flower count in the video file name (collector-reported, 96 % consistent) |

* 95 % confidence intervals by **bootstrap over videos** (test has only ~55 videos / ~25 flower trees,
  so intervals will be wide – reported, not hidden).
* Confidence threshold chosen on validation only, never on test. Test evaluated once per final model.
* Baselines for context: the paper's YOLOv8s numbers (different split – not directly comparable).
* Error review: sample false positives/negatives in a sheet for expert review (Flower vs Abnormal).

## 5. Hardware and software

| Item | Plan |
|---|---|
| GPU | RTX 3050 Laptop 4 GB: n/s-size detector at 640 px, batch ~8–16 |
| PyTorch | Current system install is CPU-only → install **CUDA PyTorch** (~2.5–3 GB) into `C:\AgriNexaData\venv` (**needs approval**) |
| Detector library | Ultralytics *or* torchvision (licence decision §2) |
| Storage | Frames and runs in `C:\AgriNexaData\` (outside OneDrive); 81 GB free on C: |
| Tracking | Experiment tracking: run folder + JSON/CSV per run (MLflow later if needed) |

Training time is not estimated here; it will be measured and reported after the first run.

## 6. Known limitations (to show in the app)
* Young palms 1–3 m, one Indonesian province, 2023, smartphone video. **Not validated on Malaysian /
  tall palms** – local validation photos are required before field use.
* "Flower" = any visible inflorescence, apparently mostly male; not sex- or stage-specific.
* Small test set → wide uncertainty.
* Counts from tracking can double-count or miss occluded inflorescences.

## 7. Minimal common AgriNexa foundation (built in Phase 5–6, only what Feature 1 needs)
* Tables: `estate`, `block`, `palm`, `observation` (date, location, user, source = upload/real/synthetic
  flag), `media` (image/video file + hash), `detection` (model version, box, confidence),
  `model_version` (metrics, dataset hash). Other features add their own tables later.
* One FastAPI backend with a `/feature1/...` router, one web app with a Feature 1 module, one login.
* Database: SQLite for development, PostgreSQL-compatible schema for later.

## 8. Field data collection protocol (parallel track, to unlock Phase 2 items 3–8)
Draft for the estate team, to be refined with an agronomist:
1. Select sample palms per block (tagged IDs, GPS).
2. Every 1–2 weeks: photograph each inflorescence (2–3 photos), record sex and stage.
3. At anthesis: count weevils per male spikelet (standard method), note time and weather.
4. Tag female inflorescences at anthesis; at harvest (~5–6 months) do bunch analysis → fruit-set %.
5. Store everything in AgriNexa with the palm ID so images, counts and outcomes link automatically.

## 9. Decisions requested before Phase 4
1. Detector licence: Ultralytics YOLO (AGPL / paid) **or** permissive torchvision model.
2. Approval to install CUDA PyTorch (+ the chosen detector library) into `C:\AgriNexaData\venv`.
3. Approval to write rebuilt frames to `C:\AgriNexaData\` (about a few GB; exact size will be measured).
