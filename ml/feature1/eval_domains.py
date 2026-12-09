"""AgriNexa Feature 1 - domain-separated evaluation of a Flower detector on flower_det_v5.

flower_det_v5 mixes D1 tree-video frames (far view) with Roboflow close-up photos (prefix "rf_").
A combined score hides which domain moved, so this script reports each domain on its own:
  - the threshold is chosen on that domain's VAL split only (max box F1), then applied once to its TEST split;
  - AP50 / AP50-95 are threshold-free.

Writes <run>/eval_domains.json

Usage: C:/AgriNexaData/venv/Scripts/python.exe -I ml/feature1/eval_domains.py \
         --data C:/AgriNexaData/datasets/flower_det_v5 --run C:/AgriNexaData/runs/feature1/frcnn_mbv3_v5
"""
import argparse, json, logging, os, sys
import torch

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from metrics import ap50_95, average_precision, best_f1_threshold, image_presence, pr_at_threshold  # noqa: E402
from train import FlowerDataset, collate, flower_label, model_from_checkpoint, predict  # noqa: E402

DOMAINS = {"d1": lambda name: not name.startswith("rf_"), "roboflow": lambda name: name.startswith("rf_")}


def subset(d, keep):
    return {k: v for k, v in d.items() if keep(k)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True); ap.add_argument("--run", required=True)
    ap.add_argument("--ckpt", default="best.pt"); ap.add_argument("--batch", type=int, default=4)
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    st = torch.load(os.path.join(a.run, a.ckpt), map_location="cpu", weights_only=False)
    cfg = st["config"]; fl = flower_label(cfg)
    model = model_from_checkpoint(st, device)
    load = lambda sp: torch.utils.data.DataLoader(FlowerDataset(a.data, sp, False, cfg.get("classes", "flower")), a.batch,
                                                  collate_fn=collate, num_workers=0)
    Pv, Gv = predict(model, load("val"), device, fl)
    Pt, Gt = predict(model, load("test"), device, fl)
    res = {"run": cfg["run"], "checkpoint": a.ckpt, "checkpoint_epoch": st["epoch"], "data": a.data, "domains": {}}
    for name, keep in DOMAINS.items():
        pv, gv, pt, gt = subset(Pv, keep), subset(Gv, keep), subset(Pt, keep), subset(Gt, keep)
        thr = best_f1_threshold(pv, gv)
        res["domains"][name] = {
            "threshold_from_val": thr,
            "val": {"images": len(gv), "ap50": average_precision(pv, gv, 0.5)},
            "test": {"images": len(gt), "flower_boxes": int(sum(len(g) for g in gt.values())),
                     "ap50": average_precision(pt, gt, 0.5), "ap50_95": ap50_95(pt, gt),
                     "box": pr_at_threshold(pt, gt, thr), "image": image_presence(pt, gt, thr)}}
    json.dump(res, open(os.path.join(a.run, "eval_domains.json"), "w"), indent=2, default=float)
    print(json.dumps(res, indent=2, default=float))


if __name__ == "__main__":
    main()
