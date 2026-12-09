"""Module 4 (Inspection Agent) API: worker field reports, evidence-based priority queue, controlled inspection tasks.

Controls
  * Field reports: any signed-in role may file one; only agronomist / admin may dismiss (with a reason).
  * Tasks: only agronomist / admin raise, cancel or verify. The priority snapshot is computed on the server.
  * Only the assignee (or an agronomist / admin) may start or complete a task.
  * Verification is segregated: the person who completed a task can never verify it.
  * One active task per block; dates cannot be in the future (reports) or the past (due dates).
  * Every write is recorded in the audit log.
"""
import csv, io, re
from datetime import date, timedelta
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from .. import feature4_service as f4
from ..deps import audit, current_user, get_db, require_roles
from ..media import IMAGE_EXT, UploadError, save_upload
from ..models import WORKER_DB_ROLES, WORKER_TEAMS, AppSetting, Block, Estate, Media, User, normalise_role
from ..models_f2 import FieldFeedbackLog, TreatmentLog
from ..models_f4 import ACTIVE_TASK, CATEGORIES, EXECUTED, OUTCOMES, SEVERITIES, SOLUTION_TEAM, SOLUTIONS, FieldReport, InspectionTask

router = APIRouter(prefix="/api/feature4")
MANAGERS = ("admin", "manager")                      # assign inspections, rules, dismiss / cancel
VERIFIERS = ("admin", "manager", "agronomist")       # second-person verification, export
ALL_ROLES = ("admin", "manager", "agronomist", "worker")
MAX_PHOTO_MB = 25


def _name(u: User | None) -> str | None:
    return (u.full_name or u.username) if u else None


def _estate(db, estate_id: int) -> Estate:
    e = db.get(Estate, estate_id)
    if e is None:
        raise HTTPException(404, "estate not found")
    return e


def _block_in(db, estate: Estate, block_id: int) -> Block:
    b = db.get(Block, block_id)
    if b is None or b.estate_id != estate.id:
        raise HTTPException(422, "block does not belong to the selected estate")
    return b


def _photo(request: Request, file: UploadFile | None) -> Media | None:
    if file is None or not file.filename:
        return None
    if Path(file.filename).suffix.lower() not in IMAGE_EXT:
        raise HTTPException(422, "photo must be a JPG or PNG image")
    s = request.app.state.settings
    try:
        meta = save_upload(file.file, file.filename, s.media_dir, s.data_dir, MAX_PHOTO_MB * 1024 * 1024, s.max_video_seconds)
    except UploadError as e:
        raise HTTPException(422, str(e))
    return Media(**meta)


def _report_out(r: FieldReport) -> dict:
    return {"id": r.id, "estate_id": r.estate_id, "block_id": r.block_id, "block": r.block.code, "palm_tag": r.palm_tag,
            "category": r.category, "severity": r.severity, "description": r.description,
            "observed_on": r.observed_on.isoformat(), "has_photo": r.media_id is not None, "status": r.status,
            "task_id": r.task_id, "dismiss_reason": r.dismiss_reason, "data_class": r.data_class,
            "reported_by": _name(r.author), "created_at": r.created_at.isoformat()}


