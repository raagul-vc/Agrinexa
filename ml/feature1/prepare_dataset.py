"""AgriNexa Feature 1 - Phase 4 step 1: build the Flower dataset from raw D1 videos.

For every image that Phase 1 confidently matched to a video frame:
  1. decode that exact frame from the raw video (native aspect, e.g. 352x640 portrait);
  2. find which flip variant of the processed image matches the frame (train was flip-augmented)
     and transform the boxes the same way (YOLO coords are normalised, so the publisher's
     stretch to 640x640 does not change them);
  3. verify alignment at 64x64 (rejects crops / rotations that slipped through);
  4. keep one sample per (video, frame);
then split whole videos (trees) into train/val/test, stratified by "flower named in video".

Reads:  D1 processed images + labels, D1 raw videos, reports/phase1/d1_video_map.csv, d1_videos.json
Writes: <out>/images/<split>/*.jpg, <out>/labels/<split>/*.txt (Flower only, class 0),
        <out>/labels_all/<split>/*.txt (all 5 classes, for the ablation), manifest.csv, dataset_card.json
Source datasets are never modified.

Usage: C:/AgriNexaData/venv/Scripts/python.exe -I ml/feature1/prepare_dataset.py \
         --d1 C:/PalmVisionData/raw/d1_fruits_kalimantan --phase1 reports/phase1 \
         --out C:/AgriNexaData/datasets/d1_flower_v1
"""
import argparse, csv, hashlib, json, logging, os, random, re, time
from collections import Counter, defaultdict
from datetime import datetime, timezone
import cv2
import numpy as np

log = logging.getLogger("prepare_dataset")
NAMES = ["Abnormal", "Flower", "Ripe", "Underripe", "Unripe"]
FLOWER = 1
FLIPS = {0: None, 1: 1, 2: 0, 3: -1}  # variant -> cv2.flip code (orig, h, v, hv)


def zdesc(img, n):
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    g = cv2.resize(g, (n, n), interpolation=cv2.INTER_AREA).astype(np.float32).ravel()
    g -= g.mean(); s = np.linalg.norm(g)
    return g / s if s > 1e-6 else g


def flip_boxes(boxes, variant):
    out = []
    for c, x, y, w, h in boxes:
        if variant in (1, 3): x = 1 - x
        if variant in (2, 3): y = 1 - y
        out.append((c, x, y, w, h))
    return out


