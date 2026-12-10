"""Feature 1 - Pollination Intelligence (prototype scope: inflorescence detection & counting + expert review)."""
import csv, io, json, re, zipfile
from datetime import date, datetime
from pathlib import Path, PurePosixPath

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from ..deps import audit, current_user, get_db, require_roles
from ..media import UploadError, save_upload
from ..models import (CAPTURE_SOURCES, REVIEW_LABELS, STAGES, Block, Detection, DetectionReview, Estate, Media, ModelVersion,
                      Observation, ObservationReview, Palm)

router = APIRouter(prefix="/api/feature1")


def sex_ratio_female_pct(male: int, female: int) -> float | None:
    """Share (%) of female flowers among sexed (male + female) inflorescences."""
    tot = male + female
    return round(female / tot * 100, 1) if tot else None


def _det_out(d: Detection, reviewer_id=None):
    mine = next((r for r in d.reviews if r.reviewer_id == reviewer_id), None) if reviewer_id else None
    return {"id": d.id, "frame_index": d.frame_index, "box": [d.x1, d.y1, d.x2, d.y2], "score": round(d.score, 4),
            "track_hits": d.track_hits, "review_count": len(d.reviews),
            "predicted_sex": d.predicted_sex, "predicted_sex_prob": round(d.predicted_sex_prob, 4) if d.predicted_sex_prob is not None else None,
            "whole_frame": bool(d.whole_frame),
            "reviews": [{"reviewer": r.reviewer.username, "label": r.label, "stage": r.stage, "image_clear": r.image_clear,
                         "notes": r.notes} for r in d.reviews],
            "my_review": {"label": mine.label, "stage": mine.stage, "image_clear": mine.image_clear, "notes": mine.notes} if mine else None}


def _obs_out(o: Observation, full=False, reviewer_id=None, db=None):
    out = {"id": o.id, "status": o.status, "error": o.error, "observed_on": o.observed_on.isoformat(),
           "estate": o.estate.name, "estate_id": o.estate_id, "block": o.block.code, "block_id": o.block_id,
           "palm": o.palm.tag if o.palm else None, "media_kind": o.media.kind, "media_name": o.media.original_name,
           "flower_count": o.flower_count, "data_class": o.data_class, "uploaded_by": o.user.username,
           "created_at": o.created_at.isoformat(), "model": o.model_version.name if o.model_version else None,
           "model_status": o.model_version.status if o.model_version else None,
           "processing_seconds": o.processing_seconds, "notes": o.notes,
           "detections_total": len(o.detections), "detections_reviewed": sum(1 for d in o.detections if d.reviews),
           "source": o.source or "upload", "device_id": o.device_id or "",
           "female_count": o.female_count, "male_count": o.male_count, "male_dead_count": o.male_dead_count,
           "sex_ratio_female_pct": (sex_ratio_female_pct((o.male_count or 0) + (o.male_dead_count or 0), o.female_count or 0)
                                    if o.female_count is not None else None),
           "sex_model": o.sex_model}
    if full:
        out["media"] = {"width": o.media.width, "height": o.media.height, "duration_s": o.media.duration_s,
                        "frames": o.media.frames, "sha256": o.media.sha256}
        out["detections"] = [_det_out(d, reviewer_id) for d in o.detections]
        revs = db.scalars(select(ObservationReview).where(ObservationReview.observation_id == o.id)).all()
        out["observation_reviews"] = [{"reviewer_id": r.reviewer_id, "missed_inflorescences": r.missed_inflorescences,
                                       "verified_count": r.verified_count, "comment": r.comment} for r in revs]
    return out


def _get_obs(db, obs_id):
    o = db.get(Observation, obs_id)
    if o is None:
        raise HTTPException(404, "observation not found")
    return o


@router.get("/model")
def model_info(request: Request, user=Depends(current_user)):
    det = request.app.state.detector
    if det is None:
        raise HTTPException(503, "model not loaded")
    i = det.info
    return {"name": i.name, "status": i.status, "checkpoint_sha256": i.checkpoint_sha256, "settings": i.settings,
            "metrics": i.metrics, "limitations": i.limitations,
            "wording": "Results are 'flowering structures detected'. They are not pollination or fruit-set predictions."}


