"""Build a leak-free Male/Female inflorescence crop dataset from Roboflow YOLOv8 exports.

Sources (both CC BY 4.0, same 5-class Indonesian label set):
  * Sawit Deteksi 2 v5 - https://universe.roboflow.com/ardhabiilimh/sawit-deteksi-2/dataset/5
  * hunch v1           - https://universe.roboflow.com/arvinds-workspace-vovmz/hunch/dataset/1

Why a rebuild instead of using the exports' own splits:
  * hunch contains 2x+ augmented copies of the same photo and the same photo appears in train AND valid/test,
    so its published split would inflate test scores.
  * hunch re-uses ~226 photos of Sawit Deteksi 2.
So every file is grouped by (a) its Roboflow source-file stem across BOTH datasets and (b) a 64-bit difference
hash of the pixels (near-identical images join one group). A whole group goes to one split (70/15/15 by a stable
hash). Pixel near-duplicates are dropped; in val/test only one file per source stem is kept (no augmented copies).

Output:
  <out>/{female,male,male_dead,other}/{train,val,test}/*.jpg, manifest.csv, summary.json

Usage:
  C:/AgriNexaData/venv/Scripts/python.exe -I ml/feature1/import_roboflow_flowers.py
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from PIL import Image

SPLITS = ("train", "val", "test")
# Roboflow class index -> our crop class (both exports share this order; checked against data.yaml at runtime)
SOURCE_NAMES = ["bunga betina", "bunga jantan hidup", "bunga jantan mati", "tandan matang", "tandan mentah"]
CLASS_MAP = {0: "female", 1: "male", 2: "male_dead", 3: "other", 4: "other"}
OUT_CLASSES = ("female", "male", "male_dead", "other")
DEFAULT_SOURCES = [
    "C:/AgriNexaData/datasets/roboflow_raw/sawit_deteksi_2_v5",
    "C:/AgriNexaData/datasets/roboflow_raw/hunch_v1",
]


def stem_of(name: str) -> str:
    return name.split(".rf.")[0]


def split_for_key(key: str) -> str:
    h = int(hashlib.sha1(key.encode("utf-8")).hexdigest()[:8], 16) % 100
    return "train" if h < 70 else ("val" if h < 85 else "test")


def dhash(im: Image.Image) -> int:
    g = np.asarray(im.convert("L").resize((9, 8), Image.BILINEAR), dtype=np.int16)
    bits = (g[:, 1:] > g[:, :-1]).flatten()
    return int("".join("1" if b else "0" for b in bits), 2)


def parse_label_line(line: str):
    """YOLO box (cls xc yc w h) or segmentation polygon (cls x1 y1 x2 y2 ...) -> (cls, x1, y1, x2, y2) normalised."""
    parts = line.split()
    if len(parts) < 5:
        return None
    cls = int(parts[0])
    v = [float(x) for x in parts[1:]]
    if len(v) == 4:
        xc, yc, w, h = v
        return cls, xc - w / 2, yc - h / 2, xc + w / 2, yc + h / 2
    xs, ys = v[0::2], v[1::2]
    return cls, min(xs), min(ys), max(xs), max(ys)


def padded_box(b, iw: int, ih: int, pad: float):
    _, x1, y1, x2, y2 = b
    bw, bh = (x2 - x1) * iw, (y2 - y1) * ih
    cx, cy = (x1 + x2) / 2 * iw, (y1 + y2) / 2 * ih
    pw, ph = bw * (1 + 2 * pad), bh * (1 + 2 * pad)
    return (max(0, round(cx - pw / 2)), max(0, round(cy - ph / 2)), min(iw, round(cx + pw / 2)), min(ih, round(cy + ph / 2)))


class UF:
    def __init__(self, n: int):
        self.p = list(range(n))

    def find(self, a: int) -> int:
        while self.p[a] != a:
            self.p[a] = self.p[self.p[a]]
            a = self.p[a]
        return a

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[max(ra, rb)] = min(ra, rb)


def collect(sources: list[Path]) -> list[dict]:
    files = []
    for src in sources:
        yaml = (src / "data.yaml").read_text(encoding="utf-8")
        for n in SOURCE_NAMES:
            if f"'{n}'" not in yaml:
                raise SystemExit(f"{src}/data.yaml does not list class '{n}' - class order cannot be trusted")
        for sp in ("train", "valid", "test"):
            img_dir, lbl_dir = src / sp / "images", src / sp / "labels"
            if not img_dir.is_dir():
                continue
            for img in sorted(img_dir.iterdir()):
                lbl = lbl_dir / (img.stem + ".txt")
                if img.suffix.lower() not in (".jpg", ".jpeg", ".png") or not lbl.exists():
                    continue
                files.append({"source": src.name, "img": img, "lbl": lbl, "stem": stem_of(img.name)})
    return files


def near_pairs(hashes: np.ndarray, max_dist: int):
    """Yield index pairs whose 64-bit hashes differ by <= max_dist bits."""
    for i in range(len(hashes) - 1):
        x = np.bitwise_xor(hashes[i + 1:], hashes[i])
        d = np.unpackbits(x.view(np.uint8).reshape(-1, 8), axis=1).sum(axis=1)
        for j in np.nonzero(d <= max_dist)[0]:
            yield i, i + 1 + int(j)


def build(sources: list[Path], out: Path, pad: float = 0.1, min_side: int = 24, hash_dist: int = 3,
          other_ratio: float = 1.0, seed: int = 42) -> dict:
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f"{out} already exists and is not empty - choose a new --out")
    files = collect(sources)
    if not files:
        raise SystemExit("no labelled images found in sources")
    hashes = []
    for f in files:
        with Image.open(f["img"]) as im:
            f["size"] = im.size
            hashes.append(dhash(im))
    hv = np.array(hashes, dtype=np.uint64)

    uf = UF(len(files))
    first_by_stem: dict[str, int] = {}
    for i, f in enumerate(files):
        if f["stem"] in first_by_stem:
            uf.union(i, first_by_stem[f["stem"]])
        else:
            first_by_stem[f["stem"]] = i
    dup_of: dict[int, int] = {}
    for i, j in near_pairs(hv, hash_dist):
        uf.union(i, j)
        dup_of.setdefault(j, i)

    groups: dict[int, list[int]] = defaultdict(list)
    for i in range(len(files)):
        groups[uf.find(i)].append(i)

    stats = Counter()
    manifest = []
    other_pool: dict[str, list[dict]] = defaultdict(list)
    for root, idxs in groups.items():
        key = min(files[i]["stem"] for i in idxs)
        split = split_for_key(key)
        seen_stems: set[str] = set()
        for i in sorted(idxs):
            f = files[i]
            if i in dup_of:
                stats["dropped_pixel_duplicate"] += 1
                continue
            if split != "train" and f["stem"] in seen_stems:
                stats["dropped_eval_augmented_copy"] += 1
                continue
            seen_stems.add(f["stem"])
            stats[f"kept_images_{split}"] += 1
            iw, ih = f["size"]
            for k, line in enumerate(f["lbl"].read_text(encoding="utf-8").splitlines()):
                b = parse_label_line(line)
                if b is None or b[0] not in CLASS_MAP:
                    continue
                x1, y1, x2, y2 = padded_box(b, iw, ih, pad)
                if x2 - x1 < min_side or y2 - y1 < min_side:
                    stats["dropped_tiny_box"] += 1
                    continue
                row = {"crop_id": f"{f['source']}_{i:05d}_{k:02d}", "split": split, "label": CLASS_MAP[b[0]],
                       "source_class": SOURCE_NAMES[b[0]], "source": f["source"], "group": key,
                       "image": str(f["img"]), "box": [x1, y1, x2, y2]}
                (other_pool[split] if row["label"] == "other" else manifest).append(row)

    # Bunches ("other") are plentiful; cap per split to other_ratio x female count so training stays balanced.
    rng = np.random.default_rng(seed)
    for split in SPLITS:
        n_f = sum(1 for r in manifest if r["split"] == split and r["label"] == "female")
        pool = sorted(other_pool[split], key=lambda r: r["crop_id"])
        cap = int(round(n_f * other_ratio))
        if len(pool) > cap:
            pool = [pool[i] for i in sorted(rng.choice(len(pool), cap, replace=False))]
        manifest.extend(pool)

    for c in OUT_CLASSES:
        for s in SPLITS:
            (out / c / s).mkdir(parents=True, exist_ok=True)
    by_image: dict[str, list[dict]] = defaultdict(list)
    for r in manifest:
        by_image[r["image"]].append(r)
    for img_path, rows in by_image.items():
        with Image.open(img_path) as im:
            im = im.convert("RGB")
            for r in rows:
                p = out / r["label"] / r["split"] / f"{r['crop_id']}.jpg"
                im.crop(tuple(r["box"])).save(p, quality=92)
                r["crop_path"] = str(p.relative_to(out))

    counts = {c: {s: sum(1 for r in manifest if r["label"] == c and r["split"] == s) for s in SPLITS} for c in OUT_CLASSES}
    summary = {"sources": [str(s) for s in sources], "input_images": len(files), "groups": len(groups),
               "stats": dict(stats), "crop_counts": counts, "pad": pad, "min_side": min_side,
               "hash_dist": hash_dist, "other_ratio": other_ratio, "license": "CC BY 4.0 (both sources)"}
    with (out / "manifest.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["crop_id", "split", "label", "source_class", "source", "group", "image", "box", "crop_path"])
        w.writeheader()
        for r in sorted(manifest, key=lambda r: r["crop_id"]):
            w.writerow({**r, "box": " ".join(map(str, r["box"]))})
    (out / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--sources", nargs="+", type=Path, default=[Path(s) for s in DEFAULT_SOURCES])
    p.add_argument("--out", type=Path, default=Path("C:/AgriNexaData/datasets/flower_sex_v2"))
    p.add_argument("--pad", type=float, default=0.1)
    p.add_argument("--other-ratio", type=float, default=1.0)
    args = p.parse_args()
    print(json.dumps(build(args.sources, args.out, pad=args.pad, other_ratio=args.other_ratio), indent=2))


if __name__ == "__main__":
    main()
