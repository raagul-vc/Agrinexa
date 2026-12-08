"""Feature 1 inference service: wraps the trained Flower detector + video tracker.

Thresholds are NOT hard-coded: the image score threshold comes from the run's eval_test.json
(chosen on validation) and the tracker parameters from count_val.json (chosen on validation).
"""
import hashlib, json, logging, sys, threading, time
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

log = logging.getLogger("agrinexa.inference")


@dataclass
class ModelInfo:
    name: str
    checkpoint_sha256: str
    settings: dict
    metrics: dict
    status: str = "prototype"
    limitations: list = field(default_factory=list)


LIMITATIONS = [
    "Prototype: trained only on public smartphone videos of young palms (1-3 m) in Central Kalimantan, Indonesia (2023).",
    "Not validated on Malaysian or tall palms - local validation photos are still needed.",
    "Detects visible inflorescences ('flowering structures'). It does NOT tell male/female, anthesis stage, "
    "pollination success or fruit-set.",
    "Often confuses inflorescences with structures labelled 'Abnormal' in the training data (label definition under expert review).",
    "Video counts can double-count an inflorescence that disappears behind the trunk and reappears, or miss occluded ones.",
]


class FlowerDetector:
    """Interface. detect(images: list of BGR arrays) -> list of (boxes Nx4 [x1,y1,x2,y2], scores N)."""
    info: ModelInfo

    def detect(self, images):
        raise NotImplementedError


class TorchFlowerDetector(FlowerDetector):
    def __init__(self, run_dir: Path, ml_dir: Path):
        import torch
        if str(ml_dir) not in sys.path:
            sys.path.insert(0, str(ml_dir))
        from train import flower_label, model_from_checkpoint  # noqa: E402  (ml/feature1/train.py)
        ckpt = run_dir / "best.pt"
        if not ckpt.exists():
            raise FileNotFoundError(f"model checkpoint not found: {ckpt}")
        ev = json.loads((run_dir / "eval_test.json").read_text())
        cv = json.loads((run_dir / "count_val.json").read_text(encoding="utf-8"))
        ct = json.loads((run_dir / "count_test.json").read_text(encoding="utf-8"))
        self.torch = torch
        self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        st = torch.load(ckpt, map_location="cpu", weights_only=False)
        cfg = st["config"]
        self.model = model_from_checkpoint(st, self.device); self.fl = flower_label(cfg)
        self.lock = threading.Lock()
        sha = hashlib.sha256(ckpt.read_bytes()).hexdigest()
        t = ev["test"]
        named = [v["named"] for v in ct.get("per_video", [])]
        local = json.loads((run_dir / "eval_local.json").read_text()) if (run_dir / "eval_local.json").exists() else None
        self.run_dir = run_dir
        self.info = ModelInfo(
            name=f"feature1-flower-{cfg['run']}-e{st['epoch']}", checkpoint_sha256=sha,
            settings={"image_score_threshold": ev["threshold_from_val"], "tracker": cv["params_from_val"],
                      "video_stride": cv["stride"], "architecture": cfg["model"], "classes": cfg.get("classes", "flower"),
                      "augmentation": cfg.get("aug", "basic"), "input_min_size": cfg["min_size"],
                      "input_max_size": cfg["max_size"], "device": str(self.device), "run_dir": str(run_dir)},
            metrics={"source": "test split (57 unseen trees), evaluated once; thresholds chosen on validation",
                     "box_ap50": t["ap50"], "box_ap50_ci95": t["ci95_bootstrap_by_video"]["ap50"],
                     "box_precision": t["box"]["precision"], "box_recall": t["box"]["recall"], "box_f1": t["box"]["f1"],
                     "image_presence_f1": t["image"]["f1"], "image_presence_f1_ci95": t["ci95_bootstrap_by_video"]["image_f1"],
                     "tree_count_mae": ct["mae"], "tree_count_exact": ct["exact_count_accuracy"],
                     "tree_count_within_1": ct["within_1_accuracy"],
                     "baseline_always_zero_mae": round(sum(abs(n) for n in named) / len(named), 3) if named else None,
                     **({"local_holdout": local} if local else {})},
            limitations=LIMITATIONS)
        log.info("loaded %s on %s", self.info.name, self.device)

    def detect(self, images):
        torch = self.torch
        tens = [torch.from_numpy(cv2.cvtColor(im, cv2.COLOR_BGR2RGB)).permute(2, 0, 1).float().div(255).to(self.device)
                for im in images]
        with self.lock, torch.no_grad(), torch.autocast(self.device.type, dtype=torch.bfloat16,
                                                         enabled=self.device.type == "cuda"):
            out = self.model(tens)
        res = []
        for o in out:
            k = (o["labels"] == self.fl).cpu()
            res.append((o["boxes"].float().cpu()[k].numpy(), o["scores"].float().cpu()[k].numpy()))
        return res


SEX_LIMITATIONS = [
    "Beta: trained only on public Roboflow photos (Sawit Deteksi 2 v5 + hunch v1, CC BY 4.0) - ground-level, close-up "
    "smartphone photos, mostly Indonesia.",
    "The accuracy shown is from a held-out split of those same public photos. It has NOT been validated on this estate's images.",
    "On 34 crops from the D1 videos (hand-sorted, labels not expert-verified) it was right only 15 of 34 times - "
    "do not rely on it for blurry video frames or distant shots.",
    "A suggestion only: an agronomist's review label is the record. Confirmed reviews become the estate validation set.",
]