@router.post("/observations", status_code=202)
def create_observation(request: Request, file: UploadFile = File(...), estate_id: int = Form(...), block_id: int = Form(...),
                       observed_on: date = Form(...), palm_tag: str = Form(default="", max_length=64),
                       notes: str = Form(default="", max_length=2000), source: str = Form(default="upload"),
                       device_id: str = Form(default="", max_length=64),
                       user=Depends(require_roles("worker", "admin")), db=Depends(get_db)):
    return _ingest(request, file, estate_id, block_id, observed_on, palm_tag, notes, source, device_id, user, db)


@router.post("/ingest/camera", status_code=202)
def ingest_camera(request: Request, file: UploadFile = File(...), estate_id: int = Form(...), block_id: int = Form(...),
                  source: str = Form(...), device_id: str = Form(default="", max_length=64),
                  observed_on: date | None = Form(default=None), palm_tag: str = Form(default="", max_length=64),
                  notes: str = Form(default="", max_length=2000),
                  user=Depends(require_roles("worker", "admin")), db=Depends(get_db)):
    """Field camera / Meta smart-glasses ingestion: same pipeline as an upload (Stage-1 detector -> Stage-2 sex)."""
    if source not in ("camera", "meta_glasses"):
        raise HTTPException(422, "source must be camera or meta_glasses")
    return _ingest(request, file, estate_id, block_id, observed_on or date.today(), palm_tag, notes, source, device_id, user, db)


DEVICE_SOURCES = ("camera", "meta_glasses")


def _ingest(request, file, estate_id, block_id, observed_on, palm_tag, notes, source, device_id, user, db):
    """Every analysis is tied to a saved estate, block and palm before any inference runs."""
    if source not in CAPTURE_SOURCES:
        raise HTTPException(422, f"source must be one of {', '.join(CAPTURE_SOURCES)}")
    palm_tag, device_id = (palm_tag or "").strip(), (device_id or "").strip()
    if not palm_tag:
        raise HTTPException(422, "Palm ID (palm_tag) is required before analysis")
    if source in DEVICE_SOURCES and not device_id:
        raise HTTPException(422, "Device ID is required for camera and Meta glasses captures")
    st = request.app.state
    if st.detector is None or st.worker is None:
        raise HTTPException(503, "analysis service not available")
    est = db.get(Estate, estate_id); blk = db.get(Block, block_id)
    if est is None or blk is None or blk.estate_id != est.id:
        raise HTTPException(422, "block does not belong to the selected estate")
    if observed_on > date.today():
        raise HTTPException(422, "observation date cannot be in the future")
    try:
        meta = save_upload(file.file, file.filename, st.settings.media_dir, st.settings.data_dir,
                           st.settings.max_upload_mb * 1024 * 1024, st.settings.max_video_seconds)
    except UploadError as e:
        raise HTTPException(422, str(e))
    o = _store_observation(db, user, est, blk, meta, palm_tag, observed_on, notes, source, device_id)
    db.commit()
    st.worker.submit(o.id)
    return {"id": o.id, "status": o.status}


def _store_observation(db, user, est, blk, meta, palm_tag, observed_on, notes, source, device_id, extra_audit=None):
    """Media row + palm link + queued observation + audit (caller commits and submits to the worker)."""
    m = Media(**meta); db.add(m); db.flush()
    palm = db.scalar(select(Palm).where(Palm.block_id == blk.id, Palm.tag == palm_tag))
    if palm is None:
        palm = Palm(block_id=blk.id, tag=palm_tag); db.add(palm); db.flush()
    o = Observation(estate_id=est.id, block_id=blk.id, palm_id=palm.id, observed_on=observed_on,
                    media_id=m.id, user_id=user.id, data_class=est.data_class, notes=notes.strip(),
                    source=source, device_id=device_id)
    db.add(o); db.flush()
    audit(db, user, "upload", "f1_observation", o.id, media_sha256=m.sha256, kind=m.kind, source=source,
          palm_tag=palm_tag, device_id=device_id or None, **(extra_audit or {}))
    return o


