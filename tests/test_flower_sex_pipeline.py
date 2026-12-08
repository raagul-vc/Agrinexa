"""Tests for the Module 1 Male/Female crop extraction, sorting store, and Stage-2 classifier trainer."""
from __future__ import annotations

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
