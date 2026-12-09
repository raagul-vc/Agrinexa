"""Build the combined Stage-1 Flower detection dataset (flower_det_v5) = D1 canopy videos + Roboflow close-ups.

* D1 (d1_flower_v1): copied as-is (hard links), splits unchanged, so the D1 test split stays the benchmark.
* Roboflow (Sawit Deteksi 2 v5 + hunch v1, CC BY 4.0): bunga betina / bunga jantan hidup / bunga jantan mati -> one
  'Flower' box each (polygon -> bounding box). tandan matang / mentah (bunches) are NOT boxed, so bunch-only
  photos act as negatives (consistent with D1, where fruit bunches are not Flower).
* Roboflow grouping / split is the same leak-free rule as import_roboflow_flowers.py (source stem + pixel dHash,
  whole group -> one split, pixel duplicates dropped, val/test keep one copy per photo). Files are prefixed 'rf_'.

Writes <out>/images/{split}, <out>/labels/{split} (YOLO, class 0 = Flower), manifest.csv, dataset_card.json.

Usage: C:/AgriNexaData/venv/Scripts/python.exe -I ml/feature1/build_flower_det_v5.py
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import shutil
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from import_roboflow_flowers import DEFAULT_SOURCES, UF, collect, dhash, near_pairs, parse_label_line, split_for_key  # noqa: E402

FLOWER_SOURCE_CLASSES = {0, 1, 2}  # bunga betina, bunga jantan hidup, bunga jantan mati
SPLITS = ("train", "val", "test")


def _link(src: Path, dst: Path) -> None:
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def roboflow_plan(sources: list[Path], hash_dist: int = 3) -> list[dict]:
    files = collect(sources)
    hv = []
    for f in files:
        with Image.open(f["img"]) as im:
            f["size"] = im.size
            hv.append(dhash(im))
    hv = np.array(hv, dtype=np.uint64)
    uf = UF(len(files)); first: dict[str, int] = {}
    for i, f in enumerate(files):
        if f["stem"] in first:
            uf.union(i, first[f["stem"]])
        else:
            first[f["stem"]] = i
    dup_of: dict[int, int] = {}
    for i, j in near_pairs(hv, hash_dist):
        uf.union(i, j); dup_of.setdefault(j, i)
    groups: dict[int, list[int]] = defaultdict(list)
    for i in range(len(files)):
        groups[uf.find(i)].append(i)
    plan = []
    for idxs in groups.values():
        key = min(files[i]["stem"] for i in idxs); split = split_for_key(key); seen: set[str] = set()
        for i in sorted(idxs):
            f = files[i]
            if i in dup_of or (split != "train" and f["stem"] in seen):
                continue
            seen.add(f["stem"])
            boxes = []
            for line in f["lbl"].read_text(encoding="utf-8").splitlines():
                b = parse_label_line(line)
                if b is None or b[0] not in FLOWER_SOURCE_CLASSES:
                    continue
                _, x1, y1, x2, y2 = b
                x1, y1, x2, y2 = max(0.0, x1), max(0.0, y1), min(1.0, x2), min(1.0, y2)
                if x2 - x1 > 0.005 and y2 - y1 > 0.005:
                    boxes.append(((x1 + x2) / 2, (y1 + y2) / 2, x2 - x1, y2 - y1))
            plan.append({"split": split, "group": key, "src": f["img"], "source": f["source"], "idx": i,
                         "size": f["size"], "boxes": boxes})
    return plan


def build(d1: Path, sources: list[Path], out: Path) -> dict:
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f"{out} already exists and is not empty")
    for s in SPLITS:
        (out / "images" / s).mkdir(parents=True, exist_ok=True); (out / "labels" / s).mkdir(parents=True, exist_ok=True)
    rows = list(csv.DictReader((d1 / "manifest.csv").open(encoding="utf-8")))
    stats = Counter()
    for r in rows:
        s, name = r["split"], r["image"]
        _link(d1 / "images" / s / name, out / "images" / s / name)
        _link(d1 / "labels" / s / (name[:-4] + ".txt"), out / "labels" / s / (name[:-4] + ".txt"))
        stats[f"d1_{s}"] += 1
    fields = list(rows[0].keys()) + ["domain"]
    man = [{**r, "domain": "d1"} for r in rows]
    for p in roboflow_plan(sources):
        name = f"rf_{p['source'][:5]}_{p['idx']:05d}.jpg"
        src = p["src"]
        if src.suffix.lower() in (".jpg", ".jpeg"):
            _link(src, out / "images" / p["split"] / name)
        else:
            Image.open(src).convert("RGB").save(out / "images" / p["split"] / name, quality=95)
        (out / "labels" / p["split"] / (name[:-4] + ".txt")).write_text(
            "".join(f"0 {x:.6f} {y:.6f} {w:.6f} {h:.6f}\n" for x, y, w, h in p["boxes"]), encoding="utf-8")
        stats[f"rf_{p['split']}"] += 1; stats[f"rf_{p['split']}_boxes"] += len(p["boxes"])
        stats[f"rf_{p['split']}_negative"] += 0 if p["boxes"] else 1
        man.append({k: "" for k in fields} | {"split": p["split"], "image": name, "video": f"rf:{p['group']}",
                                              "width": p["size"][0], "height": p["size"][1], "n_flower": len(p["boxes"]),
                                              "src_file": str(src), "domain": "roboflow"})
    with (out / "manifest.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields); w.writeheader(); w.writerows(man)
    card = {"dataset": "AgriNexa flower_det_v5 - D1 canopy video frames + Roboflow close-up inflorescence photos",
            "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "data_class": "public research data (not synthetic)",
            "sources": {"d1": str(d1), "roboflow": [str(s) for s in sources],
                        "license": "CC BY 4.0 (D1 ScienceDB 12647/12657; Sawit Deteksi 2 v5 by Ardhabiilimh; hunch v1)"},
            "method": {"d1": "unchanged copy of d1_flower_v1 splits (by video/tree)",
                       "roboflow": "groups by source stem + pixel dHash<=3; group -> one split (70/15/15 stable hash); "
                                   "pixel duplicates dropped; val/test keep one copy per photo; flower classes -> Flower, bunches unboxed"},
            "counts": dict(stats)}
    (out / "dataset_card.json").write_text(json.dumps(card, indent=2), encoding="utf-8")
    return card


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--d1", type=Path, default=Path("C:/AgriNexaData/datasets/d1_flower_v1"))
    ap.add_argument("--sources", nargs="+", type=Path, default=[Path(s) for s in DEFAULT_SOURCES])
    ap.add_argument("--out", type=Path, default=Path("C:/AgriNexaData/datasets/flower_det_v5"))
    a = ap.parse_args()
    print(json.dumps(build(a.d1, a.sources, a.out)["counts"], indent=2))


if __name__ == "__main__":
    main()
