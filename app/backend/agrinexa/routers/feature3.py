"""Module 3 (Scenario Simulator) API: what-if yield simulation on the Module 2 Ridge models + saved scenarios."""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from .. import feature3_service as f3
from .. import solutions_service as sol
from ..deps import audit, current_user, get_db, require_roles
from ..models import Block, Estate, User
from ..models_f3 import CONSULT_DECISIONS, Consultation

router = APIRouter(prefix="/api/feature3")


class SimParams(BaseModel):
    estate_id: int
    block_id: int | None = None
    horizon_months: int | None = Field(default=None, ge=1, le=6)
    rain_delta_pct: float = Field(default=0.0, ge=-90, le=200)
    target_rain_mm: float | None = Field(default=None, ge=0, le=1500)
    water_deficit_mm: float | None = Field(default=None, ge=-1500, le=0)
    fert_kg_per_palm: float | None = Field(default=None, ge=0, le=15)
    fert_delta_pct: float = Field(default=0.0, ge=-100, le=200)
    nbi_delta: float = Field(default=0.0, ge=-300, le=300)
    leaf_refresh: bool = False
    harvest_recovery_pct: float = Field(default=100.0, ge=80, le=100)


class ScenarioIn(SimParams):
    name: str = Field(min_length=1, max_length=120)


def _call(fn, *args):
    try:
        return fn(*args)
    except LookupError as exc:
        raise HTTPException(404, str(exc).strip("'\"")) from exc
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/context")
def context(request: Request, estate_id: int = Query(...), user=Depends(current_user), db=Depends(get_db)):
    return _call(f3.get_simulator_context, db, estate_id, request.app.state.settings)


@router.post("/simulate")
def simulate(body: SimParams, request: Request, user=Depends(current_user), db=Depends(get_db)):
    return _call(f3.run_simulation, db, body.estate_id, body.model_dump(), request.app.state.settings)


@router.get("/scenarios")
def scenarios(estate_id: int = Query(...), user=Depends(current_user), db=Depends(get_db)):
    return _call(f3.list_scenarios, db, estate_id)


@router.post("/scenarios", status_code=201)
def save(body: ScenarioIn, request: Request, user=Depends(require_roles("admin", "manager", "agronomist", "worker")), db=Depends(get_db)):
    res = _call(f3.save_scenario, db, user, body.model_dump(), request.app.state.settings)
    audit(db, user, "save_f3_scenario", "scenario", res["id"], name=res["name"])
    db.commit()
    return res


@router.delete("/scenarios/{scenario_id}", status_code=204)
def delete(scenario_id: int, user=Depends(require_roles("admin", "manager", "agronomist", "worker")), db=Depends(get_db)):
    _call(f3.delete_scenario, db, user, scenario_id)
    audit(db, user, "delete_f3_scenario", "scenario", scenario_id)
    db.commit()
    return Response(status_code=204)


@router.get("/solutions")
def solutions(request: Request, estate_id: int = Query(...), user=Depends(current_user), db=Depends(get_db)):
    """Rule-based block solution recommendations from Module 1 + Module 2 signals (read-only)."""
    return _call(sol.compute_solutions, db, estate_id, request.app.state.settings)


# ---------- Ask Agronomist ----------
class ConsultIn(BaseModel):
    estate_id: int
    block_id: int
    solution_code: str = Field(default="", max_length=40)
    solution_title: str = Field(default="", max_length=200)
    question: str = Field(default="", max_length=2000)


class ConsultReplyIn(BaseModel):
    reply: str = Field(min_length=1, max_length=2000)
    decision: str = "confirmed"


def _uname(db, uid):
    u = db.get(User, uid) if uid else None
    return (u.full_name or u.username) if u else None


def consult_out(c: Consultation, db) -> dict:
    b = db.get(Block, c.block_id)
    return {"id": c.id, "estate_id": c.estate_id, "block_id": c.block_id, "block": b.code if b else None,
            "solution_code": c.solution_code, "solution_title": c.solution_title, "question": c.question,
            "status": c.status, "asked_by": _uname(db, c.asked_by), "asked_at": c.asked_at.isoformat(),
            "reply": c.reply, "decision": c.decision, "answered_by": _uname(db, c.answered_by),
            "answered_at": c.answered_at.isoformat() if c.answered_at else None}


