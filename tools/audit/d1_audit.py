"""AgriNexa Phase 1 - read-only audit of D1 (Oil Palm Fruits in Plantations, YOLOv8 export).

Checks: image integrity, sizes, exact duplicates (SHA-256), near duplicates (dHash, flip/rotation
invariant), label validity, class distribution, Flower-class statistics, Roboflow source-stem leakage.
Nothing in the dataset folder is written or modified.

Usage:  python -I tools/audit/d1_audit.py --root <.../processed/yolov8> --out reports/phase1
"""
import argparse, hashlib, json, logging, os, re
from collections import Counter, defaultdict
import numpy as np
from PIL import Image

log = logging.getLogger("d1_audit")
NAMES = ["Abnormal", "Flower", "Ripe", "Underripe", "Unripe"]
SPLITS = ["train", "valid", "test"]
RF = re.compile(r"^(?P<stem>.+?)_(?:jpg|png|jpeg|PNG|JPG)\.rf\.[0-9a-f]{32}\.\w+$")


def dhash_variants(img):
    """64-bit difference hash of the 8 dihedral variants (covers flip / 90-degree rotation augmentation)."""
    g = img.convert("L").resize((9, 9), Image.Resampling.LANCZOS)
    a = np.asarray(g, dtype=np.int16)
    out = []
    for k in range(4):
        r = np.rot90(a, k)
        for m in (r, r[:, ::-1]):
            bits = (m[:8, 1:] > m[:8, :-1]).flatten()
            out.append(np.packbits(bits).view(">u8")[0])
    return np.array(out, dtype=np.uint64)


def parse_label(path):
    boxes, errors = [], []
    if not os.path.exists(path):
        return None, ["missing_label_file"]
    with open(path, encoding="utf-8") as f:
        for i, line in enumerate(f):
            p = line.split()
            if not p:
                continue
            if len(p) != 5:
                errors.append(f"line{i}:fields={len(p)}"); continue
            try:
                c = int(p[0]); x, y, w, h = map(float, p[1:])
            except ValueError:
                errors.append(f"line{i}:not_numeric"); continue
            if c < 0 or c >= len(NAMES):
                errors.append(f"line{i}:bad_class={c}")
            if not (0 <= x <= 1 and 0 <= y <= 1 and 0 < w <= 1 and 0 < h <= 1):
                errors.append(f"line{i}:out_of_range")
            if x - w / 2 < -0.01 or x + w / 2 > 1.01 or y - h / 2 < -0.01 or y + h / 2 > 1.01:
                errors.append(f"line{i}:box_outside_image")
            boxes.append((c, x, y, w, h))
    return boxes, errors


