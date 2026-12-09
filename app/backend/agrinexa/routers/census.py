"""Feature 1 field census API - records measured ground truth (no predictions)."""
import csv, io, statistics
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ..deps import audit, current_user, get_db, require_roles
from ..models import Block, Estate, Observation, Palm
from ..models_census import SEXES, TAG_STATUS, VISIT_STAGES, BunchAnalysis, InflorescenceTag, InflorescenceVisit

router = APIRouter(prefix="/api/feature1/census")
WRITERS = ("worker", "manager", "agronomist", "admin")


def _not_future(d: date, what: str):
    if d > date.today():
        raise HTTPException(422, f"{what} cannot be in the future")


class TagIn(BaseModel):
    estate_id: int
    block_id: int
    palm_tag: str = Field(min_length=1, max_length=64)
    tag_code: str = Field(min_length=1, max_length=64)
    sex: str
    first_seen: date
    notes: str = Field(default="", max_length=2000)


class TagPatch(BaseModel):
    sex: str | None = None
    status: str | None = None
    notes: str | None = Field(default=None, max_length=2000)


class VisitIn(BaseModel):
    visit_date: date
    stage: str
    spikelets_sampled: int | None = Field(default=None, ge=1, le=500)
    weevils_counted: int | None = Field(default=None, ge=0, le=100000)
    observation_id: int | None = None
    notes: str = Field(default="", max_length=2000)

    @model_validator(mode="after")
    def both_or_none(self):
        if (self.spikelets_sampled is None) != (self.weevils_counted is None):
            raise ValueError("enter both spikelets sampled and weevils counted, or neither")
        return self


class BunchIn(BaseModel):
    harvest_date: date
    bunch_weight_kg: float | None = Field(default=None, gt=0, le=100)
    fertile_fruits: int = Field(ge=0, le=10000)
    parthenocarpic_fruits: int = Field(ge=0, le=10000)
    aborted_fruits: int = Field(default=0, ge=0, le=10000)
    method_notes: str = Field(default="", max_length=2000)


def _visit_out(v: InflorescenceVisit):
    return {"id": v.id, "visit_date": v.visit_date.isoformat(), "stage": v.stage, "spikelets_sampled": v.spikelets_sampled,
            "weevils_counted": v.weevils_counted, "weevils_per_spikelet": v.weevils_per_spikelet,
            "observation_id": v.observation_id, "recorded_by": v.recorder.username, "notes": v.notes}


def _tag_out(t: InflorescenceTag, full=False):
    b = t.palm and t.palm.block_id
    out = {"id": t.id, "tag_code": t.tag_code, "sex": t.sex, "status": t.status, "first_seen": t.first_seen.isoformat(),
           "palm": t.palm.tag, "palm_id": t.palm_id, "block_id": b, "visits": len(t.visits),
           "last_stage": t.visits[-1].stage if t.visits else None,
           "fruit_set_pct": t.bunch.fruit_set_pct if t.bunch else None, "notes": t.notes}
    if full:
        out["estate_id"] = t.palm.block.estate_id
        out["visit_list"] = [_visit_out(v) for v in t.visits]
        out["bunch"] = None if not t.bunch else {
            "harvest_date": t.bunch.harvest_date.isoformat(), "bunch_weight_kg": t.bunch.bunch_weight_kg,
            "fertile_fruits": t.bunch.fertile_fruits, "parthenocarpic_fruits": t.bunch.parthenocarpic_fruits,
            "aborted_fruits": t.bunch.aborted_fruits, "fruit_set_pct": t.bunch.fruit_set_pct,
            "analysed_by": t.bunch.analyst.username, "method_notes": t.bunch.method_notes}
    return out


def _get_tag(db, tag_id):
    t = db.get(InflorescenceTag, tag_id)
    if t is None:
        raise HTTPException(404, "tag not found")
    return t