# ---------- smart batch auto-route (Meta glasses / field camera bundles) ----------
MEDIA_EXT = (".jpg", ".jpeg", ".png", ".mp4", ".mov")
MAX_BATCH_FILES = 200
_BLOCK_RE = re.compile(r"(?<![A-Za-z0-9])B[-_ ]?0*(\d{1,3})(?!\d)", re.I)
_PALM_RE = re.compile(r"(?<![A-Za-z0-9])(?:(R)[-_ ]?0*(\d{1,3})[-_ ]?)?P[-_ ]?0*(\d{1,4})(?![0-9])", re.I)
_DEVICE_RE = re.compile(r"(?<![A-Za-z0-9])((?:meta[-_]?)?glasses|cam(?:era)?|gopro|dev(?:ice)?)[-_ ]?(\d{1,4}|[A-Za-z]\d{1,3})(?![A-Za-z0-9])", re.I)


def parse_route(name: str) -> dict:
    """Block code / palm tag / device id from a file name and its folders.

    Examples: 'B001_R12-P07.jpg' -> B001, R12-P07;  'B005/P14.jpg' -> B005, P14;
    'B012-R03-P02_glasses07.jpg' -> B012, R03-P02, glasses07. The file name wins over folder names."""
    parts = [p for p in PurePosixPath(name.replace("\\", "/")).parts if p not in ("", "/")]
    if not parts:
        return {"block_code": None, "palm_tag": None, "device_id": None}
    stem = Path(parts[-1]).stem
    segs = [stem] + list(reversed(parts[:-1]))      # file name first, then the closest folder outwards
    block = palm = device = None
    for seg in segs:
        if device is None and (m := _DEVICE_RE.search(seg)):
            device = (m.group(1) + m.group(2)).lower().replace("_", "").replace("-", "")
            seg = seg[:m.start()] + " " + seg[m.end():]
        if block is None and (m := _BLOCK_RE.search(seg)):
            block = f"B{int(m.group(1)):03d}"
            seg = seg[:m.start()] + " " + seg[m.end():]
        if palm is None and (m := _PALM_RE.search(seg)):
            palm = (f"R{int(m.group(2)):02d}-" if m.group(1) else "") + f"P{int(m.group(3)):02d}"
    return {"block_code": block, "palm_tag": palm, "device_id": device}


def _exif_date(path) -> date | None:
    """DateTimeOriginal from a photo's EXIF, if present."""
    try:
        from PIL import Image
        with Image.open(path) as im:
            ex = im.getexif()
            raw = ex.get_ifd(0x8769).get(0x9003) or ex.get(0x0132)
        return datetime.strptime(str(raw)[:19], "%Y:%m:%d %H:%M:%S").date() if raw else None
    except Exception:  # noqa: BLE001 - EXIF is optional
        return None


def _route_files(est_blocks: dict, names: list[str], overrides: dict, source: str, default_device: str) -> list[dict]:
    out = []
    for n in names:
        auto = parse_route(n)
        ov = overrides.get(n) or {}
        code = (ov.get("block_code") or auto["block_code"] or "").strip().upper()
        palm = (ov.get("palm_tag") or auto["palm_tag"] or "").strip()
        device = (ov.get("device_id") or auto["device_id"] or default_device or "").strip()
        blk = est_blocks.get(code)
        missing = []
        if blk is None:
            missing.append("block" if not code else f"block {code} not in this estate")
        if not palm:
            missing.append("palm ID")
        if source in DEVICE_SOURCES and not device:
            missing.append("device ID")
        out.append({"name": n, "block_code": code or None, "block_id": blk.id if blk else None, "palm_tag": palm or None,
                    "device_id": device or None, "auto": {k: v for k, v in auto.items() if v},
                    "matched": not missing, "missing": missing})
    return out


class BatchPreviewIn(BaseModel):
    estate_id: int
    names: list[str] = Field(max_length=MAX_BATCH_FILES)
    source: str = "meta_glasses"
    device_id: str = ""


@router.post("/ingest/batch/preview")
def batch_preview(body: BatchPreviewIn, user=Depends(require_roles("worker", "admin")), db=Depends(get_db)):
    """Auto-routing preview: what block / palm / device each file name maps to. Nothing is stored."""
    est = db.get(Estate, body.estate_id)
    if est is None:
        raise HTTPException(404, "estate not found")
    blocks = {b.code.upper(): b for b in db.scalars(select(Block).where(Block.estate_id == est.id))}
    return {"files": _route_files(blocks, body.names, {}, body.source, body.device_id.strip())}


