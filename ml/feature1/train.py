"""AgriNexa Feature 1 - train the Flower detector (torchvision Faster R-CNN, MobileNetV3-Large FPN).

* Starts from torchvision's COCO-pretrained weights (BSD-3 code), new 2-class head (background, Flower).
* Train split only for learning; val split for model selection (AP50); test is NOT touched here.
* Augmentation (train only): horizontal flip, brightness/contrast jitter.
* bf16 autocast, rpn_score_thresh=0 (see build_model), gradient-norm clipping at 10,
  non-finite batches skipped and logged (stop after 20).

Writes to <runs>/<run_name>/: config.json, history.csv, best.pt, last.pt, train.log

Usage: C:/AgriNexaData/venv/Scripts/python.exe -I ml/feature1/train.py \
         --data C:/AgriNexaData/datasets/d1_flower_v1 --runs C:/AgriNexaData/runs/feature1 --epochs 20
"""
import argparse, csv, json, logging, os, random, sys, time
from datetime import datetime, timezone
import numpy as np
import torch
import torchvision
from torchvision.io import decode_jpeg, read_file
from torchvision.models.detection import fasterrcnn_mobilenet_v3_large_fpn, FasterRCNN_MobileNet_V3_Large_FPN_Weights
from torchvision.models.detection.faster_rcnn import FastRCNNPredictor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from metrics import average_precision, ap50_95  # noqa: E402

log = logging.getLogger("train")
AMP = True  # bf16 autocast; the NaNs in runs v1-v3 were caused by rpn_score_thresh, not precision


class FlowerDataset(torch.utils.data.Dataset):
    def __init__(self, root, split, train):
        self.idir = os.path.join(root, "images", split); self.ldir = os.path.join(root, "labels", split)
        self.files = sorted(os.listdir(self.idir)); self.train = train

    def __len__(self):
        return len(self.files)

    def boxes(self, i, w, h):
        out = []
        with open(os.path.join(self.ldir, self.files[i][:-4] + ".txt"), encoding="utf-8") as f:
            for line in f:
                p = line.split()
                if len(p) == 5:
                    _, x, y, bw, bh = map(float, p)
                    out.append([(x - bw / 2) * w, (y - bh / 2) * h, (x + bw / 2) * w, (y + bh / 2) * h])
        b = torch.tensor(out, dtype=torch.float32).reshape(-1, 4)
        b[:, 0::2] = b[:, 0::2].clamp(0, w); b[:, 1::2] = b[:, 1::2].clamp(0, h)
        return b[(b[:, 2] - b[:, 0] > 1) & (b[:, 3] - b[:, 1] > 1)]

    def __getitem__(self, i):
        img = decode_jpeg(read_file(os.path.join(self.idir, self.files[i]))).float() / 255.0
        _, h, w = img.shape
        b = self.boxes(i, w, h)
        if self.train:
            if random.random() < 0.5:
                img = img.flip(-1); b = b[:, [2, 1, 0, 3]]; b[:, [0, 2]] = w - b[:, [0, 2]]
            if random.random() < 0.5:
                img = ((img - img.mean()) * random.uniform(0.8, 1.2) + img.mean() * random.uniform(0.8, 1.2)).clamp(0, 1)
        return img, {"boxes": b, "labels": torch.ones(len(b), dtype=torch.int64)}, self.files[i]


def collate(batch):
    return tuple(zip(*batch))


def build_model(min_size, max_size, pretrained=True):
    weights = FasterRCNN_MobileNet_V3_Large_FPN_Weights.COCO_V1 if pretrained else None
    # rpn_score_thresh=0.0: torchvision's default 0.05 for this model removes ALL proposals on
    # flower-free batches once objectness is confident, giving an empty ROI batch -> NaN loss (runs v1-v3).
    m = fasterrcnn_mobilenet_v3_large_fpn(weights=weights, min_size=min_size, max_size=max_size, rpn_score_thresh=0.0)
    m.roi_heads.box_predictor = FastRCNNPredictor(m.roi_heads.box_predictor.cls_score.in_features, 2)
    m.roi_heads.score_thresh = 0.01  # keep low-score boxes so AP is computed over the full curve
    return m