def read_labels(p):
    with open(p, encoding="utf-8") as f:
        return [(int(l.split()[0]), *map(float, l.split()[1:])) for l in f if l.strip()]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--d1", required=True); ap.add_argument("--phase1", required=True); ap.add_argument("--out", required=True)
    ap.add_argument("--min-align", type=float, default=0.90)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--ratios", default="0.70,0.15,0.15")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if os.path.exists(a.out) and os.listdir(a.out):
        raise SystemExit(f"{a.out} is not empty - refusing to overwrite. Use a new version folder.")
    proc = os.path.join(a.d1, "processed", "yolov8"); vroot = os.path.join(a.d1, "videos")

    rows = [r for r in csv.DictReader(open(os.path.join(a.phase1, "d1_video_map.csv"), encoding="utf-8"))
            if r["confident"] == "True"]
    named = {v["file"]: v["name_counts"] for v in json.load(open(os.path.join(a.phase1, "d1_videos.json"), encoding="utf-8"))["videos"]}
    log.info("confident matches: %d", len(rows))

    want = defaultdict(lambda: defaultdict(list))  # video -> frame -> [rows]
    for r in rows:
        want[r["video"]][int(r["frame"])].append(r)

    # 1-4: decode, align, dedupe
    samples, rejected = [], Counter()
    t0 = time.time()
    for vi, (video, frames) in enumerate(sorted(want.items())):
        cap = cv2.VideoCapture(os.path.join(vroot, video)); k = 0; last = max(frames)
        while k <= last:
            ok, fr = cap.read()
            if not ok:
                rejected["decode_failed"] += len([1 for f in frames if f >= k]); break
            if k in frames:
                # the processed image is the frame stretched to a square: stretch the frame the same way
                fd = zdesc(cv2.resize(fr, (640, 640), interpolation=cv2.INTER_AREA), 64)
                cands = []
                for r in frames[k]:
                    im = cv2.imread(os.path.join(proc, r["split"], "images", r["file"]))
                    for v in (range(4) if r["split"] == "train" else range(1)):
                        iv = im if FLIPS[v] is None else cv2.flip(im, FLIPS[v])
                        cands.append((float(fd @ zdesc(iv, 64)), r, v))
                # prefer a passing un-augmented valid/test original, then the highest alignment
                s, r, v = max(cands, key=lambda c: (c[0] >= a.min_align, c[1]["split"] != "train", c[0]))
                if s < a.min_align:
                    rejected["alignment_below_threshold"] += 1
                else:
                    boxes = flip_boxes(read_labels(os.path.join(proc, r["split"], "labels", os.path.splitext(r["file"])[0] + ".txt")), v)
                    samples.append({"video": video, "frame": k, "img": fr, "boxes": boxes, "align": round(s, 4),
                                    "src_split": r["split"], "src_file": r["file"], "variant": v,
                                    "duplicates_merged": len(frames[k]) - 1})
            k += 1
        cap.release()
        if vi % 50 == 0:
            log.info("videos %d/%d, samples %d (%.0fs)", vi, len(want), len(samples), time.time() - t0)

    # 5: video-level split, stratified by flower named in the video file name
    rnd = random.Random(a.seed)
    vids = sorted({s["video"] for s in samples})
    strata = defaultdict(list)
    for v in vids:
        strata["flower" if named.get(v, {}).get("Flower") else "no_flower"].append(v)
    r_tr, r_va, _ = map(float, a.ratios.split(","))
    assign = {}
    for key, vs in strata.items():
        rnd.shuffle(vs); n = len(vs); n_tr = round(n * r_tr); n_va = round(n * r_va)
        for i, v in enumerate(vs):
            assign[v] = "train" if i < n_tr else "val" if i < n_tr + n_va else "test"

    # write
    for sub in ("images", "labels", "labels_all"):
        for sp in ("train", "val", "test"):
            os.makedirs(os.path.join(a.out, sub, sp), exist_ok=True)
    man = open(os.path.join(a.out, "manifest.csv"), "w", encoding="utf-8", newline="")
    w = csv.writer(man)
    w.writerow(["split", "image", "video", "frame", "width", "height", "n_flower", "n_all", "align", "src_split", "src_file", "flip_variant", "sha256"])
    stats = defaultdict(Counter)
    for s in samples:
        sp = assign[s["video"]]
        vid_id = hashlib.sha1(s["video"].encode()).hexdigest()[:10]
        name = f"{vid_id}_f{s['frame']:05d}"
        ok, buf = cv2.imencode(".jpg", s["img"], [cv2.IMWRITE_JPEG_QUALITY, 95])
        data = buf.tobytes()
        with open(os.path.join(a.out, "images", sp, name + ".jpg"), "wb") as f:
            f.write(data)
        fl = [b for b in s["boxes"] if b[0] == FLOWER]
        with open(os.path.join(a.out, "labels", sp, name + ".txt"), "w", encoding="utf-8") as f:
            f.writelines(f"0 {x:.6f} {y:.6f} {bw:.6f} {bh:.6f}\n" for _, x, y, bw, bh in fl)
        with open(os.path.join(a.out, "labels_all", sp, name + ".txt"), "w", encoding="utf-8") as f:
            f.writelines(f"{c} {x:.6f} {y:.6f} {bw:.6f} {bh:.6f}\n" for c, x, y, bw, bh in s["boxes"])
        h, wd = s["img"].shape[:2]
        w.writerow([sp, name + ".jpg", s["video"], s["frame"], wd, h, len(fl), len(s["boxes"]), s["align"],
                    s["src_split"], s["src_file"], s["variant"], hashlib.sha256(data).hexdigest()])
        st = stats[sp]; st["images"] += 1; st["flower_boxes"] += len(fl); st["images_with_flower"] += bool(fl)
        for b in s["boxes"]:
            st[f"boxes_{NAMES[b[0]]}"] += 1
    man.close()

    vids_by = defaultdict(set)
    for v, sp in assign.items():
        vids_by[sp].add(v)
    card = {"dataset": "AgriNexa d1_flower_v1 - Flower detection, rebuilt from raw D1 videos",
            "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "data_class": "public research data (not synthetic)",
            "sources": {"images_labels": "doi:10.57760/SCIENCEDB.12647", "videos": "doi:10.57760/SCIENCEDB.12657",
                        "paper": "doi:10.1038/s41597-025-05227-x", "license": "CC BY 4.0 (data, per ScienceDB page, user-checked)"},
            "method": {"match": "reports/phase1/d1_video_map.csv (confident only)", "min_align_64px": a.min_align,
                       "dedupe": "one sample per (video, frame)", "split": "by video (tree), stratified by flower-in-name",
                       "ratios": a.ratios, "seed": a.seed},
            "videos_per_split": {sp: len(vs) for sp, vs in vids_by.items()},
            "flower_videos_per_split": {sp: sum(1 for v in vs if named.get(v, {}).get("Flower")) for sp, vs in vids_by.items()},
            "video_overlap_between_splits": len(vids_by["train"] & vids_by["test"]) + len(vids_by["train"] & vids_by["val"]) + len(vids_by["val"] & vids_by["test"]),
            "per_split": {sp: dict(c) for sp, c in stats.items()},
            "input_matches": len(rows), "samples": len(samples), "rejected": dict(rejected),
            "duplicates_merged": sum(s["duplicates_merged"] for s in samples),
            "flip_variant_used": dict(Counter(s["variant"] for s in samples))}
    json.dump(card, open(os.path.join(a.out, "dataset_card.json"), "w", encoding="utf-8"), indent=2)
    print(json.dumps(card, indent=2))


if __name__ == "__main__":
    main()