def _task_out(t: InspectionTask, db=None, full=False) -> dict:
    today = date.today()
    out = {"id": t.id, "estate_id": t.estate_id, "block_id": t.block_id, "block": t.block.code, "status": t.status,
           "priority_score": t.priority_score, "priority_band": t.priority_band, "due_on": t.due_on.isoformat(),
           "overdue": t.status in ("open", "in_progress") and t.due_on < today,
           "assigned_to": t.assigned_to, "assignee": _name(t.assignee), "created_by": _name(t.creator),
           "created_at": t.created_at.isoformat(), "outcome": t.outcome, "completed_by_id": t.completed_by,
           "completed_by": _name(t.completer), "completed_at": t.completed_at.isoformat() if t.completed_at else None,
           "verified_by": _name(t.verifier), "verified_at": t.verified_at.isoformat() if t.verified_at else None,
           "reopen_count": t.reopen_count, "data_class": t.data_class, "reason_count": len(t.reasons or []),
           "solution_code": t.solution_code or "", "solution_detail": t.solution_detail or "",
           "solution_executed": t.solution_executed, "treatment_id": t.treatment_id,
           "team": t.team, "team_label": WORKER_TEAMS.get(t.team) if t.team else None}
    if full:
        out.update({
            "reasons": t.reasons or [], "instructions": t.instructions, "found_categories": t.found_categories or [],
            "palms_checked": t.palms_checked, "palms_affected": t.palms_affected, "finding_notes": t.finding_notes,
            "recommended_action": t.recommended_action, "has_photo": t.finding_media_id is not None,
            "verify_note": t.verify_note, "cancel_reason": t.cancel_reason,
            "started_at": t.started_at.isoformat() if t.started_at else None,
            "reports": [_report_out(r) for r in db.scalars(select(FieldReport).where(FieldReport.task_id == t.id)
                                                            .order_by(FieldReport.id))] if db is not None else [],
        })
    return out


def _task(db, task_id: int) -> InspectionTask:
    t = db.get(InspectionTask, task_id)
    if t is None:
        raise HTTPException(404, "task not found")
    return t


# ------------------------------------------------------------------ priorities & rules
@router.get("/priorities")
def priorities(request: Request, estate_id: int = Query(...), user=Depends(current_user), db=Depends(get_db)):
    try:
        return f4.compute_priorities(db, estate_id, request.app.state.settings)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.get("/rules")
def get_rules(user=Depends(current_user), db=Depends(get_db)):
    rules, meta = f4.load_rules(db)
    return {"rules": rules, "defaults": f4.DEFAULT_RULES, "meta": meta, "signals": {k: {"module": m, "label": l} for k, (m, l) in f4.SIGNALS.items() if k in f4.DEFAULT_RULES["points"]},
            "method": f4.METHOD_NOTE}


class RulesIn(BaseModel):
    rules: dict


@router.put("/rules")
def put_rules(body: RulesIn, user=Depends(require_roles(*MANAGERS)), db=Depends(get_db)):
    try:
        clean = f4.validate_rules(body.rules)
    except (ValueError, TypeError, KeyError) as exc:
        raise HTTPException(422, str(exc)) from exc
    old, _ = f4.load_rules(db)
    row = db.get(AppSetting, f4.RULES_KEY)
    if row is None:
        row = AppSetting(key=f4.RULES_KEY); db.add(row)
    row.value = clean; row.updated_by = user.id; row.updated_at = f4.utc_now()
    audit(db, user, "update", "m4_rules", None, before=old, after=clean)
    db.commit()
    return get_rules(user, db)


@router.delete("/rules", status_code=200)
def reset_rules(user=Depends(require_roles(*MANAGERS)), db=Depends(get_db)):
    row = db.get(AppSetting, f4.RULES_KEY)
    if row is not None:
        audit(db, user, "reset", "m4_rules", None, before=row.value)
        db.delete(row); db.commit()
    return get_rules(user, db)