@router.post("/tags", status_code=201)
def create_tag(body: TagIn, user=Depends(require_roles(*WRITERS)), db=Depends(get_db)):
    if body.sex not in SEXES:
        raise HTTPException(422, f"sex must be one of {SEXES}")
    _not_future(body.first_seen, "first-seen date")
    blk = db.get(Block, body.block_id)
    if blk is None or blk.estate_id != body.estate_id:
        raise HTTPException(422, "block does not belong to the selected estate")
    palm = db.scalar(select(Palm).where(Palm.block_id == blk.id, Palm.tag == body.palm_tag.strip()))
    if palm is None:
        palm = Palm(block_id=blk.id, tag=body.palm_tag.strip()); db.add(palm); db.flush()
    t = InflorescenceTag(palm_id=palm.id, tag_code=body.tag_code.strip(), sex=body.sex, first_seen=body.first_seen,
                         created_by=user.id, notes=body.notes)
    db.add(t)
    try:
        db.flush()
    except IntegrityError:
        db.rollback(); raise HTTPException(409, "this tag code already exists on this palm")
    audit(db, user, "create_tag", "f1_tag", t.id, sex=body.sex); db.commit()
    return _tag_out(t)


@router.get("/tags")
def list_tags(block_id: int | None = None, status: str | None = None, user=Depends(current_user), db=Depends(get_db)):
    q = select(InflorescenceTag).join(Palm).order_by(Palm.tag, InflorescenceTag.tag_code)
    if block_id:
        q = q.where(Palm.block_id == block_id)
    if status:
        q = q.where(InflorescenceTag.status == status)
    return [_tag_out(t) for t in db.scalars(q)]


@router.get("/tags/{tag_id}")
def get_tag(tag_id: int, user=Depends(current_user), db=Depends(get_db)):
    return _tag_out(_get_tag(db, tag_id), full=True)


@router.patch("/tags/{tag_id}")
def patch_tag(tag_id: int, body: TagPatch, user=Depends(require_roles(*WRITERS)), db=Depends(get_db)):
    t = _get_tag(db, tag_id)
    if body.sex is not None:
        if body.sex not in SEXES:
            raise HTTPException(422, f"sex must be one of {SEXES}")
        if t.bunch and body.sex != "female":
            raise HTTPException(409, "tag has a bunch analysis - it must stay female")
        t.sex = body.sex
    if body.status is not None:
        if body.status not in TAG_STATUS:
            raise HTTPException(422, f"status must be one of {TAG_STATUS}")
        t.status = body.status
    if body.notes is not None:
        t.notes = body.notes
    audit(db, user, "update_tag", "f1_tag", t.id, **body.model_dump(exclude_none=True)); db.commit()
    return _tag_out(t, full=True)


@router.post("/tags/{tag_id}/visits", status_code=201)
def add_visit(tag_id: int, body: VisitIn, user=Depends(require_roles(*WRITERS)), db=Depends(get_db)):
    t = _get_tag(db, tag_id)
    if body.stage not in VISIT_STAGES:
        raise HTTPException(422, f"stage must be one of {VISIT_STAGES}")
    _not_future(body.visit_date, "visit date")
    if body.visit_date < t.first_seen:
        raise HTTPException(422, "visit date is before the tag's first-seen date")
    if body.weevils_counted is not None and t.sex != "male":
        raise HTTPException(422, "weevil counts per spikelet are recorded on MALE inflorescences")
    if body.observation_id is not None:
        o = db.get(Observation, body.observation_id)
        if o is None or o.block_id != t.palm.block_id:
            raise HTTPException(422, "linked observation not found in this block")
    v = InflorescenceVisit(tag_id=t.id, recorded_by=user.id, **body.model_dump())
    db.add(v); db.flush(); audit(db, user, "add_visit", "f1_tag", t.id, visit_id=v.id, stage=body.stage); db.commit()
    return _visit_out(v)


