"""AgriNexa Feature 1 - detection metrics (no external dependencies beyond numpy).

Single-class detection:
  * average_precision(preds, gts, iou_thr): all-point interpolated AP (VOC/COCO style, no 101-point
    sampling), greedy matching by descending score, each GT matched at most once.
  * pr_at_threshold(...): precision / recall / F1 for detections with score >= threshold.
Boxes are [x1, y1, x2, y2] in pixels. preds: {image_id: (boxes Nx4, scores N)}, gts: {image_id: boxes Mx4}.
"""
import numpy as np


def iou_matrix(a, b):
    a = np.asarray(a, float).reshape(-1, 4); b = np.asarray(b, float).reshape(-1, 4)
    if len(a) == 0 or len(b) == 0:
        return np.zeros((len(a), len(b)))
    x1 = np.maximum(a[:, None, 0], b[None, :, 0]); y1 = np.maximum(a[:, None, 1], b[None, :, 1])
    x2 = np.minimum(a[:, None, 2], b[None, :, 2]); y2 = np.minimum(a[:, None, 3], b[None, :, 3])
    inter = np.clip(x2 - x1, 0, None) * np.clip(y2 - y1, 0, None)
    aa = (a[:, 2] - a[:, 0]) * (a[:, 3] - a[:, 1]); ab = (b[:, 2] - b[:, 0]) * (b[:, 3] - b[:, 1])
    return inter / np.maximum(aa[:, None] + ab[None, :] - inter, 1e-9)


def _match(preds, gts, iou_thr, min_score=-np.inf):
    """Return (scores, is_tp) over all detections and the total number of GT boxes."""
    scores, tps, n_gt = [], [], 0
    for img in set(gts) | set(preds):
        g = np.asarray(gts.get(img, np.zeros((0, 4))), float).reshape(-1, 4); n_gt += len(g)
        b, s = preds.get(img, (np.zeros((0, 4)), np.zeros(0)))
        b = np.asarray(b, float).reshape(-1, 4); s = np.asarray(s, float)
        keep = s >= min_score; b, s = b[keep], s[keep]
        order = np.argsort(-s); b, s = b[order], s[order]
        used = np.zeros(len(g), bool); ious = iou_matrix(b, g)
        for i in range(len(b)):
            j = -1
            if len(g):
                cand = np.where(~used, ious[i], -1); j = int(cand.argmax())
                if cand[j] < iou_thr:
                    j = -1
            if j >= 0:
                used[j] = True
            scores.append(s[i]); tps.append(j >= 0)
    return np.array(scores), np.array(tps, bool), n_gt


def average_precision(preds, gts, iou_thr=0.5):
    scores, tp, n_gt = _match(preds, gts, iou_thr)
    if n_gt == 0:
        return float("nan")
    if len(scores) == 0:
        return 0.0
    o = np.argsort(-scores, kind="stable"); tp = tp[o]
    ctp = np.cumsum(tp); cfp = np.cumsum(~tp)
    rec = ctp / n_gt; prec = ctp / np.maximum(ctp + cfp, 1e-9)
    mrec = np.concatenate([[0], rec, [1]]); mpre = np.concatenate([[1], prec, [0]])
    mpre = np.maximum.accumulate(mpre[::-1])[::-1]
    idx = np.where(mrec[1:] != mrec[:-1])[0]
    return float(np.sum((mrec[idx + 1] - mrec[idx]) * mpre[idx + 1]))


def ap50_95(preds, gts):
    return float(np.mean([average_precision(preds, gts, t) for t in np.arange(0.5, 0.96, 0.05)]))


def pr_at_threshold(preds, gts, score_thr, iou_thr=0.5):
    scores, tp, n_gt = _match(preds, gts, iou_thr, min_score=score_thr)
    t = int(tp.sum()); fp = int((~tp).sum()); fn = n_gt - t
    p = t / (t + fp) if t + fp else 0.0; r = t / n_gt if n_gt else 0.0
    return {"tp": t, "fp": fp, "fn": fn, "precision": p, "recall": r, "f1": 2 * p * r / (p + r) if p + r else 0.0}


def best_f1_threshold(preds, gts, iou_thr=0.5):
    """Score threshold maximising F1 (to be chosen on VALIDATION only)."""
    best = (0.0, 0.5)
    for thr in np.arange(0.05, 0.96, 0.05):
        f = pr_at_threshold(preds, gts, thr, iou_thr)["f1"]
        if f > best[0]:
            best = (f, float(round(thr, 2)))
    return best[1]


def image_presence(preds, gts, score_thr):
    """Image-level 'flower present' precision / recall / F1."""
    tp = fp = fn = tn = 0
    for img in set(gts) | set(preds):
        has = len(np.asarray(gts.get(img, np.zeros((0, 4)))).reshape(-1, 4)) > 0
        b, s = preds.get(img, (np.zeros((0, 4)), np.zeros(0)))
        det = bool(np.any(np.asarray(s) >= score_thr))
        tp += has and det; fp += det and not has; fn += has and not det; tn += not has and not det
    p = tp / (tp + fp) if tp + fp else 0.0; r = tp / (tp + fn) if tp + fn else 0.0
    return {"tp": tp, "fp": fp, "fn": fn, "tn": tn, "precision": p, "recall": r, "f1": 2 * p * r / (p + r) if p + r else 0.0}
