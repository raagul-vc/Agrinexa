"""Extract padded Flower bounding-box crops from D1 (and reviewed DB crops) into a separate M/F dataset folder.

Creates:
  <out>/
    unsorted/{train,val,test}/*.jpg   - padded Flower crops ordered round-robin by video (max tree diversity first)
    male/{train,val,test}/           - destination folders for Male inflorescence crops
    female/{train,val,test}/         - destination folders for Female inflorescence crops
    other/{train,val,test}/          - destination folders for Unclear / Young bunch / Not flower crops
    manifest.csv                     - crop metadata (crop_id, split, video, frame, label, box, crop_path)

Usage:
  C:/AgriNexaData/venv/Scripts/python.exe -I ml/feature1/extract_flower_crops.py
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import os
import sqlite3
from collections import defaultdict
from pathlib import Path

import cv2

SPLITS = ("train", "val", "test")
CLASSES = ("male", "female", "other")
DB_CLASS_MAP = {
    "male_inflorescence": "male",
    "female_inflorescence": "female",
    "not_inflorescence": "other",
    "young_bunch": "other",
    "abnormal_bunch": "other",
}


def _split_for_key(key: str) -> str:
    h = int(hashlib.sha1(key.encode("utf-8")).hexdigest()[:8], 16) % 100
    return "train" if h < 70 else ("val" if h < 85 else "test")


def _padded_crop(img, xc: float, yc: float, bw: float, bh: float, pad: float):
    ih, iw = img.shape[:2]
    px, py = bw * iw * (1.0 + 2.0 * pad), bh * ih * (1.0 + 2.0 * pad)
    cx, cy = xc * iw, yc * ih
    x1 = max(0, int(round(cx - px / 2.0)))
    y1 = max(0, int(round(cy - py / 2.0)))
    x2 = min(iw, int(round(cx + px / 2.0)))
    y2 = min(ih, int(round(cy + py / 2.0)))
    if x2 - x1 < 16 or y2 - y1 < 16:
        return None
    return img[y1:y2, x1:x2], (x1, y1, x2, y2)


def _round_robin(items: list[dict]) -> list[dict]:
    """Interleave items across distinct videos so sorting the first N crops covers maximum trees."""
    by_video: dict[str, list[dict]] = defaultdict(list)
    for it in items:
        by_video[it["video"]].append(it)
    buckets = [sorted(v, key=lambda r: (int(r["frame"]), r["box_idx"])) for _, v in sorted(by_video.items())]
    out, i = [], 0
    while True:
        added = False
        for b in buckets:
            if i < len(b):
                out.append(b[i])
                added = True
        if not added:
            break
        i += 1
    return out


def extract_d1_crops(d1_dir: Path, out_dir: Path, pad: float = 0.15) -> list[dict]:
    """Extract all Flower boxes from d1_flower_v1 into out_dir/unsorted/<split>/."""
    manifest_path = d1_dir / "manifest.csv"
    if not manifest_path.exists():
        raise FileNotFoundError(f"D1 manifest not found: {manifest_path}")

    with manifest_path.open("r", encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if int(r.get("n_flower") or 0) > 0]

    extracted = []
    for row in rows:
        split = row["split"]
        img_name = row["image"]
        img_path = d1_dir / "images" / split / img_name
        lbl_path = d1_dir / "labels" / split / f"{Path(img_name).stem}.txt"
        if not img_path.exists() or not lbl_path.exists():
            continue
        img = cv2.imread(str(img_path))
        if img is None:
            continue
        lines = [ln.strip() for ln in lbl_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
        for b_idx, ln in enumerate(lines):
            parts = ln.split()
            if len(parts) != 5 or int(parts[0]) != 0:
                continue
            xc, yc, bw, bh = map(float, parts[1:])
            res = _padded_crop(img, xc, yc, bw, bh, pad)
            if res is None:
                continue
            crop_img, (x1, y1, x2, y2) = res
            crop_id = f"d1_{split}_{Path(img_name).stem}_b{b_idx}"
            existing_cls = next((c for c in CLASSES if (out_dir / c / split / f"{crop_id}.jpg").exists()), None)
            label = existing_cls or "unsorted"
            rel_path = Path(label) / split / f"{crop_id}.jpg"
            dst = out_dir / rel_path
            if not existing_cls:
                dst.parent.mkdir(parents=True, exist_ok=True)
                cv2.imwrite(str(dst), crop_img, [cv2.IMWRITE_JPEG_QUALITY, 94])
            extracted.append({
                "crop_id": crop_id,
                "source": "d1",
                "split": split,
                "video": row["video"],
                "frame": int(row["frame"]),
                "box_idx": b_idx,
                "label": label,
                "crop_w": crop_img.shape[1],
                "crop_h": crop_img.shape[0],
                "rel_path": rel_path.as_posix(),
                "src_image": f"images/{split}/{img_name}",
                "box_px": f"{x1},{y1},{x2},{y2}",
            })
    return _round_robin(extracted)


def extract_db_reviewed_crops(db_path: Path, data_dir: Path, out_dir: Path) -> list[dict]:
    """Also include expert-reviewed male/female crops from agrinexa.db if any exist."""
    if not db_path.exists():
        return []
    con = sqlite3.connect(str(db_path))
    rows = con.execute(
        """
        SELECT d.id, o.id, COALESCE(p.tag, 'obs_' || o.id), e.data_class, r.label
        FROM f1_detections d
        JOIN f1_observations o ON o.id = d.observation_id
        JOIN estates e ON e.id = o.estate_id
        LEFT JOIN palms p ON p.id = o.palm_id
        JOIN f1_detection_reviews r ON r.detection_id = d.id
        WHERE r.image_clear = 1 AND r.label IN ('male_inflorescence', 'female_inflorescence')
        """
    ).fetchall()
    con.close()

    out = []
    for det_id, obs_id, palm_key, data_class, raw_label in rows:
        if data_class != "real":
            continue
        cls_name = DB_CLASS_MAP.get(raw_label)
        if not cls_name:
            continue
        src = data_dir / "crops" / str(obs_id) / f"det_{det_id}.jpg"
        if not src.exists():
            continue
        img = cv2.imread(str(src))
        if img is None:
            continue
        split = _split_for_key(palm_key)
        crop_id = f"db_det_{det_id}"
        rel_path = Path(cls_name) / split / f"{crop_id}.jpg"
        dst = out_dir / rel_path
        dst.parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(dst), img, [cv2.IMWRITE_JPEG_QUALITY, 94])
        out.append({
            "crop_id": crop_id,
            "source": "db_review",
            "split": split,
            "video": palm_key,
            "frame": 0,
            "box_idx": 0,
            "label": cls_name,
            "crop_w": img.shape[1],
            "crop_h": img.shape[0],
            "rel_path": rel_path.as_posix(),
            "src_image": f"crops/{obs_id}/det_{det_id}.jpg",
            "box_px": "",
        })
    return out


def ensure_class_dirs(out_dir: Path) -> None:
    for kind in ("unsorted", *CLASSES):
        for split in SPLITS:
            (out_dir / kind / split).mkdir(parents=True, exist_ok=True)


def write_manifest(out_dir: Path, rows: list[dict]) -> None:
    fields = ["crop_id", "source", "split", "video", "frame", "box_idx", "label", "crop_w", "crop_h", "rel_path", "src_image", "box_px"]
    with (out_dir / "manifest.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def main() -> None:
    p = argparse.ArgumentParser(description="Extract Flower crops for Male/Female classification dataset.")
    p.add_argument("--d1", type=Path, default=Path(os.getenv("AGRINEXA_D1_DIR", "C:/AgriNexaData/datasets/d1_flower_v1")))
    p.add_argument("--data-dir", type=Path, default=Path(os.getenv("AGRINEXA_DATA_DIR", "C:/AgriNexaData")))
    p.add_argument("--out", type=Path, default=Path("C:/AgriNexaData/datasets/d1_flower_sex_v1"))
    p.add_argument("--pad", type=float, default=0.15)
    args = p.parse_args()

    ensure_class_dirs(args.out)
    d1_rows = extract_d1_crops(args.d1, args.out, pad=args.pad)
    db_rows = extract_db_reviewed_crops(args.data_dir / "agrinexa.db", args.data_dir, args.out)
    all_rows = db_rows + d1_rows
    write_manifest(args.out, all_rows)

    by_split = defaultdict(int)
    for r in d1_rows:
        by_split[r["split"]] += 1
    print(f"Extracted {len(d1_rows)} D1 flower crops -> {args.out} ({dict(by_split)}), plus {len(db_rows)} DB reviewed crops.")


if __name__ == "__main__":
    main()