@router.post("/ingest/batch", status_code=202)
def ingest_batch(request: Request, files: list[UploadFile] = File(...), estate_id: int = Form(...),
                 source: str = Form(default="meta_glasses"), device_id: str = Form(default="", max_length=64),
                 observed_on: date | None = Form(default=None), notes: str = Form(default="", max_length=2000),
                 routes: str = Form(default="{}"), use_exif_date: bool = Form(default=True),
                 user=Depends(require_roles("worker", "admin")), db=Depends(get_db)):
    """Many photos / videos (or .zip bundles) at once. Each file is routed to its block + palm from its name
    (or an explicit override in `routes`); if ANY file is missing a block or palm ID nothing is stored (422)."""
    if source not in CAPTURE_SOURCES:
        raise HTTPException(422, f"source must be one of {', '.join(CAPTURE_SOURCES)}")
    st = request.app.state
    if st.detector is None or st.worker is None:
        raise HTTPException(503, "analysis service not available")
    est = db.get(Estate, estate_id)
    if est is None:
        raise HTTPException(422, "estate not found")
    when = observed_on or date.today()
    if when > date.today():
        raise HTTPException(422, "observation date cannot be in the future")
    try:
        overrides = json.loads(routes or "{}")
        assert isinstance(overrides, dict)
    except Exception:  # noqa: BLE001
        raise HTTPException(422, "routes must be a JSON object {file name: {block_code, palm_tag, device_id}}")
    max_bytes = st.settings.max_upload_mb * 1024 * 1024
    entries = []   # (name, opener)
    zips = []
    try:
        for f in files:
            fname = f.filename or ""
            if fname.lower().endswith(".zip"):
                try:
                    zf = zipfile.ZipFile(f.file)
                except zipfile.BadZipFile:
                    raise HTTPException(422, f"{fname}: not a readable .zip file")
                zips.append(zf)
                for info in zf.infolist():
                    n = info.filename
                    if info.is_dir() or n.startswith("__MACOSX/") or PurePosixPath(n).name.startswith("."):
                        continue
                    if not n.lower().endswith(MEDIA_EXT):
                        continue
                    if info.file_size > max_bytes:
                        raise HTTPException(422, f"{n}: larger than {st.settings.max_upload_mb} MB")
                    entries.append((n, (lambda zf=zf, n=n: zf.open(n))))
            elif fname.lower().endswith(MEDIA_EXT):
                entries.append((fname, (lambda f=f: f.file)))
            else:
                raise HTTPException(422, f"{fname}: use JPG, PNG, MP4, MOV or a .zip of them")
        if not entries:
            raise HTTPException(422, "no photos or videos found in the upload")
        if len(entries) > MAX_BATCH_FILES:
            raise HTTPException(422, f"up to {MAX_BATCH_FILES} files per batch")
        names = [n for n, _ in entries]
        if len(set(names)) != len(names):
            raise HTTPException(422, "two files have the same name - rename one so each file routes on its own")
        blocks = {b.code.upper(): b for b in db.scalars(select(Block).where(Block.estate_id == est.id))}
        routed = _route_files(blocks, names, overrides, source, device_id.strip())
        bad = [r for r in routed if not r["matched"]]
        if bad:
            listed = "; ".join(f"{r['name']} ({', '.join(r['missing'])})" for r in bad[:5])
            raise HTTPException(422, f"{len(bad)} file(s) need a block / palm ID before analysis: {listed}"
                                     + (f" and {len(bad) - 5} more" if len(bad) > 5 else ""))
        saved = []
        try:
            for (n, opener), r in zip(entries, routed):
                fh = opener()
                try:
                    meta = save_upload(fh, PurePosixPath(n).name, st.settings.media_dir, st.settings.data_dir,
                                       max_bytes, st.settings.max_video_seconds)
                finally:
                    if isinstance(fh, zipfile.ZipExtFile):
                        fh.close()
                saved.append((meta, r))
        except UploadError as e:
            for meta, _ in saved:
                (st.settings.data_dir / meta["path"]).unlink(missing_ok=True)
            raise HTTPException(422, f"{n}: {e}")
    finally:
        for zf in zips:
            zf.close()
    created = []
    for meta, r in saved:
        day = when
        if use_exif_date and observed_on is None and meta["kind"] == "image":
            ex = _exif_date(st.settings.data_dir / meta["path"])
            if ex is not None and ex <= date.today():
                day = ex
        o = _store_observation(db, user, est, blocks[r["block_code"]], meta, r["palm_tag"], day, notes, source,
                               r["device_id"] or "", {"batch": True, "file": r["name"]})
        created.append({"id": o.id, "name": r["name"], "block": r["block_code"], "palm": r["palm_tag"],
                        "device_id": r["device_id"], "observed_on": day.isoformat()})
    db.commit()
    for c in created:
        st.worker.submit(c["id"])
    return {"count": len(created), "observations": created}