@router.post("/consultations", status_code=201)
def ask_agronomist(body: ConsultIn, user=Depends(require_roles("admin", "manager")), db=Depends(get_db)):
    est = db.get(Estate, body.estate_id); blk = db.get(Block, body.block_id)
    if est is None or blk is None or blk.estate_id != est.id:
        raise HTTPException(422, "block does not belong to the selected estate")
    dup = db.scalar(select(Consultation).where(Consultation.block_id == blk.id, Consultation.status == "pending",
                                               Consultation.solution_code == body.solution_code.strip()))
    if dup is not None:
        raise HTTPException(409, "a question on this recommendation is already waiting for the agronomist")
    c = Consultation(estate_id=est.id, block_id=blk.id, solution_code=body.solution_code.strip(),
                     solution_title=body.solution_title.strip(), question=body.question.strip(), asked_by=user.id)
    db.add(c); db.flush()
    audit(db, user, "ask_agronomist", "m3_consultation", c.id, block=blk.code, solution=c.solution_code)
    db.commit()
    return consult_out(c, db)


@router.get("/consultations")
def list_consultations(estate_id: int = Query(...), status: str | None = None, block_id: int | None = None,
                       user=Depends(current_user), db=Depends(get_db)):
    q = select(Consultation).where(Consultation.estate_id == estate_id)
    if status:
        q = q.where(Consultation.status == status)
    if block_id:
        q = q.where(Consultation.block_id == block_id)
    return [consult_out(c, db) for c in db.scalars(q.order_by(Consultation.id.desc()))]


@router.post("/consultations/{cid}/reply")
def reply_consultation(cid: int, body: ConsultReplyIn, user=Depends(require_roles("admin", "agronomist")),
                       db=Depends(get_db)):
    c = db.get(Consultation, cid)
    if c is None:
        raise HTTPException(404, "question not found")
    if body.decision not in CONSULT_DECISIONS:
        raise HTTPException(422, f"decision must be one of {', '.join(CONSULT_DECISIONS)}")
    if c.status == "answered":
        raise HTTPException(409, "already answered")
    c.reply, c.decision, c.status = body.reply.strip(), body.decision, "answered"
    c.answered_by, c.answered_at = user.id, datetime.now(timezone.utc)
    audit(db, user, "answer_consultation", "m3_consultation", c.id, decision=c.decision)
    db.commit()
    return consult_out(c, db)


class DoseConfirmIn(BaseModel):
    estate_id: int
    block_id: int
    reply: str = Field(default="Dose confirmed from the leaf and soil results.", min_length=1, max_length=2000)
    decision: str = "confirmed"


@router.post("/consultations/confirm-dose", status_code=201)
def confirm_dose(body: DoseConfirmIn, user=Depends(require_roles("admin", "agronomist")), db=Depends(get_db)):
    """Agronomist confirms / adjusts the indicative fertiliser plan of a block without a manager question."""
    est = db.get(Estate, body.estate_id); blk = db.get(Block, body.block_id)
    if est is None or blk is None or blk.estate_id != est.id:
        raise HTTPException(422, "block does not belong to the selected estate")
    if body.decision not in CONSULT_DECISIONS:
        raise HTTPException(422, f"decision must be one of {', '.join(CONSULT_DECISIONS)}")
    ts = datetime.now(timezone.utc)
    c = Consultation(estate_id=est.id, block_id=blk.id, solution_code="fertiliser", solution_title="Fertiliser dose",
                     question="", status="answered", asked_by=user.id, reply=body.reply.strip(),
                     decision=body.decision, answered_by=user.id, answered_at=ts)
    db.add(c); db.flush()
    audit(db, user, "confirm_dose", "m3_consultation", c.id, block=blk.code, decision=c.decision)
    db.commit()
    return consult_out(c, db)
