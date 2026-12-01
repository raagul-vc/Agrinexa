"""Unit tests for the IoU tracker in ml/feature1/count_videos.py. Run: python -I tests/test_tracker.py"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "ml", "feature1"))
import numpy as np
from count_videos import build_tracks, count_tracks


def frame(*boxes, score=0.9):
    return (np.array(boxes, float).reshape(-1, 4), np.full(len(boxes), score))


def test_one_moving_object_is_one_track():
    dets = [frame([10 + 2 * t, 10, 60 + 2 * t, 60]) for t in range(6)]
    assert count_tracks(dets, 0.5, 0.3, 3, 2) == 1


def test_two_separate_objects():
    dets = [frame([0, 0, 50, 50], [200, 200, 260, 260]) for _ in range(5)]
    assert count_tracks(dets, 0.5, 0.3, 3, 2) == 2


def test_short_flicker_not_counted():
    dets = [frame([0, 0, 50, 50])] + [frame() for _ in range(5)]
    assert count_tracks(dets, 0.5, 0.3, 2, 2) == 0


def test_gap_bridged_within_max_gap():
    dets = [frame([0, 0, 50, 50]), frame(), frame([0, 0, 50, 50]), frame([0, 0, 50, 50])]
    assert count_tracks(dets, 0.5, 0.3, 3, 2) == 1


def test_low_score_ignored():
    dets = [frame([0, 0, 50, 50], score=0.2) for _ in range(5)]
    assert count_tracks(dets, 0.5, 0.3, 2, 2) == 0


def test_build_tracks_keeps_best_detection():
    dets = [(np.array([[0, 0, 50, 50]], float), np.array([s])) for s in (0.6, 0.95, 0.7)]
    tr = build_tracks(dets, 0.5, 0.3, 3, 2)
    assert len(tr) == 1 and tr[0]["best_index"] == 1 and abs(tr[0]["best_score"] - 0.95) < 1e-9
    assert tr[0]["first"] == 0 and tr[0]["last"] == 2 and tr[0]["hits"] == 3


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("PASS", name)
