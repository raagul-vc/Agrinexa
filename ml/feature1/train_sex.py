"""Train a Stage-2 Male vs Female oil palm inflorescence classifier on sorted crop folders.

Expects the crop folders created by import_roboflow_flowers.py (Roboflow Sawit Deteksi 2 v5 + hunch v1):
  <dataset>/
    female/{train,val,test}/*.jpg
    male/{train,val,test}/*.jpg
    male_dead/{train,val,test}/*.jpg
    other/{train,val,test}/*.jpg

Writes <runs>/<run-name>/:
  best_sex.pt, eval_sex.json, history.csv

Usage:
  C:/AgriNexaData/venv/Scripts/python.exe -I ml/feature1/train_sex.py --classes female,male,male_dead,other
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import random
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
from PIL import Image
from torch.utils.data import DataLoader, Dataset
from torchvision import models, transforms

IMAGENET_MEAN = (0.485, 0.456, 0.406)
IMAGENET_STD = (0.229, 0.224, 0.225)


class CropSexDataset(Dataset):
    """Loads (image_path, class_idx) samples from <root>/<class>/<split>/*.jpg."""

    def __init__(self, root: Path | list[Path], split: str, classes: list[str], tfm):
        self.samples: list[tuple[Path, int]] = []
        self.counts = {c: 0 for c in classes}
        self.tfm = tfm
        for r in (root if isinstance(root, list) else [root]):
            for idx, cls_name in enumerate(classes):
                d = r / cls_name / split
                if not d.exists():
                    continue
                files = sorted(p for p in d.iterdir() if p.suffix.lower() in (".jpg", ".jpeg", ".png"))
                self.counts[cls_name] += len(files)
                for p in files:
                    self.samples.append((p, idx))

    def __len__(self) -> int:
        return len(self.samples)

    def __getitem__(self, i: int):
        p, y = self.samples[i]
        with Image.open(p) as im:
            x = self.tfm(im.convert("RGB"))
        return x, y


def build_classifier(num_classes: int, pretrained: bool = True) -> nn.Module:
    weights = models.MobileNet_V3_Large_Weights.DEFAULT if pretrained else None
    net = models.mobilenet_v3_large(weights=weights)
    in_feat = net.classifier[-1].in_features
    net.classifier[-1] = nn.Linear(in_feat, num_classes)
    return net


def eval_split(net: nn.Module, loader: DataLoader, device: torch.device, classes: list[str]) -> dict:
    net.eval()
    k = len(classes)
    cm = np.zeros((k, k), dtype=int)
    with torch.no_grad():
        for x, y in loader:
            logits = net(x.to(device))
            pred = logits.argmax(dim=1).cpu().numpy()
            for yt, yp in zip(y.numpy(), pred):
                cm[int(yt), int(yp)] += 1
    total = int(cm.sum())
    acc = float(np.trace(cm) / total) if total else 0.0
    per_class = {}
    f1s = []
    for i, name in enumerate(classes):
        tp = int(cm[i, i])
        fp = int(cm[:, i].sum() - tp)
        fn = int(cm[i, :].sum() - tp)
        prec = tp / (tp + fp) if (tp + fp) else 0.0
        rec = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) else 0.0
        f1s.append(f1)
        per_class[name] = {
            "support": int(cm[i, :].sum()),
            "precision": round(prec, 4),
            "recall": round(rec, 4),
            "f1": round(f1, 4),
        }
    return {
        "n": total,
        "accuracy": round(acc, 4),
        "macro_f1": round(float(sum(f1s) / len(f1s)) if f1s else 0.0, 4),
        "per_class": per_class,
        "confusion_matrix": cm.tolist(),
    }


def eval_external(net: nn.Module, root: Path, classes: list[str], tfm, device: torch.device, batch: int,
                  splits: tuple[str, ...] = ("train", "val", "test")) -> dict:
    """Evaluate on an independent labelled folder; also reports a sex-level score where male_dead counts as male."""
    samples = []
    for idx, c in enumerate(classes):
        for split in splits:
            d = root / c / split
            if d.is_dir():
                samples += [(p, idx) for p in sorted(d.iterdir()) if p.suffix.lower() in (".jpg", ".jpeg", ".png")]
    if not samples:
        return {"root": str(root), "n": 0}
    ds = CropSexDataset.__new__(CropSexDataset)
    ds.samples, ds.tfm, ds.counts = samples, tfm, {}
    out = eval_split(net, DataLoader(ds, batch_size=batch, shuffle=False), device, classes)
    sex = {c: ("male" if c in ("male", "male_dead") else c) for c in classes}
    cm = np.array(out["confusion_matrix"])
    ok = sum(int(cm[i, j]) for i in range(len(classes)) for j in range(len(classes)) if sex[classes[i]] == sex[classes[j]])
    out["sex_level_accuracy"] = round(ok / int(cm.sum()), 4) if cm.sum() else None
    out["root"] = str(root)
    out["splits"] = list(splits)
    return out


def _seed(s: int) -> None:
    random.seed(s)
    np.random.seed(s)
    torch.manual_seed(s)


def main() -> None:
    p = argparse.ArgumentParser(description="Train Stage-2 Male/Female flower classifier.")
    p.add_argument("--extra-data", type=Path, nargs="*", default=[],
                   help="more crop roots merged split-by-split with --data (e.g. future expert-reviewed estate crops)")
    p.add_argument("--external-splits", default="train,val,test",
                   help="which splits of --external to score (use 'test' when --external is also in --extra-data)")
    p.add_argument("--data", type=Path, default=Path(os.getenv("AGRINEXA_SEX_DATA", "C:/AgriNexaData/datasets/flower_sex_v2")))
    p.add_argument("--out", type=Path, default=Path(os.getenv("AGRINEXA_SEX_RUN", "C:/AgriNexaData/runs/feature1/sex_classifier_v1")))
    p.add_argument("--epochs", type=int, default=15)
    p.add_argument("--batch", type=int, default=16)
    p.add_argument("--lr", type=float, default=3e-4)
    p.add_argument("--img-size", type=int, default=224)
    p.add_argument("--include-other", action="store_true")
    p.add_argument("--no-pretrained", action="store_true")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--classes", default=None,
                   help="comma list of class folders, e.g. female,male,male_dead,other (overrides --include-other)")
    p.add_argument("--external", type=Path, default=None,
                   help="extra hand-labelled crop folder <dir>/<class>/<any split>/*.jpg evaluated after training (never trained on)")
    args = p.parse_args()

    _seed(args.seed)
    if args.classes:
        classes = [c.strip() for c in args.classes.split(",") if c.strip()]
    else:
        classes = ["male", "female", "other"] if args.include_other else ["male", "female"]

    train_tfm = transforms.Compose([
        transforms.RandomResizedCrop(args.img_size, scale=(0.75, 1.0)),
        transforms.RandomHorizontalFlip(),
        transforms.ColorJitter(brightness=0.25, contrast=0.25, saturation=0.2, hue=0.04),
        transforms.ToTensor(),
        transforms.Normalize(IMAGENET_MEAN, IMAGENET_STD),
    ])
    eval_tfm = transforms.Compose([
        transforms.Resize((args.img_size, args.img_size)),
        transforms.ToTensor(),
        transforms.Normalize(IMAGENET_MEAN, IMAGENET_STD),
    ])

    ds_tr = CropSexDataset([args.data, *args.extra_data], "train", classes, train_tfm)
    ds_va = CropSexDataset([args.data, *args.extra_data], "val", classes, eval_tfm)
    ds_te = CropSexDataset([args.data, *args.extra_data], "test", classes, eval_tfm)

    if len(ds_tr) < 10 or any(ds_tr.counts.get(c, 0) < 3 for c in ("male", "female")):
        raise SystemExit(
            f"Not enough sorted Male/Female training images in {args.data}. "
            f"Current train counts: {ds_tr.counts}. Build the crops with ml/feature1/import_roboflow_flowers.py first."
        )
    if len(ds_va) < 2:
        raise SystemExit(f"Need validation images in {args.data}/{{male,female}}/val (got {ds_va.counts}).")

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    net = build_classifier(len(classes), pretrained=not args.no_pretrained).to(device)

    counts = np.array([max(1, ds_tr.counts[c]) for c in classes], dtype=np.float32)
    weights = torch.tensor(counts.sum() / (len(classes) * counts), device=device)
    criterion = nn.CrossEntropyLoss(weight=weights)
    opt = torch.optim.AdamW(net.parameters(), lr=args.lr, weight_decay=1e-4)

    tr_loader = DataLoader(ds_tr, batch_size=args.batch, shuffle=True)
    va_loader = DataLoader(ds_va, batch_size=args.batch, shuffle=False)
    te_loader = DataLoader(ds_te, batch_size=args.batch, shuffle=False) if len(ds_te) else None

    args.out.mkdir(parents=True, exist_ok=True)
    best_f1, best_epoch = -1.0, 0
    history = []

    for ep in range(1, args.epochs + 1):
        net.train()
        tot_loss, n_seen = 0.0, 0
        for x, y in tr_loader:
            opt.zero_grad()
            loss = criterion(net(x.to(device)), y.to(device))
            loss.backward()
            opt.step()
            tot_loss += float(loss.item()) * len(y)
            n_seen += len(y)
        val_m = eval_split(net, va_loader, device, classes)
        row = {"epoch": ep, "train_loss": round(tot_loss / max(1, n_seen), 4), "val_acc": val_m["accuracy"], "val_macro_f1": val_m["macro_f1"]}
        history.append(row)
        print(f"epoch {ep:02d}/{args.epochs} | loss={row['train_loss']:.4f} | val_acc={row['val_acc']:.3f} | val_f1={row['val_macro_f1']:.3f}")
        if val_m["macro_f1"] >= best_f1:
            best_f1, best_epoch = val_m["macro_f1"], ep
            torch.save({
                "model_state": net.state_dict(),
                "classes": classes,
                "img_size": args.img_size,
                "arch": "mobilenet_v3_large",
                "epoch": ep,
                "val_macro_f1": best_f1,
            }, args.out / "best_sex.pt")

    ckpt = torch.load(args.out / "best_sex.pt", map_location=device, weights_only=False)
    net.load_state_dict(ckpt["model_state"])
    summary = {
        "classes": classes,
        "best_epoch": best_epoch,
        "train_counts": ds_tr.counts,
        "val_counts": ds_va.counts,
        "test_counts": ds_te.counts,
        "val": eval_split(net, va_loader, device, classes),
        "test": eval_split(net, te_loader, device, classes) if te_loader else None,
    }
    if args.external:
        summary["external"] = eval_external(net, args.external, classes, eval_tfm, device, args.batch,
                                           tuple(s.strip() for s in args.external_splits.split(",") if s.strip()))
    (args.out / "eval_sex.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    with (args.out / "history.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["epoch", "train_loss", "val_acc", "val_macro_f1"])
        w.writeheader()
        w.writerows(history)
    print(f"Saved best_sex.pt (epoch {best_epoch}, val macro_f1={best_f1:.4f}) -> {args.out}")


if __name__ == "__main__":
    main()
