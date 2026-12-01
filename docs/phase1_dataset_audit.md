# AgriNexa – Feature 1 (Pollination Intelligence) – Phase 1 Dataset Audit

Audit date: 2026-11-30 · Scope: Feature 1 only · Status: **complete, awaiting approval**

All numbers below were measured by the AgriNexa audit tools in `tools/audit/` unless marked
*(paper)* = stated in the D1 article, or *(prior, unverified)* = taken from the separate `Palmvision ai`
project and not re-measured here. No dataset file was modified; raw data was read in place.

| Evidence file | Produced by |
|---|---|
| `reports/phase1/d1_audit.json`, `d1_manifest.csv`, `d1_near_dup_cross_split.csv` | `tools/audit/d1_audit.py` |
| `reports/phase1/d1_videos.json` | `tools/audit/mp4_probe.py` |
| `reports/phase1/context_audit.json` | `tools/audit/context_audit.py` |
| `reports/phase1/sheets/flower_crops.jpg`, `flower_frames.jpg` | `tools/audit/flower_sheet.py` |

Rerun: `python -I -X utf8 tools/audit/<script>.py ...` (arguments in each script's docstring).

---

## 1. Dataset inventory (Feature 1 relevance)

| Dataset | Source | Format | Samples | Labels | Quality | License | Suitability for Feature 1 |
|---|---|---|---|---|---|---|---|
| **D1-img** Oil Palm Fruits in Plantations (processed) | ScienceDB 10.57760/SCIENCEDB.12647; paper 10.1038/s41597-025-05227-x. Local: `C:\PalmVisionData\raw\d1_fruits_kalimantan\processed\yolov8` | JPG 640×640 + YOLOv8 txt (Roboflow re-export) | 12,569 images (10,221 / 1,583 / 765) | Abnormal, **Flower**, Ripe, Underripe, Unripe | 0 corrupt, 0 label errors, images stretched, train augmented | Article: CC BY-NC-ND 4.0. **Data license: NOT confirmed** | **Partly** – only dataset with a flower class; class = "flowering stage", no sex/stage |
| **D1-vid** Raw Oil Palm Fruit Videos | ScienceDB 10.57760/SCIENCEDB.12657. Local: `...\d1_fruits_kalimantan\videos` | MP4 (H.264) | 440 videos, 3.45 h, 400,500 frames | File names give per-tree bunch counts incl. "bunga" (flower) | All 440 parse; mixed resolutions | Same as above – **not confirmed** | **Partly** – tree-level flower counts; too low-res for insects |
| D2a / D2b Ganoderma UAV | Mendeley s23jvbpnr3 v1/v2 | COCO | 1,133 / 1,352 | Ganoderma / normal palm | – | CC BY 4.0 *(prior)* | **No** – no flower classes |
| D4 Outdoor Tenera FFB | Zenodo 11114885 | class folders | 466 | Ripe/Unripe/Overripe/Damaged/Empty | – | CC BY 4.0 *(prior)* | **No** |
| D5 Peru anomaly | Mendeley nh7d23dgnw | CSV boxes | 424 | PalmSan / PalmAnom | – | CC BY 4.0 *(prior)* | **No** |
| D6 MOPAD-like UAV | Unknown (Downloads zip) | COCO | 4,499 annotated, image files incomplete | Healthy/Small/Yellow/Dead/Grass | incomplete | **Unknown** | **No** |
| T1 Block productivity (Indonesia) | Unpublished Mendeley draft (README: "DOI to be added"). Local: Downloads zip | CSV | 6,552 block-months (42 blocks, 2012–2024); 256 leaf, 23 soil events | none (outcome = monthly FFB t/ha) | 0 duplicates, 0 empty cells, internally consistent | **None stated** | **Context only** – yield, not fruit-set |
| W1 NASA POWER monthly | NASA POWER, point −2.207, 113.913 | CSV | 5 params × 156 months | – | 0 missing (-999) values | NASA open data (citation requested) – to confirm | **Context only** – monthly, regional grid |

No dataset on this computer contains pollinator, anthesis, inflorescence-sex, or fruit-set labels
(class/column keyword search across D1, D2a, D2b, D4, D5, D6, T1).

## 2. D1 validation results

### Images (12,569)
* Integrity: 0 corrupt / truncated; all 640×640 RGB.
* Labels: 0 missing label files, 0 orphan labels, 0 malformed lines, 0 out-of-range boxes.
* Empty images (no box): train 325, valid 3, test 5.
* Exact duplicates (SHA-256): 0.
* Near duplicates (dHash ≤ 6/64, flip/rotation invariant): 3,658 pairs, all but 5 inside train
  (expected: the publisher's augmentation / oversampling copies + adjacent frames).
* File names: three naming schemes (`frame_N`, `frame_N_png`, `frame_N_PNG`); frame numbers repeat across
  videos, so names do **not** identify the source video.

### Class distribution (boxes)

| Class | Train | Valid | Test |
|---|---|---|---|
| Unripe | 6,439 | 1,789 | 834 |
| Abnormal | 2,802 | 318 | 139 |
| **Flower** | **2,673** | **251** | **182** |
| Ripe | 2,669 | 443 | 195 |
| Underripe | 2,605 | 305 | 181 |

* Train is artificially balanced by augmentation *(paper)*; valid/test keep the natural imbalance.
* The paper's "Flower 1,121 / 251 / 182" *(paper Table 2)* matches our valid/test exactly, so
  ~1,121 train flower boxes are originals and the rest (~1,550) are augmented copies.
* The paper's Table 2 totals (10,207 / 2,896 / 1,400) equal the per-class sums, so they are
  **box counts, not image counts**. Our download has 3,106 valid and 1,531 test boxes (+210 / +131)
  – the files are a slightly different release than the paper describes.

### Flower class specifics
* 3,106 flower boxes in 3,045 images; max 3 per image.
* Box size: median 17.6 % of image area (5th–95th pct: 4.0 %–62.3 %), median short side 212 px →
  close-range objects; co-occurs mostly with Unripe (2,581 boxes).
* **Definition** *(paper)*: "Flower (representing the flowering stage)". No male/female distinction,
  no anthesis stage, no pollinator annotation; the paper never mentions pollination or fruit-set.
* **Visual inspection (48 crops, 12 frames; preliminary, non-agronomist – needs expert review):**
  most boxes show finger-like spikelets inside fibrous bracts, which **resemble male inflorescences**,
  many apparently dried / past anthesis. Female inflorescences could not be clearly identified.
  Some fibrous inflorescence-like structures are boxed as other classes → possible
  Flower/Abnormal ambiguity, to be checked by an expert.

### Videos (440)
* Folders: 399 main + 41 additional. All H.264, none failed to parse.
* Stored resolution: 640×352 (407), 848×480 (16), 832×480 (3), 368×656 (14). The 640×352 files carry
  a 90° rotation tag; decoded with OpenCV auto-rotation they are **352×640 portrait**, close to the
  paper's 320×640. (Correction 2026-11-30: the earlier "does not match" note came from reading the
  stored size without the rotation tag.)
* Frame rate ≈ 30 fps (35 videos at 60 fps). Duration 8.6–91.2 s (median 25.3 s) *(paper: 8 s–1 min 31 s – matches)*.
* File names are Indonesian bunch counts per tree, e.g. `Mentah 4 masak 1 bunga 3` = 4 unripe,
  1 ripe, 3 flowers. All 440 parsed. **200 videos mention flowers (301 flowers in total)**,
  distribution 1:121, 2:58, 3:20, 4:1 videos. These are tree-level counts by the data collectors, not
  verified by us; one name uses `terlalu masak` (overripe), a class not in the image labels.
* 67 count-patterns occur in more than one video (suffixes a–e). Whether a suffix means "another tree
  with the same counts" or "the same tree again" is unknown → **grouping risk for splits**.
* A pollinating weevil (*Elaeidobius kamerunicus*, ~3–4 mm) would occupy roughly 1 pixel at this
  resolution and distance → **insect detection is not possible from D1**.

## 3. Data quality issues
1. Images stretched to 640×640 from a non-square source (aspect distortion; inference must match).
2. Train split contains augmented copies → train counts are not real sample sizes.
3. Download differs from the paper (image count, format COCO→YOLO, box totals, video resolution).
4. Flower class has no biological sub-labels; possible confusion with Abnormal.
5. Footage limited to young palms 1–3 m tall, one province, one year (2023), smartphone *(paper)*.
6. MOPAD-like D6: annotation lists 3,999 train images but zips hold 2,303 / 1,803 → incomplete (not used).

## 4. Licensing and source verification

| Dataset | Status |
|---|---|
| D1 images + videos | Article is CC BY-NC-ND 4.0 (read from the PDF). **Data license: CC BY 4.0** for ScienceDB 12647, as read by the user on the ScienceDB page in a browser (2026-11-30). CC BY 4.0 allows commercial use and modification, with attribution: cite the paper and both ScienceDB DOIs. The video record 12657 was not separately checked; it is assumed to have the same license until confirmed. |
| T1 | **Real plantation data**, prepared and anonymised by the user from a real estate's records (block IDs replaced), stated by the user on 2026-11-30. No public license or DOI yet. Treated as internal real data; it must not be redistributed until the data owner agrees. Values were not independently verified against source records. |
| W1 NASA POWER | NASA open data; to be confirmed and cited in Phase 3. |
| D2–D6 | Not relevant to Feature 1; licenses as recorded by the prior project (unverified here). |

## 5. Data leakage risks (D1) – verified 2026-11-30

Tool: `tools/audit/d1_video_map.py` (OpenCV 5.1 in `C:\AgriNexaData\venv`, installed with user approval).
All 400,500 video frames were decoded and every processed image was matched to its most similar frame
(16×16 grayscale descriptor; flips tried for train). Outputs: `reports/phase1/d1_video_map.csv`,
`d1_video_map_summary.json`.

* **Confident matches** (similarity ≥ 0.95 and ≥ 0.02 better than any other video):
  valid 1,583 / 1,583, test 760 / 765, train 5,945 / 10,221. The unmatched train images are mainly
  the publisher's augmented copies (crops, rotations, colour shifts).
* **Is the matching right?** Frame numbers in the file names are not video frame indices (only 549 of
  8,288 agree), so they could not be used. An independent check: within each video, when images are
  ordered by file-name number, the matched frame index also increases in **7,518 / 7,909 pairs
  (95 %)**; random matching would give ~50 %.
* **Result:** 379 videos appear in the dataset. Only **7 videos span more than one split**
  (4 train+valid, 3 train+test), affecting **59 valid and 63 test images**. Although the paper says
  "random split", the released files are **mostly split by video**. This agrees with the prior
  project's figures, which are now independently confirmed.
* **Same tree under different file names?** Videos with the same count pattern and suffix a–e
  (335 pairs) are no more similar than random pairs (1 pair ≥ 0.97 similarity vs 0 for random)
  → suffixes appear to be different trees. This was checked with a coarse descriptor; a different
  angle of the same tree could still be missed.
* **Remaining risk:** 4,276 unmatched train images (augmented) could come from a valid/test video.
  This can't be resolved with the current descriptor.
* **Conclusion:** the original split leaks a little (122 valid/test images from 7 videos), and
  augmented train copies are an unknown. For Feature 1 we will rebuild a strict video-level split in
  Phase 4: assign whole videos to splits, put test images only from videos with no train frames, and
  exclude unmatched augmented copies from evaluation.

### Video-name flower labels vs image boxes
Across the 379 matched videos, "flower named in file name" and "Flower boxes present in its images"
agree for **365 / 379 (96 %)**: 166 both yes, 199 both no, 11 named but no box in sampled frames,
3 boxes but not named. In 165 of 166 videos the boxes per image never exceed the named count.
→ The file-name counts are a **consistent tree-level flower count label** (collectors' counts, not
independently field-verified).

## 6. Pollination-specific data gaps

| Capability | Status |
|---|---|
| Flower / inflorescence presence (on young palms, close range) | **Detectable with existing data** (D1 Flower class) |
| Count of visible inflorescences per tree | **Inferable with limitations** (video names give counts; needs tracking + re-verification) |
| Male vs female inflorescence | **Needs new labels** – could be re-labelled on D1 by an agronomist if images are clear enough |
| Flowering / anthesis stage | **Needs new field data** (stage-labelled images with dates) |
| Pollinating insect observation | **Impossible with D1** (resolution); needs close-up / macro or trap data |
| Pollination activity assessment | **Needs field data** (weevil counts per spikelet, anthesis records) |
| Fruit-set measurement | **Needs field data** (bunch analysis: fertile vs parthenocarpic fruit %) |
| Historical fruit-set outcome prediction | **Currently impossible to validate** – no fruit-set records exist; T1 yield is 5–6 months downstream and driven by many factors |

## 7. Phase 1 conclusion – feasibility
* **Feasible now (with caveats):** a *flower (inflorescence) detection and counting* MVP on
  smartphone images/videos of young palms, trained on D1 with a video-level split, reported with honest
  metrics and clear wording ("flowering structure detected", not "pollinated").
* **Not feasible now:** sex/stage classification, pollinator detection, pollination assessment and
  fruit-set prediction. These require new labelled field data (see §6).
* **Blockers before Phase 2/3:** (1) ~~D1 data license~~ resolved: CC BY 4.0, (2) ~~video decoder~~
  installed, leakage verified (§5), (3) ~~T1 origin~~ real plantation data (§4),
  (4) agronomist review of the Flower class sample sheet – still open, not blocking.

**Phase 1 status: CLOSED (2026-11-30).**
