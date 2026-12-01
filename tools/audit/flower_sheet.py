"""AgriNexa Phase 1 - visual sample sheets of D1 'Flower' boxes (read-only on the dataset).

Writes: flower_crops.jpg (random Flower crops, padded square) and flower_frames.jpg (full frames with
Flower boxes in magenta, other classes in white).

Usage:  python -I tools/audit/flower_sheet.py --root <.../processed/yolov8> --out reports/phase1/sheets
"""
import argparse, os, random
from PIL import Image, ImageDraw

FLOWER = 1


def load(root):
    items = []
    for sp in ("train", "valid", "test"):
        for f in os.listdir(os.path.join(root, sp, "labels")):
            with open(os.path.join(root, sp, "labels", f), encoding="utf-8") as fh:
                bx = [tuple(map(float, l.split())) for l in fh if l.strip()]
            if any(int(b[0]) == FLOWER for b in bx):
                items.append((sp, f[:-4] + ".jpg", bx))
    return items


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--root", required=True); ap.add_argument("--out", required=True)
    ap.add_argument("--seed", type=int, default=7); a = ap.parse_args(); os.makedirs(a.out, exist_ok=True)
    rnd = random.Random(a.seed); items = load(a.root); rnd.shuffle(items)
    # valid/test are not augmented, prefer them for an honest look
    items.sort(key=lambda t: t[0] == "train")
    T, cols = 160, 8
    crops = []
    for sp, f, bx in items[:60]:
        im = Image.open(os.path.join(a.root, sp, "images", f)).convert("RGB")
        for b in bx:
            if int(b[0]) == FLOWER:
                c, x, y, w, h = b
                box = ((x - w / 2) * 640, (y - h / 2) * 640, (x + w / 2) * 640, (y + h / 2) * 640)
                cr = im.crop(tuple(int(v) for v in box)); cr.thumbnail((T, T))
                tile = Image.new("RGB", (T, T), (30, 30, 30)); tile.paste(cr, ((T - cr.width) // 2, (T - cr.height) // 2))
                crops.append(tile)
    crops = crops[:48]
    sheet = Image.new("RGB", (cols * T, ((len(crops) + cols - 1) // cols) * T))
    for i, t in enumerate(crops):
        sheet.paste(t, ((i % cols) * T, (i // cols) * T))
    sheet.save(os.path.join(a.out, "flower_crops.jpg"), quality=88)

    F, cols = 320, 4
    frames = Image.new("RGB", (cols * F, 3 * F))
    for i, (sp, f, bx) in enumerate(items[:12]):
        im = Image.open(os.path.join(a.root, sp, "images", f)).convert("RGB"); d = ImageDraw.Draw(im)
        for c, x, y, w, h in bx:
            d.rectangle(((x - w / 2) * 640, (y - h / 2) * 640, (x + w / 2) * 640, (y + h / 2) * 640),
                        outline=(255, 0, 255) if int(c) == FLOWER else (255, 255, 255), width=4)
        frames.paste(im.resize((F, F)), ((i % cols) * F, (i // cols) * F))
    frames.save(os.path.join(a.out, "flower_frames.jpg"), quality=88)
    print("flower images:", len(items), "crops:", len(crops))


if __name__ == "__main__":
    main()