def near_dup_pairs(H, thr):
    """Pairs (i, j) with min dihedral Hamming distance <= thr. H: (N, 8) uint64."""
    base = H[:, 0]
    pairs = []
    for s in range(0, len(base), 512):
        blk = base[s:s + 512]
        d = np.full((len(blk), len(base)), 64, dtype=np.uint8)
        for v in range(8):
            d = np.minimum(d, np.bitwise_count(blk[:, None] ^ H[None, :, v]).astype(np.uint8))
        ii, jj = np.nonzero(d <= thr)
        for i, j in zip(ii + s, jj):
            if i < j:
                pairs.append((int(i), int(j), int(d[i - s, j])))
    return pairs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--near-thr", type=int, default=6)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    recs, hashes = [], []
    for sp in SPLITS:
        idir, ldir = os.path.join(a.root, sp, "images"), os.path.join(a.root, sp, "labels")
        imgs = sorted(os.listdir(idir))
        stems_img = {os.path.splitext(f)[0] for f in imgs}
        orphan = [f for f in os.listdir(ldir) if os.path.splitext(f)[0] not in stems_img]
        log.info("%s: %d images, %d orphan labels", sp, len(imgs), len(orphan))
        for f in imgs:
            p = os.path.join(idir, f)
            r = {"split": sp, "file": f, "orphan_labels_in_split": len(orphan)}
            try:
                with open(p, "rb") as fh:
                    raw = fh.read()
                r["sha256"] = hashlib.sha256(raw).hexdigest()
                with Image.open(p) as im:
                    im.load()
                    r["w"], r["h"], r["mode"] = im.width, im.height, im.mode
                    hv = dhash_variants(im)
                r["ok"] = True
            except Exception as e:  # corrupt / truncated
                r["ok"] = False; r["error"] = str(e); hv = np.zeros(8, np.uint64)
            m = RF.match(f)
            r["source_stem"] = m.group("stem") if m else None
            boxes, errs = parse_label(os.path.join(ldir, os.path.splitext(f)[0] + ".txt"))
            r["boxes"] = boxes or []; r["label_errors"] = errs
            recs.append(r); hashes.append(hv)
    H = np.stack(hashes)

    rep = {"root": a.root, "images": len(recs)}
    rep["corrupt"] = [r["file"] for r in recs if not r["ok"]]
    rep["sizes"] = dict(Counter(f'{r.get("w")}x{r.get("h")}' for r in recs))
    rep["modes"] = dict(Counter(r.get("mode") for r in recs))
    rep["label_error_files"] = sum(1 for r in recs if r["label_errors"])
    rep["label_error_examples"] = [(r["file"], r["label_errors"][:3]) for r in recs if r["label_errors"]][:10]

    per = {}
    for sp in SPLITS:
        rs = [r for r in recs if r["split"] == sp]
        bc = Counter(NAMES[b[0]] for r in rs for b in r["boxes"] if 0 <= b[0] < len(NAMES))
        ic = Counter(n for r in rs for n in {NAMES[b[0]] for b in r["boxes"] if 0 <= b[0] < len(NAMES)})
        per[sp] = {"images": len(rs), "empty_images": sum(1 for r in rs if not r["boxes"]),
                   "boxes": sum(len(r["boxes"]) for r in rs), "boxes_per_class": dict(bc),
                   "images_with_class": dict(ic), "orphan_labels": rs[0]["orphan_labels_in_split"] if rs else 0}
    rep["per_split"] = per

    # Flower statistics
    fl = [(r, b) for r in recs for b in r["boxes"] if b[0] == 1]
    if fl:
        area = np.array([b[3] * b[4] for _, b in fl]); short = np.array([min(b[3], b[4]) * 640 for _, b in fl])
        perimg = Counter(r["file"] for r, _ in fl)
        co = Counter(NAMES[b[0]] for r in recs if any(x[0] == 1 for x in r["boxes"]) for b in r["boxes"] if b[0] != 1)
        rep["flower"] = {"boxes": len(fl), "images": len(perimg),
                         "boxes_per_image_max": max(perimg.values()),
                         "box_area_frac_pct": {q: round(float(np.percentile(area, q)) * 100, 2) for q in (5, 25, 50, 75, 95)},
                         "box_short_side_px_median": round(float(np.median(short)), 1),
                         "co_occurring_boxes": dict(co)}

    # Exact duplicates
    by_sha = defaultdict(list)
    for i, r in enumerate(recs):
        if r["ok"]:
            by_sha[r["sha256"]].append(i)
    dup = [v for v in by_sha.values() if len(v) > 1]
    rep["exact_duplicate_groups"] = len(dup)
    rep["exact_duplicate_cross_split_groups"] = sum(1 for v in dup if len({recs[i]["split"] for i in v}) > 1)

    # Roboflow source stem: same original frame name exported several times (augmented copies)
    stems = defaultdict(list)
    for i, r in enumerate(recs):
        if r["source_stem"]:
            stems[r["source_stem"]].append(i)
    rep["roboflow_name_parsed"] = sum(1 for r in recs if r["source_stem"])
    rep["source_stems"] = len(stems)
    rep["source_stems_in_multiple_splits"] = sum(1 for v in stems.values() if len({recs[i]["split"] for i in v}) > 1)
    rep["source_stem_naming_patterns"] = dict(Counter(re.sub(r"\d+", "N", s) for s in stems).most_common(10))
    rep["note_source_stem"] = ("Stems like frame_000300 repeat across different videos, so a shared stem does NOT prove "
                               "same source frame; near-duplicate hashing is used as the actual evidence.")

    # Near duplicates (flip/rotation invariant)
    log.info("near-duplicate search, thr=%d", a.near_thr)
    pairs = near_dup_pairs(H, a.near_thr)
    cross = [(i, j, d) for i, j, d in pairs if recs[i]["split"] != recs[j]["split"]]
    kinds = Counter(tuple(sorted((recs[i]["split"], recs[j]["split"]))) for i, j, _ in cross)
    test_hit = {i for i, j, _ in cross for k in (i, j) if recs[k]["split"] == "test"} | \
               {j for i, j, _ in cross if recs[j]["split"] == "test"}
    rep["near_dup"] = {"threshold_bits_of_64": a.near_thr, "pairs": len(pairs), "cross_split_pairs": len(cross),
                       "cross_split_by_pair": {f"{k[0]}-{k[1]}": v for k, v in kinds.items()},
                       "test_images_with_near_dup_elsewhere": len({k for i, j, _ in cross for k in (i, j) if recs[k]["split"] == "test"}),
                       "valid_images_with_near_dup_elsewhere": len({k for i, j, _ in cross for k in (i, j) if recs[k]["split"] == "valid"})}
    with open(os.path.join(a.out, "d1_near_dup_cross_split.csv"), "w", encoding="utf-8") as f:
        f.write("split_a,file_a,split_b,file_b,hamming\n")
        for i, j, d in cross:
            f.write(f'{recs[i]["split"]},{recs[i]["file"]},{recs[j]["split"]},{recs[j]["file"]},{d}\n')
    with open(os.path.join(a.out, "d1_manifest.csv"), "w", encoding="utf-8") as f:
        f.write("split,file,sha256,w,h,ok,n_boxes,n_flower,label_errors\n")
        for r in recs:
            f.write(f'{r["split"]},{r["file"]},{r.get("sha256","")},{r.get("w","")},{r.get("h","")},{r["ok"]},'
                    f'{len(r["boxes"])},{sum(1 for b in r["boxes"] if b[0]==1)},{len(r["label_errors"])}\n')
    with open(os.path.join(a.out, "d1_audit.json"), "w", encoding="utf-8") as f:
        json.dump(rep, f, indent=2)
    print(json.dumps(rep, indent=2))


if __name__ == "__main__":
    main()
