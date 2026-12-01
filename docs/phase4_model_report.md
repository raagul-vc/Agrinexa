# AgriNexa – Feature 1 – Phase 4: Flower Detector – Model Report

Date: 2026-11-30 · Status: **trained and evaluated – NOT validated for field use** · awaiting approval

All numbers were measured by the scripts named below. Test data was evaluated once with settings
chosen on validation only.

## 1. Data (built from raw D1 videos)

Script: `ml/feature1/prepare_dataset.py` → `C:\AgriNexaData\datasets\d1_flower_v1\` (+ `dataset_card.json`, `manifest.csv`)

| | Train | Val | Test |
|---|---|---|---|
| Videos (trees) | 265 | 57 | 57 |
| Trees with flowers (file name) | 124 | 27 | 26 |
| Images (native 352×640 frames) | 5,233 | 1,249 | 1,114 |
| Flower boxes | 991 | 329 | 280 |
| Images with a flower | 989 | 308 | 273 |

* 8,288 confident Phase 1 matches → 7,596 samples after merging 691 duplicates (same video frame);
  1 rejected for poor alignment. Publisher's augmented copies excluded. **0 videos shared between splits.**
* Boxes visually checked on rebuilt frames (`reports/phase4/rebuilt_frames_check.jpg`).
* Source: D1 (CC BY 4.0) – cite doi:10.1038/s41597-025-05227-x, doi:10.57760/SCIENCEDB.12647 / .12657.

## 2. Model and training

* torchvision Faster R-CNN, MobileNetV3-Large FPN, COCO-pretrained init, 2 classes (background, Flower).
  Licence: BSD-3 (chosen by default for commercial safety; user did not choose).
* Input min side 512 / max 928, batch 4, SGD lr 0.005, cosine, 20 epochs, bf16 autocast, grad-clip 10,
  hflip + brightness/contrast augmentation. RTX 3050 4 GB, ~4.5 min/epoch, total ~1 h 25 min.
* Script: `ml/feature1/train.py`. Run: `C:\AgriNexaData\runs\feature1\frcnn_mbv3_v4\`
  (`best.pt` = epoch 2, `history.csv`, `train.log`, `config.json`).

### Failed runs (kept for the record)
| Run | Outcome | Cause |
|---|---|---|
| v1 | stopped epoch 1, NaN loss | see v3 |
| v2 | stopped, NaN on flower-free batches (bf16) | see v3 |
| v3 | NaN also in fp32 → precision was not the cause | torchvision default `rpn_score_thresh=0.05` for this model removed **all** proposals on flower-free batches → empty ROI batch → NaN |
| **v4** | **completed, 0 skipped batches** | fixed with `rpn_score_thresh=0.0` |

### Training curve (val AP50)
Best at epoch 2 (0.826), then slowly down to ~0.78 while training loss kept falling →
**overfitting** on a small training set (124 flower trees). Checkpoint chosen by val AP50.

## 3. Results

Script: `ml/feature1/evaluate.py` → `frcnn_mbv3_v4/eval_test.json`. Score threshold 0.75 chosen on val (max F1).
95 % CI: bootstrap over test **videos** (trees), 1,000 resamples.

| Metric | Val (used for selection – optimistic) | **Test (once)** | Test 95 % CI |
|---|---|---|---|
| Box AP50 | 0.826 | **0.544** | 0.372 – 0.737 |
| Box AP50-95 | 0.396 | **0.253** | – |
| Box precision / recall / F1 @0.75 | 0.86 / 0.73 / 0.79 | **0.57 / 0.58 / 0.57** | F1 0.45 – 0.68 |
| Image "flower present" P / R / F1 | 0.89 / 0.79 / 0.83 | **0.67 / 0.68 / 0.68** | F1 0.56 – 0.77 |

Reference only: the D1 paper reports YOLOv8s mAP50 74.5 over all 5 classes on its own split – a
different task and split, **not comparable**.

### Tree-level counting (video)
Script: `ml/feature1/count_videos.py` (detector every 5th frame + IoU tracker; tracker settings chosen
on val from 216 combinations). Ground truth = flower count in the video file name.

| Metric | Val (tuned – optimistic) | **Test** |
|---|---|---|
| Count MAE (all 57 trees) | 0.33 | **0.54** (95 % CI 0.33 – 0.81) |
| Exact count / within ±1 | 75 % / 93 % | **61 % / 89 %** |
| MAE on trees that have flowers | 0.44 | **0.88** |
| Tree has flowers: precision / recall | 0.84 / 1.00 | **0.77 / 0.88** |
| Baseline "always 0 flowers" MAE | – | 0.74 (exact 54 %) |

The model beats the trivial baseline on average, but the CI upper bound (0.81) overlaps it →
**the counting gain is not yet statistically established.**

## 4. Error analysis (test)
* **74 % of false positives (89 / 121) overlap boxes labelled "Abnormal"** (IoU ≥ 0.3); 26 overlap no
  box; 6 overlap fruit. Visual review: many "Abnormal" boxes look like the same kind of fibrous
  inflorescence as "Flower", others like young spiny bunches (`reports/phase4/abnormal_crops_test.jpg`,
  preliminary non-expert view). The **Flower vs Abnormal label boundary is unclear** and limits any model.
* Errors cluster by tree: 5 of 57 test trees hold 70 / 119 misses and 73 / 121 false positives.
* Val vs test gap (0.83 → 0.54) is consistent with (a) model selection on val, (b) high tree-to-tree
  variation with only 26–27 flower trees per split. A different random split could give different numbers.

## 5. Conclusion
* A working, reproducible pipeline exists: clean data → leakage-free split → detector → honest test
  evaluation → tree counting.
* **Current quality is moderate (test box F1 ≈ 0.57, image F1 ≈ 0.68) with wide uncertainty.** It is
  suitable as a prototype / decision-support demo with clear warnings, **not** for operational decisions.
* Main limiting factor is **label definition**, not model size: an agronomist should define and
  re-label Flower vs Abnormal (and ideally male/female) on the ~1,600 Flower + ~1,190 Abnormal boxes.
* Still not validated on Malaysian / tall palms.

## 6. Recommended next steps (for approval)
1. **Agronomist review** of `reports/phase1/sheets/flower_crops.jpg` and `reports/phase4/abnormal_crops_test.jpg`
   → decide label rules; re-label (male / female / abnormal) – biggest expected gain.
2. Collect 100–300 local validation photos from your estates (any phone) to measure domain shift.
3. Only then: model improvements (5-class ablation, YOLO comparison if licence allows, cross-validation by tree).
4. In parallel, Phase 5 (application) can start with the current model, labelled "prototype".

## 7. Reproduce
```
C:/AgriNexaData/venv/Scripts/python.exe -I ml/feature1/prepare_dataset.py --d1 C:/PalmVisionData/raw/d1_fruits_kalimantan --phase1 reports/phase1 --out C:/AgriNexaData/datasets/d1_flower_v1
C:/AgriNexaData/venv/Scripts/python.exe -I ml/feature1/train.py --data C:/AgriNexaData/datasets/d1_flower_v1 --runs C:/AgriNexaData/runs/feature1 --run-name <new> --epochs 20
C:/AgriNexaData/venv/Scripts/python.exe -I ml/feature1/evaluate.py --data C:/AgriNexaData/datasets/d1_flower_v1 --run C:/AgriNexaData/runs/feature1/<run>
C:/AgriNexaData/venv/Scripts/python.exe -I ml/feature1/count_videos.py --data ... --run ... --videos C:/PalmVisionData/raw/d1_fruits_kalimantan/videos --names reports/phase1/d1_videos.json
python -I tests/test_metrics.py ; C:/AgriNexaData/venv/Scripts/python.exe -I tests/test_tracker.py
```
