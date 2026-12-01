"""Unit tests for ml/feature1/metrics.py. Run: python -I tests/test_metrics.py  (or pytest)."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "ml", "feature1"))
import numpy as np
from metrics import average_precision, image_presence, iou_matrix, pr_at_threshold

G = {"a": [[0, 0, 10, 10]], "b": [[0, 0, 10, 10], [20, 20, 30, 30]], "c": []}


def test_iou():
    assert np.isclose(iou_matrix([[0, 0, 10, 10]], [[0, 0, 10, 10]])[0, 0], 1.0)
    assert np.isclose(iou_matrix([[0, 0, 10, 10]], [[5, 0, 15, 10]])[0, 0], 50 / 150)
    assert iou_matrix([], [[0, 0, 1, 1]]).shape == (0, 1)


def test_perfect_ap():
    P = {k: (np.array(v, float).reshape(-1, 4), np.ones(len(v))) for k, v in G.items()}
    assert np.isclose(average_precision(P, G), 1.0)


def test_no_predictions_ap_zero():
    assert average_precision({}, G) == 0.0


def test_false_positive_ranked_first_lowers_ap():
    P = {"a": (np.array([[0, 0, 10, 10]]), np.array([0.9])),
         "b": (np.array([[0, 0, 10, 10], [20, 20, 30, 30]]), np.array([0.8, 0.7])),
         "c": (np.array([[50, 50, 60, 60]]), np.array([0.95]))}
    ap = average_precision(P, G)
    assert 0.7 < ap < 1.0  # precision envelope 3/4 over full recall -> 0.75
    assert np.isclose(ap, 0.75)


def test_duplicate_detection_counts_once():
    P = {"a": (np.array([[0, 0, 10, 10], [0, 0, 10, 10]]), np.array([0.9, 0.8]))}
    r = pr_at_threshold(P, {"a": G["a"]}, 0.5)
    assert r["tp"] == 1 and r["fp"] == 1 and r["fn"] == 0


def test_image_presence():
    P = {"a": (np.array([[0, 0, 10, 10]]), np.array([0.9])), "c": (np.array([[0, 0, 1, 1]]), np.array([0.2]))}
    r = image_presence(P, G, 0.5)
    assert (r["tp"], r["fp"], r["fn"], r["tn"]) == (1, 0, 1, 1)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("PASS", name)