# ------------------------------------------------------------------ field reports
@router.post("/reports", status_code=201)
def create_report(request: Request, estate_id: int = Form(...), block_id: int = Form(...), category: str = Form(...),
                  severity: str = Form(...), observed_on: date = Form(...),
                  description: str = Form(..., min_length=3, max_length=2000), palm_tag: str = Form(default="", max_length=64),
                  photo: UploadFile | None = File(default=None),
                  user=Depends(require_roles(*ALL_ROLES)), db=Depends(get_db)):
    est = _estate(db, estate_id); blk = _block_in(db, est, block_id)
    if category not in CATEGORIES:
        raise HTTPException(422, f"category must be one of {', '.join(CATEGORIES)}")
    if severity not in SEVERITIES:
        raise HTTPException(422, f"severity must be one of {', '.join(SEVERITIES)}")
    if observed_on > date.today():
        raise HTTPException(422, "observed date cannot be in the future")
    if observed_on < date.today() - timedelta(days=365):
        raise HTTPException(422, "observed date is more than a year ago")
    if not description.strip():
        raise HTTPException(422, "describe what you saw")
    m = _photo(request, photo)
    if m is not None:
        db.add(m); db.flush()
    r = FieldReport(estate_id=est.id, block_id=blk.id, palm_tag=palm_tag.strip(), category=category, severity=severity,
                    description=description.strip(), observed_on=observed_on, media_id=m.id if m else None,
                    data_class=est.data_class, created_by=user.id)
    # a report on a block that already has an active task joins that task instead of waiting in the queue
    at = db.scalar(select(InspectionTask).where(InspectionTask.block_id == blk.id, InspectionTask.status.in_(ACTIVE_TASK)))
    if at is not None:
        r.status, r.task_id = "linked", at.id
    db.add(r); db.flush()
    audit(db, user, "create", "m4_report", r.id, block=blk.code, category=category, severity=severity,
          photo_sha256=m.sha256 if m else None, linked_task=r.task_id)
    db.commit()
    return _report_out(r)


@router.get("/reports")
def list_reports(estate_id: int = Query(...), status: str | None = None, block_id: int | None = None,
                 limit: int = Query(default=200, ge=1, le=1000), user=Depends(current_user), db=Depends(get_db)):
    _estate(db, estate_id)
    q = select(FieldReport).where(FieldReport.estate_id == estate_id)
    if status:
        q = q.where(FieldReport.status == status)
    if block_id:
        q = q.where(FieldReport.block_id == block_id)
    return [_report_out(r) for r in db.scalars(q.order_by(FieldReport.created_at.desc(), FieldReport.id.desc()).limit(limit))]


@router.get("/reports/{report_id}/photo")
def report_photo(report_id: int, request: Request, user=Depends(current_user), db=Depends(get_db)):
    r = db.get(FieldReport, report_id)
    if r is None or r.media is None:
        raise HTTPException(404, "photo not found")
    return FileResponse(request.app.state.settings.data_dir / r.media.path)


class DismissIn(BaseModel):
    reason: str = Field(min_length=3, max_length=1000)


@router.post("/reports/{report_id}/dismiss")
def dismiss_report(report_id: int, body: DismissIn, user=Depends(require_roles(*MANAGERS)), db=Depends(get_db)):
    r = db.get(FieldReport, report_id)
    if r is None:
        raise HTTPException(404, "report not found")
    if r.status != "open":
        raise HTTPException(409, f"only open reports can be dismissed (this one is {r.status})")
    r.status, r.dismiss_reason = "dismissed", body.reason.strip()
    audit(db, user, "dismiss", "m4_report", r.id, reason=r.dismiss_reason)
    db.commit()
    return _report_out(r)


# ------------------------------------------------------------------ tasks
@router.get("/assignees")
def assignees(estate_id: int = Query(...), team: str | None = Query(default=None, max_length=32),
              user=Depends(require_roles(*MANAGERS)), db=Depends(get_db)):
    """Active workers only. With a specialist team, ONLY that team's workers (no other team, no general)."""
    _estate(db, estate_id)
    if team and team not in WORKER_TEAMS:
        raise HTTPException(422, f"team must be one of {', '.join(WORKER_TEAMS)}")
    q = select(User).where(User.active == True, User.role.in_(WORKER_DB_ROLES))  # noqa: E712
    if team and team != "general":
        q = q.where(User.team == team)
    us = db.scalars(q.order_by(User.username)).all()
    load = dict(db.execute(select(InspectionTask.assigned_to, func.count()).where(InspectionTask.status.in_(("open", "in_progress")))
                           .group_by(InspectionTask.assigned_to)).all())
    return [{"id": u.id, "name": _name(u), "role": normalise_role(u.role), "team": u.team,
             "team_label": WORKER_TEAMS.get(u.team) if u.team else None, "open_tasks": load.get(u.id, 0)} for u in us]