@router.get("/observations")
def list_observations(estate_id: int | None = None, block_id: int | None = None, status: str | None = None,
                      palm: str | None = Query(default=None, max_length=64),
                      limit: int = Query(default=100, ge=1, le=500), user=Depends(current_user), db=Depends(get_db)):
    q = select(Observation).order_by(Observation.id.desc()).limit(limit)
    if palm:
        q = q.join(Palm, Observation.palm_id == Palm.id).where(Palm.tag.ilike(f"%{palm}%"))
    if estate_id:
        q = q.where(Observation.estate_id == estate_id)
    if block_id:
        q = q.where(Observation.block_id == block_id)
    if status:
        q = q.where(Observation.status == status)
    return [_obs_out(o) for o in db.scalars(q)]


@router.get("/observations/{obs_id}")
def get_observation(obs_id: int, user=Depends(current_user), db=Depends(get_db)):
    return _obs_out(_get_obs(db, obs_id), full=True, reviewer_id=user.id, db=db)


@router.get("/observations/{obs_id}/media")
def get_media(obs_id: int, request: Request, user=Depends(current_user), db=Depends(get_db)):
    o = _get_obs(db, obs_id)
    return FileResponse(request.app.state.settings.data_dir / o.media.path)


@router.get("/observations/{obs_id}/thumb")
def get_thumb(obs_id: int, request: Request, user=Depends(current_user), db=Depends(get_db)):
    o = _get_obs(db, obs_id)
    s = request.app.state.settings
    p = s.crop_dir / str(o.id) / "thumb.jpg"
    if not p.exists():  # created on demand for observations analysed before thumbnails existed
        from ..inference import make_thumb
        if not make_thumb(str(s.data_dir / o.media.path), o.media.kind, p):
            raise HTTPException(404, "thumbnail not available")
    return FileResponse(p, media_type="image/jpeg")


@router.get("/dashboard")
def dashboard(estate_id: int | None = None, weeks: int = Query(default=12, ge=1, le=104),
              user=Depends(current_user), db=Depends(get_db)):
    """Aggregates for the Feature 1 dashboard (measured / detected values only - no predictions)."""
    from datetime import timedelta
    from ..models_census import InflorescenceTag
    base = select(Observation)
    if estate_id:
        base = base.where(Observation.estate_id == estate_id)
    obs = db.scalars(base).all()
    done = [o for o in obs if o.status == "done"]
    det_q = select(Detection).join(Observation).where(Observation.status == "done")
    if estate_id:
        det_q = det_q.where(Observation.estate_id == estate_id)
    dets = db.scalars(det_q).all()
    by_block = {}
    for o in done:
        r = by_block.setdefault(o.block_id, {"block_id": o.block_id, "block": o.block.code, "estate": o.estate.name,
                                             "observations": 0, "flowering_structures": 0})
        r["observations"] += 1; r["flowering_structures"] += o.flower_count or 0
    for r in by_block.values():
        r["mean_per_observation"] = round(r["flowering_structures"] / r["observations"], 2)
    today = date.today(); start = today - timedelta(days=today.weekday()) - timedelta(weeks=weeks - 1)
    weekly = [{"week_start": (start + timedelta(weeks=i)).isoformat(), "observations": 0, "flowering_structures": 0} for i in range(weeks)]
    for o in done:
        i = (o.observed_on - start).days // 7
        if 0 <= i < weeks:
            weekly[i]["observations"] += 1; weekly[i]["flowering_structures"] += o.flower_count or 0
    tags = [t for t in db.scalars(select(InflorescenceTag)).all() if not estate_id or t.palm.block.estate_id == estate_id]
    wps = [v.weevils_per_spikelet for t in tags for v in t.visits if v.stage == "anthesis" and v.weevils_per_spikelet is not None]
    fs = [t.bunch.fruit_set_pct for t in tags if t.bunch and t.bunch.fruit_set_pct is not None]
    recent = sorted(obs, key=lambda o: o.id, reverse=True)[:6]
    male_tags = sum(t.sex == "male" for t in tags)
    female_tags = sum(t.sex == "female" for t in tags)
    return {
        "kpis": {"observations": len(done), "flowering_structures": sum(o.flower_count or 0 for o in done),
                 "palms_observed": len({o.palm_id for o in done if o.palm_id}), "blocks_covered": len(by_block),
                 "pending_reviews": sum(1 for d in dets if not d.reviews), "reviewed_detections": sum(1 for d in dets if d.reviews),
                 "in_progress": sum(1 for o in obs if o.status in ("queued", "processing")),
                 "failed": sum(1 for o in obs if o.status == "failed")},
        "by_block": sorted(by_block.values(), key=lambda r: (r["estate"], r["block"])),
        "weekly": weekly,
        "census": {"male_tags": male_tags, "female_tags": female_tags,
                   "sex_ratio_female_pct": sex_ratio_female_pct(male_tags, female_tags),
                   "visits": sum(len(t.visits) for t in tags), "weevil_counts": len(wps),
                   "mean_weevils_per_spikelet": round(sum(wps) / len(wps), 2) if wps else None,
                   "bunch_analyses": len(fs), "mean_fruit_set_pct": round(sum(fs) / len(fs), 1) if fs else None},
        "data_classes": sorted({o.data_class for o in obs}),
        "recent": [_obs_out(o) for o in recent],
    }


