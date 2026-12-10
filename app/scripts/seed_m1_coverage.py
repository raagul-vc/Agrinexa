"""Give every block of an estate recent Module 1 captures analysed by the live AI (idempotent).

Uses held-out TEST photos of the male/female dataset (flower_sex_v2, split=test; not in the detector's train/val
data either) and runs each one through the live Stage-1 detector + Stage-2 male/female classifier exactly like a
field upload. See agrinexa/m1_coverage.py for the rules. The database is backed up first.

  C:/AgriNexaData/venv/Scripts/python.exe -I app/scripts/seed_m1_coverage.py [--estate "Estate 1"] [--dry-run]
"""
from __future__ import annotations

import argparse
import csv
import sqlite3
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "app" / "backend"))

from agrinexa.config import Settings  # noqa: E402
from agrinexa.db import Base, make_engine, make_sessionmaker, migrate  # noqa: E402
from agrinexa.m1_coverage import SamplePhoto, coverage, fill_estate  # noqa: E402

SEX_MANIFEST = Path("C:/AgriNexaData/datasets/flower_sex_v2/manifest.csv")


def sample_photos(manifest: Path = SEX_MANIFEST) -> list[SamplePhoto]:
    by = defaultdict(list)
    for r in csv.DictReader(manifest.open(encoding="utf-8")):
        if r["split"] == "test":
            by[r["image"]].append(r["label"])
    return [SamplePhoto(Path(p), tuple(v)) for p, v in sorted(by.items()) if Path(p).exists()]


def backup(db_path: Path) -> Path:
    bk = db_path.with_name(f"{db_path.stem}.backup-{datetime.now():%Y%m%d-%H%M%S}-pre-m1-coverage{db_path.suffix}")
    src, dst = sqlite3.connect(db_path), sqlite3.connect(bk)
    src.backup(dst); dst.close(); src.close()
    return bk


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--estate", default="Estate 1")
    ap.add_argument("--dry-run", action="store_true", help="only print the current coverage")
    a = ap.parse_args()
    s = Settings()
    eng = make_engine(s.db_url); Base.metadata.create_all(eng); migrate(eng); sm = make_sessionmaker(eng)

    def show():
        from sqlalchemy import select
        from agrinexa.models import Estate
        with sm() as db:
            est = db.scalar(select(Estate).where(Estate.name == a.estate))
            cov = coverage(db, est.id)
        bad = sorted(k for k, v in cov.items() if not v["ok"])
        print(f"{len(cov) - len(bad)}/{len(cov)} blocks covered; missing: {bad or 'none'}")
        return bad

    if a.dry_run:
        show(); return
    db_file = Path(s.db_url.replace("sqlite:///", ""))
    if db_file.exists():
        print("backup:", backup(db_file))
    from agrinexa.inference import SexClassifier, TorchFlowerDetector
    from agrinexa.main import active_run_dir, register_model
    from agrinexa.worker import Worker
    run_dir = active_run_dir(sm, s)
    det = TorchFlowerDetector(run_dir, s.ml_dir)
    clf = SexClassifier(s.sex_model_run, s.ml_dir)
    w = Worker(sm, s, det, register_model(sm, det.info, run_dir))
    w.sex_classifier_getter = lambda: clf
    rep = fill_estate(sm, s, w.process, a.estate, sample_photos())
    print({k: v for k, v in rep.items() if k != "blocks_filled"})
    show()
    eng.dispose()


if __name__ == "__main__":
    main()