class TaskIn(BaseModel):
    estate_id: int
    block_id: int
    assigned_to: int
    due_on: date | None = None
    instructions: str = Field(default="", max_length=2000)
    solution_code: str = Field(default="", max_length=24)
    solution_detail: str = Field(default="", max_length=2000)
    team: str | None = Field(default=None, max_length=32)


@router.post("/tasks", status_code=201)
def create_task(body: TaskIn, request: Request, user=Depends(require_roles(*MANAGERS)), db=Depends(get_db)):
    est = _estate(db, body.estate_id); blk = _block_in(db, est, body.block_id)
    who = db.get(User, body.assigned_to)
    if who is None or not who.active or who.role not in WORKER_DB_ROLES:
        raise HTTPException(422, "inspection tasks can only be assigned to an active worker")
    if body.solution_code and body.solution_code not in SOLUTIONS:
        raise HTTPException(422, f"solution must be one of {', '.join(SOLUTIONS)}")
    team = body.team or SOLUTION_TEAM.get(body.solution_code) or None
    if team and team not in WORKER_TEAMS:
        raise HTTPException(422, f"team must be one of {', '.join(WORKER_TEAMS)}")
    if team and team != "general" and who.team != team:
        raise HTTPException(422, f"{_name(who)} is not in the {WORKER_TEAMS[team]} - choose a worker from that team")
    # one active task per block PER TEAM, so the pollination, nutrition and crop-health teams can work a block in parallel
    same_team = InspectionTask.team.is_(None) if team is None else InspectionTask.team == team
    if db.scalar(select(InspectionTask.id).where(InspectionTask.block_id == blk.id, InspectionTask.status.in_(ACTIVE_TASK), same_team)):
        raise HTTPException(409, f"block {blk.code} already has an active {WORKER_TEAMS[team] + ' ' if team else ''}inspection task")
    pr = f4.priority_for_block(db, blk, request.app.state.settings)
    due = body.due_on or (date.today() + timedelta(days=pr["rules"]["due_days"][pr["band"]]))
    if due < date.today():
        raise HTTPException(422, "due date cannot be in the past")
    if due > date.today() + timedelta(days=180):
        raise HTTPException(422, "due date must be within 180 days")
    t = InspectionTask(estate_id=est.id, block_id=blk.id, priority_score=pr["score"], priority_band=pr["band"],
                       reasons=pr["reasons"], instructions=body.instructions.strip(), due_on=due, assigned_to=who.id,
                       created_by=user.id, data_class=est.data_class, solution_code=body.solution_code,
                       solution_detail=body.solution_detail.strip(), team=team)
    db.add(t); db.flush()
    linked = 0
    if team in (None, "general", "field_health"):   # worker field reports (pest, disease, drainage ...) belong to crop-health work
        for r in db.scalars(select(FieldReport).where(FieldReport.block_id == blk.id, FieldReport.status == "open")):
            r.status, r.task_id = "linked", t.id; linked += 1
    audit(db, user, "create", "m4_task", t.id, block=blk.code, assignee=who.username, score=t.priority_score,
          band=t.priority_band, due_on=due.isoformat(), linked_reports=linked, solution=t.solution_code or None, team=team)
    db.commit()
    return _task_out(t, db, full=True)


@router.get("/tasks")
def list_tasks(estate_id: int = Query(...), status: str | None = None, mine: bool = False,
               user=Depends(current_user), db=Depends(get_db)):
    _estate(db, estate_id)
    q = select(InspectionTask).where(InspectionTask.estate_id == estate_id)
    if status == "active":
        q = q.where(InspectionTask.status.in_(ACTIVE_TASK))
    elif status:
        q = q.where(InspectionTask.status == status)
    if mine:
        q = q.where(InspectionTask.assigned_to == user.id)
    return [_task_out(t) for t in db.scalars(q.order_by(InspectionTask.id.desc()))]


@router.get("/tasks/{task_id}")
def get_task(task_id: int, user=Depends(current_user), db=Depends(get_db)):
    return _task_out(_task(db, task_id), db, full=True)