@router.get("/block-summary")
def block_summary(estate_id: int, days: int | None = Query(default=None, ge=1, le=3650),
                  user=Depends(current_user), db=Depends(get_db)):
    """One row per block of the estate (including blocks without data) for the estate map layers.
    Values are detected / measured only; a block without data returns nulls, never zeros."""
    from datetime import timedelta
    from ..models_census import InflorescenceTag
    est = db.get(Estate, estate_id)
    if est is None:
        raise HTTPException(404, "estate not found")
    since = date.today() - timedelta(days=days) if days else None
    rows = []
    for b in sorted(est.blocks, key=lambda x: x.code):
        q = select(Observation).where(Observation.block_id == b.id).order_by(Observation.observed_on.desc(), Observation.id.desc())
        if since:
            q = q.where(Observation.observed_on >= since)
        obs = db.scalars(q).all(); done = [o for o in obs if o.status == "done"]
        pending = sum(1 for o in done for d in o.detections if not d.reviews)
        tags = db.scalars(select(InflorescenceTag).join(Palm).where(Palm.block_id == b.id)).all()
        wps = [v.weevils_per_spikelet for t in tags for v in t.visits if v.stage == "anthesis" and v.weevils_per_spikelet is not None
               and (not since or v.visit_date >= since)]
        fs = [t.bunch.fruit_set_pct for t in tags if t.bunch and t.bunch.fruit_set_pct is not None and (not since or t.bunch.harvest_date >= since)]
        infl = sum(o.flower_count or 0 for o in done)
        mt = sum(t.sex == "male" for t in tags)
        ft = sum(t.sex == "female" for t in tags)
        rows.append({"block_id": b.id, "code": b.code, "planting_year": b.planting_year, "area_ha": b.area_ha,
                     "observations": len(done), "inflorescences": infl if done else None,
                     "per_observation": round(infl / len(done), 2) if done else None,
                     "palms_observed": len({o.palm_id for o in done if o.palm_id}),
                     "pending_reviews": pending if done else None, "in_progress": sum(1 for o in obs if o.status in ("queued", "processing")),
                     "last_observed": done[0].observed_on.isoformat() if done else None,
                     "latest_observation_ids": [o.id for o in done[:4]],
                     "male_tags": mt, "female_tags": ft,
                     "sex_ratio_female_pct": sex_ratio_female_pct(mt, ft),
                     "weevils_per_spikelet": round(sum(wps) / len(wps), 2) if wps else None, "weevil_counts": len(wps),
                     "fruit_set_pct": round(sum(fs) / len(fs), 1) if fs else None, "bunch_analyses": len(fs)})
    return {"estate": {"id": est.id, "name": est.name, "data_class": est.data_class, "has_location": est.latitude is not None},
            "days": days, "layout": "schematic", "blocks": rows}


@router.get("/sex-model")
def sex_model(request: Request, user=Depends(current_user)):
    clf = getattr(request.app.state, "sex_classifier", None)
    if clf is None:
        raise HTTPException(503, "male/female classifier not loaded")
    return clf.info


