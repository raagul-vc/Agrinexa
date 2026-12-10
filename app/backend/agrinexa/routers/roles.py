"""Role landing views: the agronomist's Expert Inbox and the manager's Priorities.

Both are read-only summaries of work that already lives in Modules 1-4; every action still goes through the
module's own endpoint (detection review, consultation reply, task verify, task create)."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select

from .. import solutions_service as sol
from ..deps import get_db, require_roles
from ..models import Detection, Estate, Observation, ObservationReview, DetectionReview
from ..models_f3 import Consultation
from ..models_f4 import ACTIVE_TASK, FieldReport, InspectionTask
from .feature3 import consult_out
from .feature4 import _report_out, _task_out

router = APIRouter(prefix="/api")

LOW_CONF = 0.5           # a detection scored below this needs an expert look
LEAF_STALE_YEARS = 2     # leaf test older than this many calendar years -> resample
DOSE_CONFIRM_DAYS = 180  # an agronomist dose confirmation stays valid this long


def _estate(db, estate_id):
    est = db.get(Estate, estate_id)
    if est is None:
        raise HTTPException(404, "estate not found")
    return est


def _solutions(db, estate_id, request):
    try:
        return sol.compute_solutions(db, estate_id, request.app.state.settings)
    except LookupError as e:
        raise HTTPException(404, str(e)) from e


def m1_review_items(db, estate_id: int, limit: int = 40) -> tuple[list[dict], int]:
    """Analysed captures nobody has reviewed yet that the AI is unsure about."""
    reviewed_obs = set(db.scalars(select(ObservationReview.observation_id)))
    reviewed_obs |= set(db.scalars(select(Detection.observation_id).join(DetectionReview)))
    items, unreviewed = [], 0
    q = (select(Observation).where(Observation.estate_id == estate_id, Observation.status == "done")
         .order_by(Observation.observed_on.desc(), Observation.id.desc()))
    for o in db.scalars(q):
        if o.id in reviewed_obs:
            continue
        unreviewed += 1
        dets = o.detections
        reasons = []
        low = [d.score for d in dets if not d.whole_frame and d.score < LOW_CONF]
        if low:
            reasons.append(f"{len(low)} low-confidence detection{'s' if len(low) > 1 else ''} (lowest {min(low):.0%})")
        if any(d.whole_frame for d in dets):
            reasons.append("Close-up: whole-photo male/female check")
        if not dets and o.media.kind == "image":
            reasons.append("No flowers found - confirm")
        unsure = [d for d in dets if d.predicted_sex_prob is not None and d.predicted_sex_prob < 0.6]
        if unsure:
            reasons.append(f"Male/female unsure on {len(unsure)}")
        if reasons and len(items) < limit:
            items.append({"observation_id": o.id, "block": o.block.code, "block_id": o.block_id,
                          "palm": o.palm.tag if o.palm else None, "observed_on": o.observed_on.isoformat(),
                          "flower_count": o.flower_count, "reasons": reasons})
    return items, unreviewed


def m2_alerts(blocks: list[dict], dose_ok: set[int], today: date) -> list[dict]:
    out = []
    for b in blocks:
        tags = []
        codes = {d["code"] for d in b["deficits"]}
        if "dris_imbalance" in codes:
            tags.append({"kind": "imbalance", "label": "Leaf nutrients out of balance"})
        ly = b.get("leaf_year")
        if ly is None:
            tags.append({"kind": "leaf_missing", "label": "No leaf test on record"})
        elif ly < today.year - LEAF_STALE_YEARS:
            tags.append({"kind": "leaf_stale", "label": f"Leaf test is old ({ly})"})
        if "low_soil_ph" in codes:
            tags.append({"kind": "low_ph", "label": f"Acidic soil (pH {b.get('soil_ph')})"})
        fert = next((s for s in b["solutions"] if s["code"] == "fertiliser"), None)
        if fert and b["block_id"] not in dose_ok:
            tags.append({"kind": "dose", "label": "Fertiliser dose to confirm"})
        if tags:
            out.append({"block_id": b["block_id"], "block": b["code"], "severity": b["severity"], "tags": tags,
                        "fertiliser": fert})
    return out


def _dose_confirmed_blocks(db, estate_id, today):
    since = datetime.combine(today - timedelta(days=DOSE_CONFIRM_DAYS), datetime.min.time(), tzinfo=timezone.utc)
    return set(db.scalars(select(Consultation.block_id).where(
        Consultation.estate_id == estate_id, Consultation.solution_code == "fertiliser",
        Consultation.status == "answered", Consultation.answered_at >= since)))


@router.get("/expert/inbox")
def expert_inbox(request: Request, estate_id: int = Query(...), user=Depends(require_roles("agronomist", "admin")),
                 db=Depends(get_db)):
    _estate(db, estate_id)
    today = date.today()
    s = _solutions(db, estate_id, request)
    m1, unreviewed = m1_review_items(db, estate_id)
    m2 = m2_alerts(s["blocks"], _dose_confirmed_blocks(db, estate_id, today), today)
    m3 = [consult_out(c, db) for c in db.scalars(select(Consultation).where(
        Consultation.estate_id == estate_id, Consultation.status == "pending").order_by(Consultation.id))]
    m4 = [_task_out(t) | {"completed_by_me": t.completed_by == user.id} for t in db.scalars(
        select(InspectionTask).where(InspectionTask.estate_id == estate_id, InspectionTask.status == "completed")
        .order_by(InspectionTask.completed_at))]
    return {"m1": {"items": m1, "unreviewed_total": unreviewed}, "m2": {"items": m2},
            "m3": {"items": m3}, "m4": {"items": m4},
            "counts": {"m1": len(m1), "m2": len(m2), "m3": len(m3), "m4": len(m4)}}


@router.get("/manager/priorities")
def manager_priorities(request: Request, estate_id: int = Query(...), user=Depends(require_roles("manager", "admin")),
                       db=Depends(get_db)):
    _estate(db, estate_id)
    s = _solutions(db, estate_id, request)
    tasks = list(db.scalars(select(InspectionTask).where(InspectionTask.estate_id == estate_id,
                                                         InspectionTask.status.in_(ACTIVE_TASK))
                            .order_by(InspectionTask.due_on)))
    busy = {t.block_id for t in tasks}
    to_assign = [{"block_id": b["block_id"], "block": b["code"], "severity": b["severity"],
                  "primary_issue": b["primary_issue"], "teams": [x["team_label"] for x in b["solutions"]]}
                 for b in s["blocks"] if b["severity"] in ("high", "medium") and b["solutions"] and b["block_id"] not in busy]
    reports = [_report_out(r) for r in db.scalars(select(FieldReport).where(
        FieldReport.estate_id == estate_id, FieldReport.status == "open").order_by(FieldReport.created_at.desc()))]
    since = datetime.now(timezone.utc) - timedelta(days=30)
    consults = [consult_out(c, db) for c in db.scalars(select(Consultation).where(
        Consultation.estate_id == estate_id,
        (Consultation.status == "pending") | (Consultation.answered_at >= since)).order_by(Consultation.id.desc()))]
    return {"to_assign": to_assign,
            "tasks": [_task_out(t) for t in tasks],
            "reports": reports, "consultations": consults,
            "counts": {"to_assign": len(to_assign), "high": sum(1 for b in to_assign if b["severity"] == "high"),
                       "tasks": len(tasks), "overdue": sum(1 for t in tasks if t.status in ("open", "in_progress")
                                                           and t.due_on < date.today()),
                       "awaiting_verify": sum(1 for t in tasks if t.status == "completed"),
                       "reports": len(reports), "answered": sum(1 for c in consults if c["status"] == "answered")}}