@router.get("/tasks/{task_id}/photo")
def task_photo(task_id: int, request: Request, user=Depends(current_user), db=Depends(get_db)):
    t = _task(db, task_id)
    m = db.get(Media, t.finding_media_id) if t.finding_media_id else None
    if m is None:
        raise HTTPException(404, "photo not found")
    return FileResponse(request.app.state.settings.data_dir / m.path)


def _actor_ok(t: InspectionTask, user: User):
    if user.id != t.assigned_to and normalise_role(user.role) not in MANAGERS:
        raise HTTPException(403, "only the assigned worker or a manager / admin can do this")


@router.post("/tasks/{task_id}/start")
def start_task(task_id: int, user=Depends(require_roles(*ALL_ROLES)), db=Depends(get_db)):
    t = _task(db, task_id); _actor_ok(t, user)
    if t.status != "open":
        raise HTTPException(409, f"only open tasks can be started (this one is {t.status})")
    t.status, t.started_at = "in_progress", f4.utc_now()
    audit(db, user, "start", "m4_task", t.id)
    db.commit()
    return _task_out(t, db, full=True)


@router.post("/tasks/{task_id}/complete")
def complete_task(task_id: int, request: Request, outcome: str = Form(...), found_categories: str = Form(default=""),
                  finding_notes: str = Form(..., min_length=3, max_length=4000),
                  recommended_action: str = Form(default="", max_length=2000),
                  palms_checked: int | None = Form(default=None, ge=0, le=100000),
                  palms_affected: int | None = Form(default=None, ge=0, le=100000),
                  solution_executed: str | None = Form(default=None),
                  photo: UploadFile | None = File(default=None),
                  user=Depends(require_roles(*ALL_ROLES)), db=Depends(get_db)):
    t = _task(db, task_id); _actor_ok(t, user)
    if t.status not in ("open", "in_progress"):
        raise HTTPException(409, f"only open or in-progress tasks can be completed (this one is {t.status})")
    if outcome not in OUTCOMES:
        raise HTTPException(422, f"outcome must be one of {', '.join(OUTCOMES)}")
    if solution_executed is not None and solution_executed not in EXECUTED:
        raise HTTPException(422, f"solution executed must be one of {', '.join(EXECUTED)}")
    if outcome == "solution_applied_ok" and solution_executed in (None, "no_action"):
        raise HTTPException(422, "say which solution was applied")
    cats = [c.strip() for c in found_categories.split(",") if c.strip()]
    bad = [c for c in cats if c not in CATEGORIES]
    if bad:
        raise HTTPException(422, f"unknown categories: {', '.join(bad)}")
    if outcome == "issue_confirmed" and not cats:
        raise HTTPException(422, "a confirmed issue needs at least one category")
    if outcome != "issue_confirmed" and cats:
        raise HTTPException(422, "categories are only recorded for a confirmed issue")
    if palms_checked is not None and palms_affected is not None and palms_affected > palms_checked:
        raise HTTPException(422, "palms affected cannot exceed palms checked")
    if not finding_notes.strip():
        raise HTTPException(422, "describe what was found")
    m = _photo(request, photo)
    if m is not None:
        db.add(m); db.flush()
    t.status, t.outcome, t.found_categories = "completed", outcome, cats
    t.finding_notes, t.recommended_action = finding_notes.strip(), recommended_action.strip()
    t.palms_checked, t.palms_affected = palms_checked, palms_affected
    t.solution_executed = solution_executed
    if m is not None:
        t.finding_media_id = m.id
    t.started_at = t.started_at or f4.utc_now()
    t.completed_at, t.completed_by = f4.utc_now(), user.id
    audit(db, user, "complete", "m4_task", t.id, outcome=outcome, categories=cats, solution_executed=solution_executed,
          photo_sha256=m.sha256 if m else None)
    db.commit()
    return _task_out(t, db, full=True)


class VerifyIn(BaseModel):
    decision: str  # accept | reopen
    note: str = Field(default="", max_length=2000)


