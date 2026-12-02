"""AgriNexa Feature 1 - tree-level flower counting from video (detector + IoU tracker).

For each video of a split: run the detector every --stride frames, link detections frame-to-frame
with greedy IoU matching, count tracks seen in >= min_hits sampled frames.
Ground truth = Flower count in the video file name (collector-reported; Phase 1: 96 % consistent
with image boxes). Tracker parameters are tuned on VAL videos only; TEST is run once with them.

Known limitation: the camera circles the tree, so an inflorescence that disappears behind the trunk
and reappears may be counted twice; occluded ones may be missed.

Writes <run>/count_<split>.json
Usage: C:/AgriNexaData/venv/Scripts/python.exe -I ml/feature1/count_videos.py \
         --data C:/AgriNexaData/datasets/d1_flower_v1 --run C:/AgriNexaData/runs/feature1/frcnn_mbv3_v2 \
         --videos C:/PalmVisionData/raw/d1_fruits_kalimantan/videos --names reports/phase1/d1_videos.json
"""
import argparse, csv, itertools, json, logging, os, sys
import cv2
import numpy as np
import torch

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from metrics import iou_matrix  # noqa: E402
from train import flower_label, model_from_checkpoint  # noqa: E402

log = logging.getLogger("count_videos")


@torch.no_grad()
def detect_video(model, path, stride, device, batch=8, fl=1):
    """Return list of (boxes Nx4, scores N) of Flower detections (model label fl) for every stride-th frame."""
    cap = cv2.VideoCapture(path); out, buf, k = [], [], 0
    while True:
        ok, fr = cap.read()
        if not ok:
            break
        if k % stride == 0:
            buf.append(torch.from_numpy(cv2.cvtColor(fr, cv2.COLOR_BGR2RGB)).permute(2, 0, 1).float().div(255))
        if len(buf) == batch:
            out += _run(model, buf, device, fl); buf = []
        k += 1
    if buf:
        out += _run(model, buf, device, fl)
    cap.release()
    return out


def _run(model, imgs, device, fl=1):
    with torch.autocast(device.type, dtype=torch.bfloat16, enabled=device.type == "cuda"):
        res = model([i.to(device) for i in imgs])
    out = []
    for r in res:
        k = (r["labels"] == fl).cpu()
        out.append((r["boxes"].float().cpu()[k].numpy(), r["scores"].float().cpu()[k].numpy()))
    return out


def build_tracks(dets, score_thr, iou_thr, min_hits, max_gap):
    """Link per-frame detections into tracks. Returns confirmed tracks (hits >= min_hits), each a dict
    with hits, first/last sampled-frame index and the best-scoring detection (index, box, score)."""
    tracks = []  # each: [last_box, last_seen_idx, hits, first_idx, best_score, best_idx, best_box]
    for t, (b, s) in enumerate(dets):
        keep = s >= score_thr
        b, s = b[keep], s[keep]
        alive = [i for i, tr in enumerate(tracks) if t - tr[1] <= max_gap]
        used_d, used_t = set(), set()
        if len(b) and alive:
            iou = iou_matrix(b, np.stack([tracks[i][0] for i in alive]))
            for d, j in sorted(((d, j) for d in range(len(b)) for j in range(len(alive))), key=lambda p: -iou[p]):
                if iou[d, j] < iou_thr or d in used_d or j in used_t:
                    continue
                tr = tracks[alive[j]]; tr[0], tr[1], tr[2] = b[d], t, tr[2] + 1
                if s[d] > tr[4]:
                    tr[4], tr[5], tr[6] = float(s[d]), t, b[d]
                used_d.add(d); used_t.add(j)
        for d in range(len(b)):
            if d not in used_d:
                tracks.append([b[d], t, 1, t, float(s[d]), t, b[d]])
    return [{"hits": tr[2], "first": tr[3], "last": tr[1], "best_index": tr[5], "best_box": tr[6], "best_score": tr[4]}
            for tr in tracks if tr[2] >= min_hits]


def count_tracks(dets, score_thr, iou_thr, min_hits, max_gap):
    return len(build_tracks(dets, score_thr, iou_thr, min_hits, max_gap))


def score(pairs):
    err = np.array([p - g for p, g in pairs], float); g = np.array([g for _, g in pairs])
    pres_tp = sum(1 for p, g in pairs if p > 0 and g > 0); pres_fp = sum(1 for p, g in pairs if p > 0 and g == 0)
    pres_fn = sum(1 for p, g in pairs if p == 0 and g > 0)
    return {"videos": len(pairs), "mae": float(np.abs(err).mean()), "mean_signed_error": float(err.mean()),
            "exact_count_accuracy": float(np.mean(err == 0)), "within_1_accuracy": float(np.mean(np.abs(err) <= 1)),
            "mae_flower_trees": float(np.abs(err[g > 0]).mean()) if (g > 0).any() else None,
            "tree_presence": {"tp": pres_tp, "fp": pres_fp, "fn": pres_fn,
                              "precision": pres_tp / (pres_tp + pres_fp) if pres_tp + pres_fp else 0.0,
                              "recall": pres_tp / (pres_tp + pres_fn) if pres_tp + pres_fn else 0.0}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True); ap.add_argument("--run", required=True)
    ap.add_argument("--videos", required=True); ap.add_argument("--names", required=True)
    ap.add_argument("--stride", type=int, default=5)
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    st = torch.load(os.path.join(a.run, "best.pt"), map_location="cpu", weights_only=False)
    model = model_from_checkpoint(st, device); fl = flower_label(st["config"])
    named = {v["file"]: v["name_counts"].get("Flower", 0) for v in json.load(open(a.names, encoding="utf-8"))["videos"]}
    split_vids = {}
    for r in csv.DictReader(open(os.path.join(a.data, "manifest.csv"), encoding="utf-8")):
        split_vids.setdefault(r["split"], set()).add(r["video"])

    dets = {}
    for sp in ("val", "test"):
        for i, v in enumerate(sorted(split_vids[sp])):
            dets[v] = detect_video(model, os.path.join(a.videos, v), a.stride, device, fl=fl)
            if i % 10 == 0:
                log.info("%s video %d/%d", sp, i, len(split_vids[sp]))

    grid = list(itertools.product([0.3, 0.4, 0.5, 0.6, 0.7, 0.8], [0.1, 0.2, 0.3], [2, 3, 5, 8], [2, 5, 10]))
    def run(sp, p):
        return [(count_tracks(dets[v], *p), named.get(v, 0)) for v in sorted(split_vids[sp])]
    best = min(grid, key=lambda p: score(run("val", p))["mae"])
    params = dict(zip(["score_thr", "iou_thr", "min_hits", "max_gap"], best))
    log.info("tracker params chosen on val: %s", params)
    for sp in ("val", "test"):
        pairs = run(sp, best)
        res = {"split": sp, "stride": a.stride, "params_from_val": params, "ground_truth": "Flower count in video file name",
               **score(pairs), "per_video": [{"video": v, "pred": p, "named": g} for v, (p, g) in zip(sorted(split_vids[sp]), pairs)]}
        json.dump(res, open(os.path.join(a.run, f"count_{sp}.json"), "w", encoding="utf-8"), indent=2, ensure_ascii=False)
        print(sp, json.dumps({k: v for k, v in res.items() if k != "per_video"}, indent=2))


if __name__ == "__main__":
    main()