@router.put("/tags/{tag_id}/bunch")
def put_bunch(tag_id: int, body: BunchIn, user=Depends(require_roles(*WRITERS)), db=Depends(get_db)):
    t = _get_tag(db, tag_id)
    if t.sex != "female":
        raise HTTPException(422, "bunch analysis is only for FEMALE inflorescences")
    _not_future(body.harvest_date, "harvest date")
    if body.harvest_date < t.first_seen:
        raise HTTPException(422, "harvest date is before the tag's first-seen date")
    if body.fertile_fruits + body.parthenocarpic_fruits + body.aborted_fruits == 0:
        raise HTTPException(422, "fruit counts are all zero")
    b = t.bunch or BunchAnalysis(tag_id=t.id, analysed_by=user.id, fertile_fruits=0, parthenocarpic_fruits=0)
    for k, v in body.model_dump().items():
        setattr(b, k, v)
    b.analysed_by = user.id; t.bunch = b; t.status = "harvested"
    audit(db, user, "bunch_analysis", "f1_tag", t.id, fruit_set_pct=b.fruit_set_pct); db.commit()
    return _tag_out(t, full=True)


@router.get("/summary")
def census_summary(user=Depends(current_user), db=Depends(get_db)):
    tags = db.scalars(select(InflorescenceTag)).all()
    by_block = {}
    for t in tags:
        blk = db.get(Block, t.palm.block_id); est = db.get(Estate, blk.estate_id)
        r = by_block.setdefault(blk.id, {"estate": est.name, "block": blk.code, "data_class": est.data_class, "male_tags": 0,
                                         "female_tags": 0, "unknown_tags": 0, "visits": 0, "_wps": [], "_fs": []})
        r[f"{t.sex}_tags"] += 1; r["visits"] += len(t.visits)
        r["_wps"] += [v.weevils_per_spikelet for v in t.visits if v.stage == "anthesis" and v.weevils_per_spikelet is not None]
        if t.bunch and t.bunch.fruit_set_pct is not None:
            r["_fs"].append(t.bunch.fruit_set_pct)
    rows = []
    for r in by_block.values():
        wps, fs = r.pop("_wps"), r.pop("_fs")
        r.update(anthesis_weevil_counts=len(wps), mean_weevils_per_spikelet=round(statistics.mean(wps), 2) if wps else None,
                 bunch_analyses=len(fs), mean_fruit_set_pct=round(statistics.mean(fs), 1) if fs else None,
                 fruit_set_range=[min(fs), max(fs)] if fs else None)
        rows.append(r)
    linked = sum(1 for t in tags if t.sex == "female" and t.bunch and any(v.stage == "anthesis" for v in t.visits))
    return {"blocks": sorted(rows, key=lambda r: (r["estate"], r["block"])),
            "linked_female_records": linked,
            "fruit_set_prediction": {"available": False,
                                     "reason": "No fruit-set model yet. It needs enough female tags with an anthesis visit AND a "
                                               "bunch analysis, plus matching weevil counts, across several blocks and seasons."}}


@router.get("/export.csv")
def export(admin=Depends(require_roles("admin")), db=Depends(get_db)):
    buf = io.StringIO(); w = csv.writer(buf)
    w.writerow(["tag_id", "estate", "block", "data_class", "palm", "tag_code", "sex", "first_seen", "status", "record", "date",
                "stage", "spikelets_sampled", "weevils_counted", "weevils_per_spikelet", "bunch_weight_kg", "fertile",
                "parthenocarpic", "aborted", "fruit_set_pct", "by", "notes"])
    for t in db.scalars(select(InflorescenceTag).order_by(InflorescenceTag.id)):
        blk = db.get(Block, t.palm.block_id); est = db.get(Estate, blk.estate_id)
        base = [t.id, est.name, blk.code, est.data_class, t.palm.tag, t.tag_code, t.sex, t.first_seen, t.status]
        for v in t.visits:
            w.writerow(base + ["visit", v.visit_date, v.stage, v.spikelets_sampled, v.weevils_counted, v.weevils_per_spikelet,
                               "", "", "", "", "", v.recorder.username, v.notes])
        if t.bunch:
            b = t.bunch
            w.writerow(base + ["bunch_analysis", b.harvest_date, "", "", "", "", b.bunch_weight_kg, b.fertile_fruits,
                               b.parthenocarpic_fruits, b.aborted_fruits, b.fruit_set_pct, b.analyst.username, b.method_notes])
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": "attachment; filename=feature1_census.csv"})
