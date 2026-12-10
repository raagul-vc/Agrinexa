"""Create a slim, portable deployment data directory (and optional .tar.gz) for Docker / Render.

Modes:
  * Full (`default`): DB + media + crops + active F1 (`best.pt`) & F2 Ridge runs (~146 MB)
  * Lite (`--lite`): omits `best.pt` (~72.5 MB) for Render Free 512 MB tier (`AGRINEXA_LOAD_MODEL=0`)
  * `--no-videos`: optionally skips large .mp4 uploads while retaining thumbnails & JPG photos (~9 MB)

Usage:
  C:\\AgriNexaData\\venv\\Scripts\\python.exe app\\scripts\\export_deploy_bundle.py --lite --tar
"""
from __future__ import annotations

import argparse
import shutil
import sqlite3
import sys
import tarfile
from pathlib import Path

F1_RUNTIME_FILES = (
    "best.pt", "best_sex.pt", "config.json", "eval_sex.json",
    "eval_domains.json", "eval_test.json", "count_val.json", "count_test.json", "eval_local.json",
)
F1_RUNS = ("frcnn_mbv3_v5", "sex_classifier_v2", "frcnn_mbv3_v4")
F2_RUNTIME_FILES = (
    "ridge_model.json", "eval_summary.json", "peer_curves.json",
    "ridge_annual_model.json", "phc_eval_summary.json",
)


def _rewrite_path(raw: str | None, src_data_dir: Path, target_dir: str) -> str | None:
    if not raw:
        return raw
    norm_raw = raw.replace("\\", "/")
    norm_src = src_data_dir.as_posix().rstrip("/")
    tgt = target_dir.rstrip("/")
    if norm_raw.lower().startswith(norm_src.lower() + "/"):
        return tgt + norm_raw[len(norm_src):]
    if norm_raw.lower() == norm_src.lower():
        return tgt
    return raw


def export_bundle(
    src_dir: Path,
    out_dir: Path,
    target_data_dir: str = "/data",
    lite: bool = False,
    no_videos: bool = False,
    tar_path: Path | None = None,
) -> dict:
    src_db = src_dir / "agrinexa.db"
    if not src_db.exists():
        raise FileNotFoundError(f"source database not found: {src_db}")

    out_dir.mkdir(parents=True, exist_ok=True)
    out_db = out_dir / "agrinexa.db"
    if out_db.exists():
        out_db.unlink()

    con_src = sqlite3.connect(src_db)
    con_dst = sqlite3.connect(out_db)
    con_src.backup(con_dst)
    con_src.close()

    updated_rows = 0
    for mid, run_dir in con_dst.execute("SELECT id, run_dir FROM model_versions WHERE run_dir IS NOT NULL").fetchall():
        rewritten = _rewrite_path(run_dir, src_dir, target_data_dir)
        if rewritten != run_dir:
            con_dst.execute("UPDATE model_versions SET run_dir=? WHERE id=?", (rewritten, mid))
            updated_rows += 1
    con_dst.commit()
    con_dst.close()

    for sub in ("media", "crops"):
        s = src_dir / sub
        d = out_dir / sub
        if d.exists():
            shutil.rmtree(d)
        if s.exists():
            ignore = shutil.ignore_patterns("*.mp4", "*.mov", "*.avi") if (sub == "media" and no_videos) else None
            shutil.copytree(s, d, ignore=ignore)

    for f1_run in F1_RUNS:   # live detector (v5) + previous one kept for rollback
        f1_src = src_dir / "runs" / "feature1" / f1_run
        f1_dst = out_dir / "runs" / "feature1" / f1_run
        if f1_dst.exists():
            shutil.rmtree(f1_dst)
        if f1_src.exists():
            f1_dst.mkdir(parents=True, exist_ok=True)
            for fn in F1_RUNTIME_FILES:
                if lite and fn in ("best.pt", "best_sex.pt"):
                    continue
                if (f1_src / fn).exists():
                    shutil.copy2(f1_src / fn, f1_dst / fn)

    for grp in ("feature2", "feature5"):
        g_src = src_dir / "runs" / grp
        g_dst = out_dir / "runs" / grp
        if g_dst.exists():
            shutil.rmtree(g_dst)
        if not g_src.exists():
            continue
        for run_p in g_src.iterdir():
            if not run_p.is_dir():
                continue
            r_dst = g_dst / run_p.name
            r_dst.mkdir(parents=True, exist_ok=True)
            for fn in F2_RUNTIME_FILES:
                if (run_p / fn).exists():
                    shutil.copy2(run_p / fn, r_dst / fn)

    total_mb = round(sum(p.stat().st_size for p in out_dir.rglob("*") if p.is_file()) / (1024 * 1024), 2)
    out = {
        "source": str(src_dir),
        "exported_to": str(out_dir),
        "lite": lite,
        "no_videos": no_videos,
        "target_container_data_dir": target_data_dir,
        "rewritten_model_paths": updated_rows,
        "bundle_size_mb": total_mb,
    }
    if tar_path is not None:
        tar_path.parent.mkdir(parents=True, exist_ok=True)
        with tarfile.open(tar_path, "w:gz") as tf:
            for item in out_dir.iterdir():
                tf.add(item, arcname=item.name)
        out["tar_gz"] = str(tar_path)
        out["tar_size_mb"] = round(tar_path.stat().st_size / (1024 * 1024), 2)
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default="C:/AgriNexaData")
    ap.add_argument("--out", default="C:/AgriNexaDeployData/bundle")
    ap.add_argument("--target-dir", default="/data")
    ap.add_argument("--lite", action="store_true")
    ap.add_argument("--no-videos", action="store_true")
    ap.add_argument("--tar", action="store_true")
    a = ap.parse_args()
    tar = Path(f"{a.out}.tar.gz") if a.tar else None
    print(export_bundle(Path(a.src), Path(a.out), a.target_dir, lite=a.lite, no_videos=a.no_videos, tar_path=tar))
