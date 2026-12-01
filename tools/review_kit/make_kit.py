"""Build the offline agronomist review kit for Feature 1 label definitions.

Samples numbered crops of D1 'Flower' and 'Abnormal' boxes (whole dataset, fixed seed), mixes them in
random order (so the reviewer is not biased by the current label), and writes:
  sheets/sheet_XX.jpg   numbered crops (with a context thumbnail of the full frame)
  review_form.csv       one row per crop: id, sheet, the expert's answer columns (empty)
  --key (default reports/review_kit/answer_key.csv): id -> current dataset label + source,
                        written outside the kit folder so it is never sent to the reviewer

Usage: C:/AgriNexaData/venv/Scripts/python.exe -I tools/review_kit/make_kit.py \
         --data C:/AgriNexaData/datasets/d1_flower_v1 --out docs/agronomist_review_kit --per-class 40
"""
import argparse, csv, os, random
import cv2
import numpy as np

CLASSES = {1: "Flower", 0: "Abnormal"}
TILE_W, TILE_H, PER_SHEET, COLS = 300, 300, 12, 4


def collect(data):
    items = {c: [] for c in CLASSES}
    for sp in ("train", "val", "test"):
        d = os.path.join(data, "labels_all", sp)
        for f in sorted(os.listdir(d)):
            for line in open(os.path.join(d, f), encoding="utf-8"):
                p = line.split()
                if p and int(p[0]) in CLASSES:
                    items[int(p[0])].append((sp, f[:-4] + ".jpg", tuple(map(float, p[1:]))))
    return items


def tile(img, box, idx):
    h, w = img.shape[:2]; x, y, bw, bh = box
    x1, y1, x2, y2 = int((x - bw / 2) * w), int((y - bh / 2) * h), int((x + bw / 2) * w), int((y + bh / 2) * h)
    crop = img[max(0, y1):y2, max(0, x1):x2]
    t = np.full((TILE_H + 40, TILE_W + 90, 3), 255, np.uint8)
    s = min(TILE_W / crop.shape[1], TILE_H / crop.shape[0])
    c = cv2.resize(crop, (max(1, int(crop.shape[1] * s)), max(1, int(crop.shape[0] * s))))
    t[40:40 + c.shape[0], :c.shape[1]] = c
    ctx = img.copy(); cv2.rectangle(ctx, (x1, y1), (x2, y2), (0, 0, 255), 6)
    ctx = cv2.resize(ctx, (84, int(84 * h / w)))
    t[40:40 + ctx.shape[0], TILE_W + 4:TILE_W + 4 + ctx.shape[1]] = ctx
    cv2.putText(t, f"#{idx}", (6, 30), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 0, 0), 2)
    return t


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True); ap.add_argument("--out", required=True)
    ap.add_argument("--per-class", type=int, default=40); ap.add_argument("--seed", type=int, default=11)
    ap.add_argument("--key", default="reports/review_kit/answer_key.csv")
    a = ap.parse_args()
    rnd = random.Random(a.seed)
    items = collect(a.data)
    picked = []
    for c, lst in items.items():
        rnd.shuffle(lst)
        picked += [(c, *it) for it in lst[:a.per_class]]
    rnd.shuffle(picked)
    os.makedirs(os.path.join(a.out, "sheets"), exist_ok=True)
    form = open(os.path.join(a.out, "review_form.csv"), "w", newline="", encoding="utf-8")
    os.makedirs(os.path.dirname(os.path.abspath(a.key)), exist_ok=True)
    key = open(a.key, "w", newline="", encoding="utf-8")  # kept OUTSIDE the kit folder sent to the reviewer
    fw, kw = csv.writer(form), csv.writer(key)
    fw.writerow(["id", "sheet", "what_is_it (male_inflorescence / female_inflorescence / young_bunch / "
                 "abnormal_bunch / dried_or_rotten_inflorescence / not_sure / other)", "stage_if_inflorescence "
                 "(pre_anthesis / anthesis / post_anthesis / not_sure)", "image_clear_enough (yes / no)", "notes"])
    kw.writerow(["id", "dataset_label", "split", "image", "x", "y", "w", "h"])
    tiles = []
    for i, (c, sp, img, box) in enumerate(picked, 1):
        im = cv2.imread(os.path.join(a.data, "images", sp, img))
        tiles.append(tile(im, box, i))
        sheet = (i - 1) // PER_SHEET + 1
        fw.writerow([i, f"sheet_{sheet:02d}.jpg", "", "", "", ""])
        kw.writerow([i, CLASSES[c], sp, img, *box])
    for s in range(0, len(tiles), PER_SHEET):
        chunk = tiles[s:s + PER_SHEET]
        while len(chunk) % COLS:
            chunk.append(np.full_like(tiles[0], 255))
        rows = [np.hstack(chunk[r:r + COLS]) for r in range(0, len(chunk), COLS)]
        cv2.imwrite(os.path.join(a.out, "sheets", f"sheet_{s // PER_SHEET + 1:02d}.jpg"), np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 90])
    form.close(); key.close()
    print(f"{len(picked)} crops, {(len(picked) + PER_SHEET - 1) // PER_SHEET} sheets ->", a.out)


if __name__ == "__main__":
    main()
