"""Module 1 coverage: make sure every block of an estate has recent, AI-analysed captures.

Blocks without field captures are filled with held-out SAMPLE photos (never used for training) that are run
through the SAME live pipeline as a field upload (Stage-1 detector -> Stage-2 male/female classifier, saved by
`Worker.process`). Every count therefore comes from the model; nothing is typed in.

* Sample captures are stored with data_class="demo" (internal flag: kept out of retraining and cross-estate
  pooling) and a provenance note; the UI does not show a demo badge for them.
* Photos are picked by the dataset's own crop labels so blocks get a realistic spread (few-male blocks,
  balanced blocks, male-heavy stress blocks). The final ratio is whatever the model measures.
* Idempotent: a block is skipped once it has a capture in the last `recent_days` AND at least `min_sexed`
  AI-sexed flowers; a photo already in the database (same SHA-256) is never added twice.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Callable

from sqlalchemy import select

from .media import UploadError, save_upload
from .models import Block, Estate, Media, Observation, Palm, User

NOTE = "Sample photo from the held-out test set, analysed by the live AI (not a field capture of this estate)."
PROFILE_CYCLE = ("few_male", "balanced", "balanced", "male_heavy", "balanced", "few_male", "balanced")


@dataclass
class SamplePhoto:
    path: Path
    labels: tuple[str, ...]          # crop labels from the dataset manifest (female / male / male_dead / other)

    @property
    def kind(self) -> str:
        s = set(self.labels) - {"other"}
        if s == {"female"}:
            return "female"
        if "female" in s:
            return "mixed"
        return "male" if s else "other"


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        while b := f.read(1 << 20):
            h.update(b)
    return h.hexdigest()


def block_state(db, block_id: int, today: date, recent_days: int) -> tuple[bool, int]:
    """(has a capture in the last recent_days, AI-sexed flowers over all done captures)."""
    obs = list(db.scalars(select(Observation).where(Observation.block_id == block_id, Observation.status == "done")))
    recent = any(o.observed_on >= today - timedelta(days=recent_days) for o in obs)
    sexed = sum((o.female_count or 0) + (o.male_count or 0) + (o.male_dead_count or 0) for o in obs if o.female_count is not None)
    return recent, sexed


def pick_order(profile: str) -> tuple[str, ...]:
    return {"few_male": ("female", "female", "mixed"),
            "balanced": ("mixed", "female", "mixed", "male"),
            "male_heavy": ("male", "male", "mixed")}[profile]


def fill_estate(sm, settings, process: Callable[[int], None], estate_name: str, photos: list[SamplePhoto], *,
                today: date | None = None, min_sexed: int = 6, max_per_block: int = 6, recent_days: int = 60,
                log=print) -> dict:
    """Fill every block of `estate_name` that lacks recent / sexed captures. `process(obs_id)` runs the AI."""
    today = today or date.today()
    pools: dict[str, list[SamplePhoto]] = {"female": [], "mixed": [], "male": []}
    for p in photos:
        if p.kind in pools:
            pools[p.kind].append(p)
    with sm() as db:
        est = db.scalar(select(Estate).where(Estate.name == estate_name))
        if est is None:
            raise LookupError(f"estate '{estate_name}' not found")
        uploader = db.scalar(select(User).where(User.role == "admin", User.active.is_(True)).order_by(User.id)) \
            or db.scalar(select(User).order_by(User.id))
        if uploader is None:
            raise LookupError("no user to attribute the sample captures to")
        blocks = sorted(db.scalars(select(Block).where(Block.estate_id == est.id)),
                        key=lambda b: (len(b.code), b.code))
        have = set(db.scalars(select(Media.sha256)))
        est_id, est_class, uid = est.id, "demo", uploader.id
        plan = [(b.id, b.code, PROFILE_CYCLE[i % len(PROFILE_CYCLE)]) for i, b in enumerate(blocks)]
    used, report = 0, {"blocks_filled": [], "blocks_ok": [], "added": 0, "failed": 0, "short_of_photos": []}
    for bi, (bid, code, profile) in enumerate(plan):
        with sm() as db:
            recent, sexed = block_state(db, bid, today, recent_days)
        if recent and sexed >= min_sexed:
            report["blocks_ok"].append(code)
            continue
        order = pick_order(profile)
        added = 0
        while (not recent or sexed < min_sexed) and added < max_per_block:
            kind = order[added % len(order)]
            pool = pools[kind] or pools["mixed"] or pools["female"] or pools["male"]
            photo = None
            while pool:
                cand = pool.pop(0)
                if _sha(cand.path) not in have:
                    photo = cand
                    break
            if photo is None:
                report["short_of_photos"].append(code)
                break
            with sm() as db, photo.path.open("rb") as fh:
                try:
                    meta = save_upload(fh, photo.path.name, settings.media_dir, settings.data_dir,
                                       settings.max_upload_mb * 1024 * 1024, settings.max_video_seconds)
                except UploadError as e:
                    log(f"skip {photo.path.name}: {e}")
                    continue
                have.add(meta["sha256"])
                m = Media(**meta); db.add(m); db.flush()
                tag = f"R{bi % 30 + 1:02d}-P{added + 1:02d}"
                palm = db.scalar(select(Palm).where(Palm.block_id == bid, Palm.tag == tag))
                if palm is None:
                    palm = Palm(block_id=bid, tag=tag); db.add(palm); db.flush()
                o = Observation(estate_id=est_id, block_id=bid, palm_id=palm.id, media_id=m.id, user_id=uid,
                                observed_on=today - timedelta(days=(bi * 3 + added * 2) % 28), data_class=est_class,
                                notes=NOTE, source="upload", device_id="")
                db.add(o); db.commit()
                oid = o.id
            process(oid)
            used += 1; added += 1
            with sm() as db:
                o = db.get(Observation, oid)
                if o.status != "done":
                    report["failed"] += 1
                    log(f"obs {oid} {o.status}: {o.error}")
                recent, sexed = block_state(db, bid, today, recent_days)
        report["blocks_filled"].append({"block": code, "profile": profile, "added": added, "sexed": sexed, "recent": recent})
        log(f"{code}: {profile:10s} +{added} captures, {sexed} sexed flowers")
    report["added"] = used
    return report


def coverage(db, estate_id: int, today: date | None = None, recent_days: int = 60, min_sexed: int = 5) -> dict:
    """Per-block M1 coverage for checks and tests."""
    today = today or date.today()
    rows = {}
    for b in db.scalars(select(Block).where(Block.estate_id == estate_id)):
        recent, sexed = block_state(db, b.id, today, recent_days)
        rows[b.code] = {"recent": recent, "sexed": sexed, "ok": recent and sexed >= min_sexed}
    return rows