@router.post("/tasks/{task_id}/verify")
def verify_task(task_id: int, body: VerifyIn, user=Depends(require_roles(*VERIFIERS)), db=Depends(get_db)):
    t = _task(db, task_id)
    if t.status != "completed":
        raise HTTPException(409, f"only completed tasks can be verified (this one is {t.status})")
    if t.completed_by == user.id:
        raise HTTPException(403, "you completed this inspection - a different manager, agronomist or admin must verify it")
    if body.decision not in ("accept", "reopen"):
        raise HTTPException(422, "decision must be accept or reopen")
    if body.decision == "reopen":
        if len(body.note.strip()) < 3:
            raise HTTPException(422, "say what needs to be re-checked")
        t.status, t.reopen_count, t.verify_note = "in_progress", t.reopen_count + 1, body.note.strip()
        t.completed_at = t.completed_by = t.outcome = t.solution_executed = None
        audit(db, user, "reopen", "m4_task", t.id, note=t.verify_note)
    else:
        t.status, t.verified_at, t.verified_by, t.verify_note = "verified", f4.utc_now(), user.id, body.note.strip()
        n = 0
        for r in db.scalars(select(FieldReport).where(FieldReport.task_id == t.id, FieldReport.status == "linked")):
            r.status = "resolved"; n += 1
        tr_id, fb_id = _log_to_module2(db, t, user)
        audit(db, user, "verify", "m4_task", t.id, outcome=t.outcome, resolved_reports=n, m2_treatment_id=tr_id,
              m2_feedback_id=fb_id)
    db.commit()
    return _task_out(t, db, full=True)


# executed action -> (M2 treatment category, product label, M2 feedback issue category)
_M2_MAP = {"pollen_spray": ("other", "Assisted pollination (pollen spray)", "pollination_deficit"),
           "fertiliser": ("fertiliser", "Fertiliser (from inspection task)", "nutrient_imbalance"),
           "moisture_pruning": ("ameliorant", "Moisture conservation / pruning", "moisture_stress"),
           "pest_control": ("other", "Pest / disease control", "pest_disease")}
_FOCUS = {"assisted_pollination": "pollination", "moisture_conservation": "moisture", "crop_health": "crop health"}


def _log_to_module2(db, t: InspectionTask, verifier: User) -> tuple[int | None, int | None]:
    """A VERIFIED field action becomes a Module 2 treatment + feedback record (second-person checked)."""
    if t.solution_executed not in _M2_MAP or t.treatment_id:
        return None, None
    cat, product, issue = _M2_MAP[t.solution_executed]
    day = (t.completed_at or f4.utc_now()).date()
    note = (f"Logged from verified Module 4 task #{t.id} (outcome {t.outcome}; palms checked {t.palms_checked}, "
            f"affected {t.palms_affected}). Worker notes: {t.finding_notes}")[:2000]
    focus = "NPK"
    if t.solution_executed == "fertiliser":
        mt = re.search(r"nutrients?:\s*([A-Za-z][A-Za-z, +]*)", t.solution_detail or "")
        focus = re.sub(r"\s*,\s*|\s*\+\s*", "+", mt.group(1).strip()).strip("+")[:32] if mt else "NPK"
    elif t.solution_code in _FOCUS:
        focus = _FOCUS[t.solution_code]
    tr = TreatmentLog(estate_id=t.estate_id, block_id=t.block_id, applied_on=day, category=cat, product_name=product,
                      nutrient_focus=focus, notes=note, recorded_by=verifier.id)
    db.add(tr); db.flush()
    fb = FieldFeedbackLog(estate_id=t.estate_id, block_id=t.block_id, observed_on=day, treatment_id=tr.id,
                          issue_category=issue, recommended_action=(t.solution_detail or t.instructions)[:200],
                          action_taken=product[:200], outcome_status="pending", notes=note, recorded_by=verifier.id)
    db.add(fb); db.flush()
    t.treatment_id = tr.id
    audit(db, verifier, "create", "m2_treatment", tr.id, source=f"m4_task:{t.id}", category=cat)
    audit(db, verifier, "create", "m2_feedback", fb.id, source=f"m4_task:{t.id}", treatment_id=tr.id)
    return tr.id, fb.id