def _sex_clf(request: Request):
    clf = getattr(request.app.state, "sex_classifier", None)
    if clf is None:
        raise HTTPException(503, "male/female classifier not loaded")
    return clf


def _classify_saved_path(request: Request, rel_path: str, missing_msg: str) -> dict:
    """Run the loaded Beta sex classifier on an image file under settings.data_dir."""
    import cv2
    clf = _sex_clf(request)
    img = cv2.imread(str(request.app.state.settings.data_dir / rel_path))
    if img is None:
        raise HTTPException(404, missing_msg)
    return {**clf.classify(img), "model": clf.info["name"], "status": clf.info["status"]}


@router.get("/detections/{det_id}/sex")
def detection_sex(det_id: int, request: Request, user=Depends(current_user), db=Depends(get_db)):
    """Beta suggestion for one detected inflorescence crop. Read-only: nothing is stored."""
    d = db.get(Detection, det_id)
    if d is None:
        raise HTTPException(404, "detection not found")
    return {"detection_id": det_id, **_classify_saved_path(request, d.crop_path, "crop image missing")}


@router.get("/observations/{obs_id}/sex")
def observation_sex(obs_id: int, request: Request, user=Depends(current_user), db=Depends(get_db)):
    """Beta close-up suggestion on the full photo (used when Stage-1 canopy detector finds 0 boxes)."""
    o = _get_obs(db, obs_id)
    if o.media.kind != "image":
        raise HTTPException(409, "whole-observation sex check supports photos only")
    if o.status != "done":
        raise HTTPException(409, "observation is not analysed yet")
    return {"observation_id": obs_id, **_classify_saved_path(request, o.media.path, "observation image missing")}


@router.post("/sex-classify")
def sex_classify(user=Depends(current_user)):
    """Retired: one-off checks were never saved. Every analysis now goes through a capture with Estate, Block and
    Palm ID (POST /observations), so its results are stored automatically."""
    raise HTTPException(410, "One-off checks are retired - upload through New capture with a Palm ID so results are saved")


@router.get("/detections/{det_id}/crop")
def get_crop(det_id: int, request: Request, user=Depends(current_user), db=Depends(get_db)):
    d = db.get(Detection, det_id)
    if d is None:
        raise HTTPException(404, "detection not found")
    return FileResponse(request.app.state.settings.data_dir / d.crop_path, media_type="image/jpeg")


@router.post("/observations/{obs_id}/reprocess", status_code=202)
def reprocess(obs_id: int, request: Request, admin=Depends(require_roles("admin")), db=Depends(get_db)):
    o = _get_obs(db, obs_id)
    if o.status not in ("failed", "done"):
        raise HTTPException(409, f"observation is {o.status}")
    if db.scalar(select(func.count(DetectionReview.id)).join(Detection).where(Detection.observation_id == o.id)):
        raise HTTPException(409, "observation already has expert reviews - reprocessing would discard them")
    o.status = "queued"; audit(db, admin, "reprocess", "f1_observation", o.id); db.commit()
    request.app.state.worker.submit(o.id)
    return {"id": o.id, "status": "queued"}


# ---------- expert review ----------
class DetectionReviewIn(BaseModel):
    label: str
    stage: str | None = None
    image_clear: bool = True
    notes: str = Field(default="", max_length=2000)


class ObservationReviewIn(BaseModel):
    missed_inflorescences: int = Field(default=0, ge=0, le=100)
    verified_count: int | None = Field(default=None, ge=0, le=100)
    comment: str = Field(default="", max_length=2000)


@router.get("/review-queue")
def review_queue(limit: int = Query(default=24, ge=1, le=100), user=Depends(require_roles("agronomist", "admin")),
                 db=Depends(get_db)):
    mine = select(DetectionReview.detection_id).where(DetectionReview.reviewer_id == user.id)
    q = (select(Detection).join(Observation).where(Observation.status == "done", Detection.id.not_in(mine))
         .order_by(Detection.id).limit(limit))
    out = []
    for d in db.scalars(q):
        o = d.observation
        out.append(_det_out(d) | {"observation_id": o.id, "estate": o.estate.name, "block": o.block.code,
                                  "palm": o.palm.tag if o.palm else None, "observed_on": o.observed_on.isoformat()})
    remaining = db.scalar(select(func.count(Detection.id)).join(Observation)
                          .where(Observation.status == "done", Detection.id.not_in(mine)))
    return {"remaining": remaining, "items": out, "labels": REVIEW_LABELS, "stages": STAGES}


