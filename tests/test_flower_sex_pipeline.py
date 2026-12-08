"""Tests for the Stage-2 Male/Female crop importer (Roboflow Sawit Deteksi 2 + hunch exports)."""
from __future__ import annotations

import csv
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
ML_F1 = ROOT / "ml" / "feature1"
if str(ML_F1) not in sys.path:
    sys.path.insert(0, str(ML_F1))


def _rf_export(root: Path, files: dict[str, tuple[np.ndarray, list[str]]], split: str = "train") -> None:
    """Minimal Roboflow YOLOv8 export: data.yaml + <split>/images + <split>/labels."""
    from import_roboflow_flowers import SOURCE_NAMES
    root.mkdir(parents=True, exist_ok=True)
    (root / "data.yaml").write_text("nc: 5\nnames: [" + ", ".join(f"'{n}'" for n in SOURCE_NAMES) + "]\n", encoding="utf-8")
    for name, (img, lines) in files.items():
        (root / split / "images").mkdir(parents=True, exist_ok=True)
        (root / split / "labels").mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(root / split / "images" / f"{name}.jpg"), img)
        (root / split / "labels" / f"{name}.txt").write_text("\n".join(lines), encoding="utf-8")


def test_roboflow_import_groups_duplicates_and_maps_classes(tmp_path: Path) -> None:
    from import_roboflow_flowers import build, parse_label_line

    # polygon and box formats both give a normalised bounding box
    assert parse_label_line("0 0.1 0.2 0.5 0.2 0.3 0.6") == (0, 0.1, 0.2, 0.5, 0.6)
    assert parse_label_line("2 0.5 0.5 0.2 0.4") == (2, 0.4, 0.3, 0.6, 0.7)

    rng = np.random.default_rng(0)
    a = rng.integers(0, 255, (128, 128, 3), dtype=np.uint8)
    b = rng.integers(0, 255, (128, 128, 3), dtype=np.uint8)
    poly_f = "0 0.1 0.1 0.6 0.1 0.6 0.6 0.1 0.6"
    box_m = "1 0.5 0.5 0.5 0.5"
    _rf_export(tmp_path / "s1", {"photoA_jpg.rf.aaa": (a, [poly_f, box_m]), "photoB_jpg.rf.bbb": (b, ["2 0.5 0.5 0.6 0.6"])})
    # second source re-uses photoA (same pixels, different suffix) and ships an augmented copy of photoB
    _rf_export(tmp_path / "s2", {"photoA_jpg.rf.ccc": (a.copy(), [poly_f]),
                                 "photoB_jpg.rf.ddd": (np.ascontiguousarray(b[:, ::-1]), ["2 0.5 0.5 0.6 0.6", "4 0.5 0.5 0.3 0.3"])},
               split="valid")
    s = build([tmp_path / "s1", tmp_path / "s2"], tmp_path / "out")

    assert s["input_images"] == 4 and s["groups"] == 2          # stem + pixel grouping
    assert s["stats"]["dropped_pixel_duplicate"] == 1           # photoA copy removed
    rows = list(csv.DictReader((tmp_path / "out" / "manifest.csv").open(encoding="utf-8")))
    assert {r["label"] for r in rows} >= {"female", "male", "male_dead"}
    for g in {r["group"] for r in rows}:                        # a group never spans two splits
        assert len({r["split"] for r in rows if r["group"] == g}) == 1
    for r in rows:
        assert (tmp_path / "out" / r["crop_path"]).exists()
    try:
        build([tmp_path / "s1"], tmp_path / "out")
        raise AssertionError("must refuse to overwrite a non-empty output")
    except SystemExit:
        pass