class CancelIn(BaseModel):
    reason: str = Field(min_length=3, max_length=1000)


@router.post("/tasks/{task_id}/cancel")
def cancel_task(task_id: int, body: CancelIn, user=Depends(require_roles(*MANAGERS)), db=Depends(get_db)):
    t = _task(db, task_id)
    if t.status not in ("open", "in_progress"):
        raise HTTPException(409, f"only open or in-progress tasks can be cancelled (this one is {t.status})")
    t.status, t.cancel_reason = "cancelled", body.reason.strip()
    n = 0
    for r in db.scalars(select(FieldReport).where(FieldReport.task_id == t.id, FieldReport.status == "linked")):
        r.status, r.task_id = "open", None; n += 1  # back to the queue: a cancelled task resolves nothing
    audit(db, user, "cancel", "m4_task", t.id, reason=t.cancel_reason, reports_returned=n)
    db.commit()
    return _task_out(t, db, full=True)


# ------------------------------------------------------------------ summary & export
@router.get("/summary")
def summary(estate_id: int = Query(...), user=Depends(current_user), db=Depends(get_db)):
    _estate(db, estate_id)
    today = date.today()
    tasks = db.scalars(select(InspectionTask).where(InspectionTask.estate_id == estate_id)).all()
    by_status = {s: 0 for s in ("open", "in_progress", "completed", "verified", "cancelled")}
    for t in tasks:
        by_status[t.status] = by_status.get(t.status, 0) + 1
    overdue = sum(1 for t in tasks if t.status in ("open", "in_progress") and t.due_on < today)
    rep = dict(db.execute(select(FieldReport.status, func.count()).where(FieldReport.estate_id == estate_id)
                          .group_by(FieldReport.status)).all())
    days = [(t.verified_at.date() - t.created_at.date()).days for t in tasks if t.status == "verified" and t.verified_at]
    return {"tasks": by_status, "overdue": overdue, "mine_active": sum(1 for t in tasks if t.assigned_to == user.id and t.status in ("open", "in_progress")),
            "reports": {s: rep.get(s, 0) for s in ("open", "linked", "resolved", "dismissed")},
            "median_days_to_verify": sorted(days)[len(days) // 2] if days else None,
            "hit_rate": f4.hit_rates(db, estate_id)}


@router.get("/export.csv")
def export_csv(estate_id: int = Query(...), user=Depends(require_roles(*VERIFIERS)), db=Depends(get_db)):
    est = _estate(db, estate_id)
    buf = io.StringIO(); w = csv.writer(buf)
    w.writerow(["task_id", "block", "status", "priority_score", "priority_band", "evidence_keys", "assignee", "created_on",
                "due_on", "outcome", "found_categories", "palms_checked", "palms_affected", "completed_by", "verified_by",
                "verified_on", "reopen_count", "data_class"])
    for t in db.scalars(select(InspectionTask).where(InspectionTask.estate_id == est.id).order_by(InspectionTask.id)):
        w.writerow([t.id, t.block.code, t.status, t.priority_score, t.priority_band,
                    ";".join(r["key"] for r in (t.reasons or []) if r.get("points", 0) > 0), _name(t.assignee),
                    t.created_at.date().isoformat(), t.due_on.isoformat(), t.outcome or "", ";".join(t.found_categories or []),
                    t.palms_checked if t.palms_checked is not None else "", t.palms_affected if t.palms_affected is not None else "",
                    _name(t.completer) or "", _name(t.verifier) or "", t.verified_at.date().isoformat() if t.verified_at else "",
                    t.reopen_count, t.data_class])
    audit(db, user, "export", "m4_tasks", None, estate_id=est.id); db.commit()
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="inspections_estate{est.id}.csv"'})