class SexClassifier:
    """Stage-2 male / female inflorescence classifier (MobileNetV3-L) over a cropped inflorescence image."""

    def __init__(self, run_dir: Path, ml_dir: Path):
        import torch
        if str(ml_dir) not in sys.path:
            sys.path.insert(0, str(ml_dir))
        from train_sex import build_classifier  # noqa: E402  (ml/feature1/train_sex.py)
        ckpt = run_dir / "best_sex.pt"
        ev = json.loads((run_dir / "eval_sex.json").read_text(encoding="utf-8"))
        st = torch.load(ckpt, map_location="cpu", weights_only=False)
        self.torch, self.classes, self.size = torch, list(st["classes"]), int(st["img_size"])
        self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        self.net = build_classifier(len(self.classes), pretrained=False)
        self.net.load_state_dict(st["model_state"]); self.net.eval().to(self.device)
        self.lock = threading.Lock()
        t, ext = ev.get("test") or {}, ev.get("external") or {}
        cm = t.get("confusion_matrix") or []
        sexof = {c: ("male" if c.startswith("male") else c) for c in self.classes}
        ok = sum(cm[i][j] for i in range(len(cm)) for j in range(len(cm)) if sexof[self.classes[i]] == sexof[self.classes[j]])
        self.info = {
            "name": f"feature1-sex-{run_dir.name}-e{st['epoch']}", "status": "beta",
            "checkpoint_sha256": hashlib.sha256(ckpt.read_bytes()).hexdigest(), "classes": self.classes,
            "metrics": {"source": "held-out test split of the public Roboflow photos (grouped by photo/video, never trained on)",
                        "test_n": t.get("n"), "accuracy": t.get("accuracy"), "macro_f1": t.get("macro_f1"),
                        "sex_level_accuracy": round(ok / t["n"], 4) if t.get("n") else None,
                        "per_class_f1": {k: v["f1"] for k, v in (t.get("per_class") or {}).items()},
                        "d1_check": {"n": ext.get("n"), "accuracy": ext.get("accuracy"),
                                     "note": "hand-sorted D1 video crops; labels not expert-verified"} if ext else None},
            "limitations": SEX_LIMITATIONS}

    def classify(self, img_bgr) -> dict:
        torch = self.torch
        x = cv2.resize(cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB), (self.size, self.size)).astype(np.float32) / 255.0
        x = (x - np.array([0.485, 0.456, 0.406], np.float32)) / np.array([0.229, 0.224, 0.225], np.float32)
        t = torch.from_numpy(x).permute(2, 0, 1).unsqueeze(0).to(self.device)
        with self.lock, torch.no_grad():
            p = torch.softmax(self.net(t), dim=1)[0].cpu().numpy()
        probs = {c: round(float(p[i]), 4) for i, c in enumerate(self.classes)}
        top = max(probs, key=probs.get)
        male = sum(v for k, v in probs.items() if k.startswith("male"))
        return {"top": top, "top_prob": probs[top], "probs": probs,
                "sex": "other" if top == "other" else ("male" if top.startswith("male") else "female"),
                "male_prob": round(male, 4), "female_prob": probs.get("female")}


def analyse_image(detector: FlowerDetector, img):
    thr = detector.info.settings["image_score_threshold"]
    b, s = detector.detect([img])[0]
    keep = s >= thr
    return [{"frame_index": 0, "box": b[i].tolist(), "score": float(s[i]), "track_hits": None}
            for i in np.flatnonzero(keep)]


def analyse_video(detector: FlowerDetector, path: str, build_tracks, batch=8):
    """Detect every `video_stride`-th frame, link with the tracker; one detection per confirmed track,
    taken from the track's best-scoring frame. Returns (detections, number_of_frames_sampled)."""
    st = detector.info.settings; stride = st["video_stride"]; p = st["tracker"]
    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        raise ValueError("video cannot be opened")
    dets, frame_ids, buf, ids, k = [], [], [], [], 0
    while True:
        ok, fr = cap.read()
        if not ok:
            break
        if k % stride == 0:
            buf.append(fr); ids.append(k)
            if len(buf) == batch:
                dets += detector.detect(buf); frame_ids += ids; buf, ids = [], []
        k += 1
    if buf:
        dets += detector.detect(buf); frame_ids += ids
    cap.release()
    tracks = build_tracks(dets, p["score_thr"], p["iou_thr"], p["min_hits"], p["max_gap"])
    out = [{"frame_index": frame_ids[t["best_index"]], "box": np.asarray(t["best_box"]).tolist(),
            "score": float(t["best_score"]), "track_hits": int(t["hits"])} for t in tracks]
    return out, len(frame_ids)


def grab_frame(path: str, index: int):
    cap = cv2.VideoCapture(path); k = 0; fr = None
    while k <= index:
        ok, fr = cap.read()
        if not ok:
            fr = None; break
        k += 1
    cap.release()
    return fr


def make_thumb(src: str, kind: str, dest, size=360, frame=None) -> bool:
    """Write a small JPEG thumbnail of a photo, or of the first frame of a video. Returns False if unreadable."""
    img = frame if frame is not None else (cv2.imread(src) if kind == "image" else grab_frame(src, 0))
    if img is None:
        return False
    h, w = img.shape[:2]; s = size / max(h, w)
    Path(dest).parent.mkdir(parents=True, exist_ok=True)
    return bool(cv2.imwrite(str(dest), cv2.resize(img, (max(1, int(w * s)), max(1, int(h * s)))), [cv2.IMWRITE_JPEG_QUALITY, 85]))


def crop_with_margin(img, box, margin=0.15):
    h, w = img.shape[:2]; x1, y1, x2, y2 = box
    mx, my = (x2 - x1) * margin, (y2 - y1) * margin
    return img[int(max(0, y1 - my)):int(min(h, y2 + my)), int(max(0, x1 - mx)):int(min(w, x2 + mx))]
