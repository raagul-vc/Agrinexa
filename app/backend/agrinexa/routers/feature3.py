"""Module 3 (Scenario Simulator) API: what-if yield simulation on the Module 2 Ridge models + saved scenarios."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field

from .. import feature3_service as f3
from .. import solutions_service as sol
from ..deps import audit, current_user, get_db, require_roles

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
