"""Tests for the Module 1 Male/Female crop extraction, sorting store, and Stage-2 classifier trainer."""
from __future__ import annotations

import csv
import json
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
ML_F1 = ROOT / "ml" / "feature1"
if str(ML_F1) not in sys.path:
    sys.path.insert(0, str(ML_F1))

from extract_flower_crops import ensure_class_dirs, extract_d1_crops, write_manifest  # noqa: E402
from sort_sex_tool import DatasetStore  # noqa: E402


def _make_img(path: Path, color: tuple[int, int, int]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    img = np.full((64, 64, 3), color, dtype=np.uint8)
    cv2.imwrite(str(path), img)


def test_extract_and_sort_store_preserves_labels(tmp_path: Path) -> None:
    d1 = tmp_path / "d1"
    _make_img(d1 / "images" / "train" / "img1.jpg", (20, 200, 220))
    lbl = d1 / "labels" / "train" / "img1.txt"
    lbl.parent.mkdir(parents=True, exist_ok=True)
    lbl.write_text("0 0.5 0.5 0.5 0.5\n", encoding="utf-8")
    (d1 / "manifest.csv").write_text(
        "split,image,video,frame,width,height,n_flower,n_all,align,src_split,src_file,flip_variant,sha256\n"
        "train,img1.jpg,vidA.mp4,10,64,64,1,1,1.0,train,f.jpg,0,abc\n",
        encoding="utf-8",
    )

    out = tmp_path / "sex_ds"
    ensure_class_dirs(out)
    rows = extract_d1_crops(d1, out, pad=0.1)
    write_manifest(out, rows)
    assert len(rows) == 1
    assert (out / "unsorted" / "train" / "d1_train_img1_b0.jpg").is_file()

    store = DatasetStore(out)
    st = store.state()
    assert st["counts"]["unsorted"] == 1
    assert store.set_label("d1_train_img1_b0", "male")
    assert (out / "male" / "train" / "d1_train_img1_b0.jpg").is_file()
    assert not (out / "unsorted" / "train" / "d1_train_img1_b0.jpg").exists()

    # Re-running extraction keeps already-sorted items in male/
    rows2 = extract_d1_crops(d1, out, pad=0.1)
    assert rows2[0]["label"] == "male"
    assert (out / "male" / "train" / "d1_train_img1_b0.jpg").is_file()

    assert store.undo()
    assert (out / "unsorted" / "train" / "d1_train_img1_b0.jpg").is_file()


def test_train_sex_smoke(tmp_path: Path) -> None:
    ds = tmp_path / "sex_ds"
    for sp, n in (("train", 6), ("val", 2), ("test", 2)):
        for i in range(n):
            _make_img(ds / "male" / sp / f"m_{i}.jpg", (30, 210, 230))
            _make_img(ds / "female" / sp / f"f_{i}.jpg", (30, 60, 140))

    run_dir = tmp_path / "run_sex"
    res = subprocess.run(
        [
            sys.executable, "-I", str(ML_F1 / "train_sex.py"),
            "--data", str(ds), "--out", str(run_dir),
            "--epochs", "2", "--batch", "4", "--img-size", "64", "--no-pretrained",
        ],
        capture_output=True, text=True, check=False,
    )
    assert res.returncode == 0, res.stderr + res.stdout
    assert (run_dir / "best_sex.pt").is_file()
    ev = json.loads((run_dir / "eval_sex.json").read_text(encoding="utf-8"))
    assert ev["classes"] == ["male", "female"]
    assert ev["val"]["accuracy"] >= 0.5
    assert ev["test"]["n"] == 4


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


def test_sort_store_reconciles_manifest_with_disk(tmp_path: Path) -> None:
    root = tmp_path / "ds"
    _make_img(root / "female" / "train" / "c1.jpg", (10, 10, 10))      # moved on disk, manifest still says unsorted
    _make_img(root / "unsorted" / "val" / "c2.jpg", (20, 20, 20))
    with (root / "manifest.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["crop_id", "split", "label", "rel_path"])
        w.writeheader()
        w.writerow({"crop_id": "c1", "split": "train", "label": "unsorted", "rel_path": "unsorted/train/c1.jpg"})
        w.writerow({"crop_id": "c2", "split": "val", "label": "unsorted", "rel_path": "unsorted/val/c2.jpg"})
    st = DatasetStore(root).state()
    assert st["counts"] == {"unsorted": 1, "male": 0, "female": 1, "other": 0}
    assert st["next"]["crop_id"] == "c2"
    rows = list(csv.DictReader((root / "manifest.csv").open(encoding="utf-8")))
    assert rows[0]["label"] == "female" and rows[0]["rel_path"] == "female/train/c1.jpg"
