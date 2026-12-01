"""AgriNexa Phase 1 close-out - map every D1 processed image back to its source video (tree).

Method
1. Decode every frame of all 440 videos (OpenCV, auto-rotation on), stretch to square like the
   publisher did, reduce to a 16x16 grayscale descriptor, z-normalise.
2. Describe each processed image the same way (plus flipped variants, because train was augmented
   with flips).
3. Cosine similarity against all frames; keep the best frame, its video, and the best score from any
   OTHER video. margin = best - best_other_video.
4. A match is "confident" when sim >= --min-sim and margin >= --min-margin.
5. Sanity check: for confident matches, compare the matched frame index with the frame number in the
   file name (independent evidence that the matching is right).

Outputs (reports/phase1): d1_video_map.csv, d1_video_map_summary.json. Dataset files are only read.

Usage: C:/AgriNexaData/venv/Scripts/python.exe -I tools/audit/d1_video_map.py \
         --images <.../processed/yolov8> --videos <.../videos> --out reports/phase1
"""
import argparse, json, logging, os, re, time
from collections import Counter, defaultdict
import cv2
import numpy as np

log = logging.getLogger("d1_video_map")
D = 16


def desc(bgr):
    g = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    g = cv2.resize(cv2.resize(g, (128, 128), interpolation=cv2.INTER_AREA), (D, D), interpolation=cv2.INTER_AREA)
    v = g.astype(np.float32).ravel(); v -= v.mean(); n = np.linalg.norm(v)
    return v / n if n > 1e-6 else v


def video_descs(videos_root, cache):
    if os.path.exists(cache):
        z = np.load(cache, allow_pickle=True); return z["X"], z["vid"], z["fidx"], list(z["names"])
    names = sorted(os.path.relpath(os.path.join(dp, f), videos_root).replace("\\", "/")
                   for dp, _, fn in os.walk(videos_root) for f in fn if f.lower().endswith(".mp4"))
    X, vid, fidx = [], [], []
    t0 = time.time()
    for vi, n in enumerate(names):
        cap = cv2.VideoCapture(os.path.join(videos_root, n)); k = 0
        while True:
            ok, fr = cap.read()
            if not ok:
                break
            X.append(desc(fr)); vid.append(vi); fidx.append(k); k += 1
        cap.release()
        if vi % 40 == 0:
            log.info("video %d/%d frames so far %d (%.0fs)", vi, len(names), len(X), time.time() - t0)
    X = np.stack(X).astype(np.float32); vid = np.array(vid, np.int32); fidx = np.array(fidx, np.int32)
    np.savez(cache, X=X, vid=vid, fidx=fidx, names=np.array(names, dtype=object))
    return X, vid, fidx, names


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--images", required=True); ap.add_argument("--videos", required=True); ap.add_argument("--out", required=True)
    ap.add_argument("--cache", default="C:/AgriNexaData/cache/d1_video_desc16.npz")
    ap.add_argument("--min-sim", type=float, default=0.95); ap.add_argument("--min-margin", type=float, default=0.02)
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    os.makedirs(os.path.dirname(a.cache), exist_ok=True); os.makedirs(a.out, exist_ok=True)
    X, vid, fidx, names = video_descs(a.videos, a.cache)
    log.info("video frames described: %d from %d videos", len(X), len(names))
    nvid = len(names)

    rows = []
    for sp in ("train", "valid", "test"):
        idir = os.path.join(a.images, sp, "images")
        files = sorted(os.listdir(idir))
        variants = 4 if sp == "train" else 1  # orig, hflip, vflip, hvflip for augmented train
        Q, meta = [], []
        for f in files:
            im = cv2.imread(os.path.join(idir, f))
            if im is None:
                log.warning("unreadable %s", f); continue
            vs = [im, cv2.flip(im, 1), cv2.flip(im, 0), cv2.flip(im, -1)][:variants]
            Q.append(np.stack([desc(v) for v in vs])); meta.append(f)
        Q = np.stack(Q)  # (N, V, D*D)
        for s in range(0, len(Q), 64):
            q = Q[s:s + 64]; nb, nv = q.shape[:2]
            S = q.reshape(nb * nv, -1) @ X.T                       # (nb*nv, frames)
            S = S.reshape(nb, nv, -1).max(1)                       # best over variants
            # best score per video
            per_vid = np.full((nb, nvid), -1.0, np.float32)
            np.maximum.at(per_vid, (np.repeat(np.arange(nb), S.shape[1]), np.tile(vid, nb)), S.ravel())
            best_frame = S.argmax(1)
            for i in range(nb):
                bf = best_frame[i]; bv = vid[bf]; pv = per_vid[i].copy(); best = pv[bv]; pv[bv] = -1
                second = pv.max(); f = meta[s + i]
                m = re.match(r"frame_(\d+)", f)
                rows.append({"split": sp, "file": f, "video_id": int(bv), "video": names[bv], "frame": int(fidx[bf]),
                             "name_frame": int(m.group(1)) if m else -1, "sim": round(float(best), 4),
                             "second_video_sim": round(float(second), 4), "margin": round(float(best - second), 4)})
            log.info("%s %d/%d", sp, min(s + 64, len(Q)), len(Q))

    conf = [r for r in rows if r["sim"] >= a.min_sim and r["margin"] >= a.min_margin]
    for r in rows:
        r["confident"] = r["sim"] >= a.min_sim and r["margin"] >= a.min_margin
    # independent sanity check: matched frame index vs frame number in file name
    agree = [abs(r["frame"] - r["name_frame"]) <= 5 for r in conf if r["name_frame"] >= 0]
    vids_by_split = defaultdict(set)
    for r in conf:
        vids_by_split[r["split"]].add(r["video_id"])
    multi = {v for v in range(nvid) if sum(v in vids_by_split[s] for s in vids_by_split) > 1}
    cross = lambda sp: sum(1 for r in conf if r["split"] == sp and r["video_id"] in vids_by_split["train"])
    flower_vid = Counter(r["video_id"] for r in conf)
    summ = {"thresholds": {"min_sim": a.min_sim, "min_margin": a.min_margin}, "descriptor": f"{D}x{D} gray, z-norm, flips for train",
            "video_frames": int(len(X)), "videos": nvid, "images": len(rows),
            "confident": {sp: sum(1 for r in conf if r["split"] == sp) for sp in ("train", "valid", "test")},
            "images_per_split": {sp: sum(1 for r in rows if r["split"] == sp) for sp in ("train", "valid", "test")},
            "sanity_frame_index_agrees_within_5": f"{sum(agree)}/{len(agree)}",
            "videos_seen_confident": len(flower_vid),
            "videos_in_more_than_one_split": len(multi),
            "valid_images_whose_video_is_in_train": cross("valid"), "test_images_whose_video_is_in_train": cross("test"),
            "sim_percentiles": {p: round(float(np.percentile([r["sim"] for r in rows], p)), 3) for p in (5, 25, 50, 75)},
            "margin_percentiles": {p: round(float(np.percentile([r["margin"] for r in rows], p)), 4) for p in (5, 25, 50, 75)}}
    with open(os.path.join(a.out, "d1_video_map.csv"), "w", encoding="utf-8") as f:
        keys = list(rows[0].keys()); f.write(",".join(keys) + "\n")
        for r in rows:
            f.write(",".join(f'"{r[k]}"' if k in ("video", "file") else str(r[k]) for k in keys) + "\n")
    json.dump(summ, open(os.path.join(a.out, "d1_video_map_summary.json"), "w", encoding="utf-8"), indent=2)
    print(json.dumps(summ, indent=2))


if __name__ == "__main__":
    main()