@router.put("/detections/{det_id}/review")
def review_detection(det_id: int, body: DetectionReviewIn, user=Depends(require_roles("agronomist", "admin")),
                     db=Depends(get_db)):
    if body.label not in REVIEW_LABELS:
        raise HTTPException(422, f"label must be one of {REVIEW_LABELS}")
    if body.stage is not None and body.stage not in STAGES:
        raise HTTPException(422, f"stage must be one of {STAGES}")
    if db.get(Detection, det_id) is None:
        raise HTTPException(404, "detection not found")
    r = db.scalar(select(DetectionReview).where(DetectionReview.detection_id == det_id, DetectionReview.reviewer_id == user.id))
    if r is None:
        r = DetectionReview(detection_id=det_id, reviewer_id=user.id, label=body.label); db.add(r)
    r.label, r.stage, r.image_clear, r.notes = body.label, body.stage, body.image_clear, body.notes
    audit(db, user, "review_detection", "f1_detection", det_id, label=body.label); db.commit()
    return {"ok": True}


@router.put("/observations/{obs_id}/review")
def review_observation(obs_id: int, body: ObservationReviewIn, user=Depends(require_roles("agronomist", "admin")),
                       db=Depends(get_db)):
    o = _get_obs(db, obs_id)
    if o.status != "done":
        raise HTTPException(409, "observation is not analysed yet")
    r = db.scalar(select(ObservationReview).where(ObservationReview.observation_id == obs_id,
                                                   ObservationReview.reviewer_id == user.id))
    if r is None:
        r = ObservationReview(observation_id=obs_id, reviewer_id=user.id); db.add(r)
    r.missed_inflorescences, r.verified_count, r.comment = body.missed_inflorescences, body.verified_count, body.comment
    audit(db, user, "review_observation", "f1_observation", obs_id); db.commit()
    return {"ok": True}


# ---------- summaries / export ----------
@router.get("/summary")
def summary(user=Depends(current_user), db=Depends(get_db)):
    rows = db.execute(
        select(Estate.name, Block.code, Observation.data_class, func.count(Observation.id),
               func.sum(Observation.flower_count), func.max(Observation.observed_on))
        .join(Block, Observation.block_id == Block.id).join(Estate, Observation.estate_id == Estate.id)
        .where(Observation.status == "done").group_by(Estate.name, Block.code, Observation.data_class)
        .order_by(Estate.name, Block.code)).all()
    det_total = db.scalar(select(func.count(Detection.id))) or 0
    det_reviewed = db.scalar(select(func.count(func.distinct(DetectionReview.detection_id)))) or 0
    return {"blocks": [{"estate": e, "block": b, "data_class": dc, "observations": n, "flowering_structures": int(s or 0),
                        "mean_per_observation": round((s or 0) / n, 2) if n else None, "last_observed": str(last)}
                       for e, b, dc, n, s, last in rows],
            "detections_total": det_total, "detections_reviewed": det_reviewed,
            "status_counts": dict(db.execute(select(Observation.status, func.count(Observation.id)).group_by(Observation.status)).all())}


@router.get("/export/reviews.csv")
def export_reviews(admin=Depends(require_roles("admin")), db=Depends(get_db)):
    buf = io.StringIO(); w = csv.writer(buf)
    w.writerow(["detection_id", "observation_id", "estate", "block", "palm", "observed_on", "data_class", "media_sha256",
                "frame_index", "x1", "y1", "x2", "y2", "model_score", "reviewer", "label", "stage", "image_clear", "notes"])
    q = select(DetectionReview).join(Detection).order_by(Detection.id)
    for r in db.scalars(q):
        d = db.get(Detection, r.detection_id); o = d.observation
        w.writerow([d.id, o.id, o.estate.name, o.block.code, o.palm.tag if o.palm else "", o.observed_on, o.data_class,
                    o.media.sha256, d.frame_index, round(d.x1, 1), round(d.y1, 1), round(d.x2, 1), round(d.y2, 1),
                    round(d.score, 4), r.reviewer.username, r.label, r.stage or "", r.image_clear, r.notes])
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": "attachment; filename=feature1_reviews.csv"})
