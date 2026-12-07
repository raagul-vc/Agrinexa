"""Populate Estate 1 with real unseen D1 test photos and videos analysed by the live best.pt detector.

Every added capture:
- Comes strictly from the held-out D1 `test` split (`C:/AgriNexaData/datasets/d1_flower_v1/manifest.csv`),
  skipping any media whose SHA-256 is already in the database.
- Runs through `save_upload` + `TorchFlowerDetector` + `Worker.process()` (GPU/CPU) so all counts,
  bounding boxes, scores, thumbnails and crops are authentic evaluated model outputs.
- Keeps `data_class="demo"` and an explicit provenance note so sample D1 media is never confused with
  field captures of Estate 1 and never enters retraining.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import sqlite3
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "app" / "backend"))

from sqlalchemy import select  # noqa: E402

from agrinexa.config import Settings  # noqa: E402
from agrinexa.db import make_engine, make_sessionmaker  # noqa: E402
from agrinexa.inference import TorchFlowerDetector  # noqa: E402
from agrinexa.main import active_run_dir, register_model  # noqa: E402
from agrinexa.media import UploadError, save_upload  # noqa: E402
from agrinexa.models import Block, Estate, Media, Observation, Palm, User  # noqa: E402
from agrinexa.worker import Worker  # noqa: E402

PROVENANCE = "[Sample D1 test media analysed by best.pt - not an Estate 1 field capture] "
TARGET_BLOCKS = [
    "B001", "B002", "B003", "B004", "B005", "B006", "B007", "B008",
    "B009", "B010", "B011", "B012", "B028", "B029", "B030", "B031",
]


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run_seed(n_flower_imgs: int = 24, n_empty_imgs: int = 10, n_videos: int = 6) -> dict:
    settings = Settings()
    db_path = Path(settings.data_dir / "agrinexa.db")
    bk = db_path.with_name(f"{db_path.stem}.backup-{datetime.now():%Y%m%d-%H%M%S}-pre-captures{db_path.suffix}")
    src = sqlite3.connect(db_path)
    dst = sqlite3.connect(bk)
    src.backup(dst)
    dst.close()
    src.close()
    print(f"backup: {bk}")

    manifest_path = settings.base_dataset / "manifest.csv"
    test_img_dir = settings.base_dataset / "images" / "test"
    rows = [r for r in csv.DictReader(manifest_path.open(encoding="utf-8")) if r.get("split") == "test"]

    # Pick diverse trees (one representative frame per video first)
    seen_vid_pos, seen_vid_neg = set(), set()
    pos_imgs, neg_imgs, cand_vids = [], [], []
    seen_vid_file = set()
    for r in rows:
        vid_rel = r["video"]
        img_p = test_img_dir / r["image"]
        if not img_p.exists():
            continue
        nf = int(r["n_flower"])
        if nf > 0 and vid_rel not in seen_vid_pos and len(pos_imgs) < n_flower_imgs:
            seen_vid_pos.add(vid_rel)
            pos_imgs.append((img_p, vid_rel, nf))
        elif nf == 0 and vid_rel not in seen_vid_neg and len(neg_imgs) < n_empty_imgs:
            seen_vid_neg.add(vid_rel)
            neg_imgs.append((img_p, vid_rel, 0))
        if vid_rel not in seen_vid_file and ("bunga" in vid_rel.lower()):
            vp = settings.d1_videos / vid_rel
            if vp.exists() and vp.stat().st_size <= 25 * 1024 * 1024:
                seen_vid_file.add(vid_rel)
                cand_vids.append((vp, vid_rel, nf))

    # Top up pos/neg images if unique trees < target
    if len(pos_imgs) < n_flower_imgs:
        chosen = {p for p, _, _ in pos_imgs}
        for r in rows:
            img_p = test_img_dir / r["image"]
            if int(r["n_flower"]) > 0 and img_p.exists() and img_p not in chosen:
                chosen.add(img_p)
                pos_imgs.append((img_p, r["video"], int(r["n_flower"])))
                if len(pos_imgs) >= n_flower_imgs:
                    break

    cand_vids = cand_vids[:n_videos]
    selected = pos_imgs + neg_imgs + cand_vids

    engine = make_engine(settings.db_url)
    sm = make_sessionmaker(engine)
    run_dir = active_run_dir(sm, settings)
    detector = TorchFlowerDetector(run_dir, settings.ml_dir)
    mv_id = register_model(sm, detector.info, run_dir)
    worker = Worker(sm, settings, detector, mv_id)

    added_ids: list[int] = []
    skipped = 0
    with sm() as db:
        est = db.scalar(select(Estate).where(Estate.name == "Estate 1"))
        if est is None:
            raise SystemExit("Estate 1 not found")
        user = db.scalar(select(User).where(User.role.in_(("field", "admin"))).order_by(User.id))
        if user is None:
            raise SystemExit("No field/admin user found")
        blk_by_code = {b.code: b for b in db.scalars(select(Block).where(Block.estate_id == est.id))}
        blocks = [blk_by_code[c] for c in TARGET_BLOCKS if c in blk_by_code]
        have_sha = {r for r in db.scalars(select(Media.sha256))}

        anchor = date(2026, 12, 6)
        for idx, (path, vid_rel, expected_fl) in enumerate(selected):
            digest = _sha256(path)
            if digest in have_sha:
                skipped += 1
                continue
            try:
                with path.open("rb") as fh:
                    meta = save_upload(
                        fh, path.name, settings.media_dir, settings.data_dir,
                        settings.max_upload_mb * 1024 * 1024, settings.max_video_seconds,
                    )
            except UploadError as exc:
                print(f"skip {path.name}: {exc}")
                skipped += 1
                continue

            have_sha.add(meta["sha256"])
            blk = blocks[idx % len(blocks)]
            obs_date = anchor - timedelta(days=(idx * 25) // max(1, len(selected)))
            m = Media(**meta)
            db.add(m)
            db.flush()
            tag = f"P-{(idx % 24) + 1:02d}"
            palm = db.scalar(select(Palm).where(Palm.block_id == blk.id, Palm.tag == tag))
            if palm is None:
                palm = Palm(block_id=blk.id, tag=tag)
                db.add(palm)
                db.flush()
            note = f"{PROVENANCE}D1 held-out test {m.kind} (tree ref: {Path(vid_rel).stem})."
            o = Observation(
                estate_id=est.id, block_id=blk.id, palm_id=palm.id,
                observed_on=obs_date, media_id=m.id, user_id=user.id,
                data_class="demo", notes=note,
            )
            db.add(o)
            db.flush()
            added_ids.append(o.id)
        db.commit()

    # Run real detector inference sequentially (GPU)
    done_ok, det_total = 0, 0
    for oid in added_ids:
        worker.process(oid)
        with sm() as db:
            o = db.get(Observation, oid)
            if o and o.status == "done":
                done_ok += 1
                det_total += int(o.flower_count or 0)
            else:
                print(f"WARN obs {oid} status={getattr(o, 'status', None)} err={getattr(o, 'error', None)}")

    engine.dispose()
    return {"added": len(added_ids), "skipped": skipped, "done_ok": done_ok, "detections_found": det_total}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--flower-imgs", type=int, default=24)
    ap.add_argument("--empty-imgs", type=int, default=10)
    ap.add_argument("--videos", type=int, default=6)
    a = ap.parse_args()
    print(run_seed(a.flower_imgs, a.empty_imgs, a.videos))
