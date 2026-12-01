"""AgriNexa Feature 1 - evaluate a trained Flower detector.

1. Predict on val -> choose the score threshold that maximises box F1 (val only).
2. Predict on test (once) -> AP50, AP50-95, box P/R/F1 and image-level presence P/R/F1 at that threshold.
3. 95 % confidence intervals by bootstrap over VIDEOS (trees), because frames of a tree are correlated.
4. Error sheet: worst false positives / false negatives on test for human review.

Writes <run>/eval_test.json and <run>/errors_test.jpg

Usage: C:/AgriNexaData/venv/Scripts/python.exe -I ml/feature1/evaluate.py \
         --data C:/AgriNexaData/datasets/d1_flower_v1 --run C:/AgriNexaData/runs/feature1/frcnn_mbv3_v1
"""
import argparse, csv, json, logging, os, sys
from collections import defaultdict
import cv2
import numpy as np
import torch

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from metrics import ap50_95, average_precision, best_f1_threshold, image_presence, iou_matrix, pr_at_threshold  # noqa: E402
from train import FlowerDataset, build_model, collate, predict  # noqa: E402

log = logging.getLogger("evaluate")


def bootstrap(P, G, vid_of, thr, n=1000, seed=0):
    rnd = np.random.default_rng(seed)
    by_vid = defaultdict(list)
    for img in G:
        by_vid[vid_of[img]].append(img)
    vids = sorted(by_vid); res = defaultdict(list)
    for _ in range(n):
        pick = rnd.choice(len(vids), len(vids), replace=True)
        p2, g2 = {}, {}
        for k, i in enumerate(pick):
            for img in by_vid[vids[i]]:
                key = f"{k}/{img}"; g2[key] = G[img]
                if img in P:
                    p2[key] = P[img]
        res["ap50"].append(average_precision(p2, g2, 0.5))
        res["box_f1"].append(pr_at_threshold(p2, g2, thr)["f1"])
        res["image_f1"].append(image_presence(p2, g2, thr)["f1"])
    return {k: [round(float(np.nanpercentile(v, 2.5)), 4), round(float(np.nanpercentile(v, 97.5)), 4)] for k, v in res.items()}


def error_sheet(P, G, thr, idir, path, k=8):
    fps, fns = [], []
    for img, g in G.items():
        b, s = P.get(img, (np.zeros((0, 4)), np.zeros(0)))
        b, s = b[s >= thr], s[s >= thr]
        iou = iou_matrix(b, g)
        for i in range(len(b)):
            if not len(g) or iou[i].max() < 0.5:
                fps.append((s[i], img, b[i]))
        for j in range(len(g)):
            if not len(b) or iou[:, j].max() < 0.5:
                fns.append((0, img, g[j]))
    fps.sort(key=lambda t: -t[0]); rows = []
    for title, items, col in (("FP", fps[:k], (0, 0, 255)), ("FN", fns[:k], (0, 255, 255))):
        tiles = []
        for sc, img, bx in items:
            im = cv2.imread(os.path.join(idir, img)); x1, y1, x2, y2 = map(int, bx)
            cv2.rectangle(im, (x1, y1), (x2, y2), col, 4)
            cv2.putText(im, f"{title} {sc:.2f}" if title == "FP" else "FN", (8, 30), cv2.FONT_HERSHEY_SIMPLEX, 1, col, 2)
            tiles.append(cv2.resize(im, (176, 320)))
        while len(tiles) < k:
            tiles.append(np.zeros((320, 176, 3), np.uint8))
        rows.append(np.hstack(tiles))
    cv2.imwrite(path, np.vstack(rows))
    return len(fps), len(fns)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True); ap.add_argument("--run", required=True)
    ap.add_argument("--ckpt", default="best.pt"); ap.add_argument("--batch", type=int, default=4)
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    st = torch.load(os.path.join(a.run, a.ckpt), map_location="cpu", weights_only=False)
    cfg = st["config"]
    model = build_model(cfg["min_size"], cfg["max_size"], pretrained=False)
    model.load_state_dict(st["model"]); model.to(device)

    vid_of = {r["image"]: r["video"] for r in csv.DictReader(open(os.path.join(a.data, "manifest.csv"), encoding="utf-8"))}
    load = lambda sp: torch.utils.data.DataLoader(FlowerDataset(a.data, sp, False), a.batch, collate_fn=collate, num_workers=0)
    Pv, Gv = predict(model, load("val"), device)
    thr = best_f1_threshold(Pv, Gv)
    log.info("threshold chosen on val: %.2f", thr)
    Pt, Gt = predict(model, load("test"), device)

    res = {"run": cfg["run"], "checkpoint": a.ckpt, "checkpoint_epoch": st["epoch"], "threshold_from_val": thr,
           "val": {"ap50": average_precision(Pv, Gv, 0.5), "ap50_95": ap50_95(Pv, Gv), "box": pr_at_threshold(Pv, Gv, thr),
                   "image": image_presence(Pv, Gv, thr)},
           "test": {"images": len(Gt), "videos": len({vid_of[i] for i in Gt}), "flower_boxes": int(sum(len(g) for g in Gt.values())),
                    "ap50": average_precision(Pt, Gt, 0.5), "ap50_95": ap50_95(Pt, Gt),
                    "box": pr_at_threshold(Pt, Gt, thr), "image": image_presence(Pt, Gt, thr)}}
    res["test"]["ci95_bootstrap_by_video"] = bootstrap(Pt, Gt, vid_of, thr)
    nfp, nfn = error_sheet(Pt, Gt, thr, os.path.join(a.data, "images", "test"), os.path.join(a.run, "errors_test.jpg"))
    res["test"]["error_sheet"] = {"false_positives": nfp, "false_negatives": nfn, "file": "errors_test.jpg"}
    json.dump(res, open(os.path.join(a.run, "eval_test.json"), "w"), indent=2, default=float)
    print(json.dumps(res, indent=2, default=float))


if __name__ == "__main__":
    main()