@torch.no_grad()
def predict(model, loader, device):
    model.eval(); P, G = {}, {}
    for imgs, tg, names in loader:
        with torch.autocast(device.type, dtype=torch.bfloat16, enabled=AMP and device.type == "cuda"):
            out = model([i.to(device) for i in imgs])
        for o, t, n in zip(out, tg, names):
            P[n] = (o["boxes"].float().cpu().numpy(), o["scores"].float().cpu().numpy())
            G[n] = t["boxes"].numpy()
    return P, G


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True); ap.add_argument("--runs", required=True)
    ap.add_argument("--run-name", default=None); ap.add_argument("--epochs", type=int, default=20)
    ap.add_argument("--batch", type=int, default=4); ap.add_argument("--lr", type=float, default=0.005)
    ap.add_argument("--min-size", type=int, default=512); ap.add_argument("--max-size", type=int, default=928)
    ap.add_argument("--workers", type=int, default=2); ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args()

    name = a.run_name or datetime.now().strftime("frcnn_mbv3_%Y%m%d_%H%M%S")
    out = os.path.join(a.runs, name)
    if os.path.exists(out):
        raise SystemExit(f"run folder exists: {out}")
    os.makedirs(out)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[logging.FileHandler(os.path.join(out, "train.log"), encoding="utf-8"), logging.StreamHandler()])
    random.seed(a.seed); np.random.seed(a.seed); torch.manual_seed(a.seed)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    if device.type != "cuda":
        log.warning("CUDA not available - training on CPU will be very slow")
    card = json.load(open(os.path.join(a.data, "dataset_card.json"), encoding="utf-8"))
    cfg = {**vars(a), "run": name, "device": str(device), "gpu": torch.cuda.get_device_name(0) if device.type == "cuda" else None,
           "torch": torch.__version__, "torchvision": torchvision.__version__, "model": "fasterrcnn_mobilenet_v3_large_fpn (COCO_V1 init)",
           "dataset": card["dataset"], "dataset_created": card["created_utc"], "started_utc": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    json.dump(cfg, open(os.path.join(out, "config.json"), "w"), indent=2)

    tr = FlowerDataset(a.data, "train", True); va = FlowerDataset(a.data, "val", False)
    tl = torch.utils.data.DataLoader(tr, a.batch, shuffle=True, num_workers=a.workers, collate_fn=collate, persistent_workers=a.workers > 0)
    vl = torch.utils.data.DataLoader(va, a.batch, shuffle=False, num_workers=a.workers, collate_fn=collate, persistent_workers=a.workers > 0)
    log.info("train %d images, val %d images", len(tr), len(va))

    model = build_model(a.min_size, a.max_size).to(device)
    params = [p for p in model.parameters() if p.requires_grad]
    opt = torch.optim.SGD(params, lr=a.lr, momentum=0.9, weight_decay=1e-4)
    steps = a.epochs * len(tl); warm = min(500, len(tl))
    sched = torch.optim.lr_scheduler.LambdaLR(opt, lambda s: min(1.0, (s + 1) / warm) * 0.5 * (1 + np.cos(np.pi * min(s, steps) / steps)))
    skipped = 0  # batches skipped because of a non-finite loss (logged)

    hist = open(os.path.join(out, "history.csv"), "w", newline=""); hw = csv.writer(hist)
    hw.writerow(["epoch", "loss", "val_ap50", "val_ap50_95", "seconds"]); best = -1.0
    for ep in range(1, a.epochs + 1):
        model.train(); t0 = time.time(); tot, n = 0.0, 0
        for imgs, tg, names in tl:
            imgs = [i.to(device) for i in imgs]; tg = [{k: v.to(device) for k, v in t.items()} for t in tg]
            with torch.autocast(device.type, dtype=torch.bfloat16, enabled=AMP and device.type == "cuda"):
                losses = model(imgs, tg)
            loss = sum(v.float() for v in losses.values())
            if not torch.isfinite(loss):
                skipped += 1
                log.warning("non-finite loss (%s) at epoch %d, batch skipped: %s", {k: float(v) for k, v in losses.items()}, ep, names)
                if skipped > 20:
                    log.error("too many non-finite losses - stopping"); raise SystemExit(1)
                opt.zero_grad(set_to_none=True); sched.step(); continue
            opt.zero_grad(set_to_none=True); loss.backward()
            torch.nn.utils.clip_grad_norm_(params, 10.0); opt.step(); sched.step()
            tot += loss.item(); n += 1
        P, G = predict(model, vl, device)
        ap50, apm = average_precision(P, G, 0.5), ap50_95(P, G)
        sec = round(time.time() - t0); hw.writerow([ep, round(tot / n, 4), round(ap50, 4), round(apm, 4), sec]); hist.flush()
        log.info("epoch %d/%d loss %.4f val AP50 %.4f AP50-95 %.4f (%ds)", ep, a.epochs, tot / n, ap50, apm, sec)
        state = {"model": model.state_dict(), "epoch": ep, "val_ap50": ap50, "val_ap50_95": apm, "config": cfg}
        torch.save(state, os.path.join(out, "last.pt"))
        if ap50 > best:
            best = ap50; torch.save(state, os.path.join(out, "best.pt")); log.info("new best (val AP50 %.4f)", ap50)
    hist.close()
    log.info("done. best val AP50 %.4f. Test split NOT evaluated here - use evaluate.py", best)


if __name__ == "__main__":
    main()
