"""Yield Prediction API: issue-adjusted block / estate yield, recovery after Module 3 solutions, what-if and CSV."""
from __future__ import annotations

import csv
import io

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field

from .. import yield_prediction_service as yp
from ..deps import get_db, require_roles
from ..models import Block

router = APIRouter(prefix="/api/yield")
READERS = ("admin", "manager", "agronomist")


def _call(fn, *args, **kw):
    try:
        return fn(*args, **kw)
    except LookupError as exc:
        raise HTTPException(404, str(exc).strip("'\"")) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/overview")
def overview(request: Request, estate_id: int = Query(...), horizon: int = Query(default=1, ge=1, le=6),
             user=Depends(require_roles(*READERS)), db=Depends(get_db)):
    return _call(yp.overview, db, estate_id, request.app.state.settings, horizon)


@router.get("/blocks/{block_id}")
def block(block_id: int, request: Request, estate_id: int = Query(...), horizon: int = Query(default=1, ge=1, le=6),
          user=Depends(require_roles(*READERS)), db=Depends(get_db)):
    b = db.get(Block, block_id)
    if b is None or b.estate_id != estate_id:          # estate isolation
        raise HTTPException(404, "block not found in this estate")
    return _call(yp.block_prediction, db, estate_id, block_id, request.app.state.settings, horizon)


class SimIn(BaseModel):
    estate_id: int
    block_id: int | None = None
    horizon_months: int = Field(default=1, ge=1, le=6)
    rain_delta_pct: float = Field(default=0.0, ge=-90, le=200)
    target_rain_mm: float | None = Field(default=None, ge=0, le=1500)
    nbi_delta: float = Field(default=0.0, ge=-300, le=300)
    leaf_refresh: bool = False
    harvest_recovery_pct: float = Field(default=100.0, ge=80, le=100)
    assisted_pollination_applied: bool = False
    fertiliser_applied: bool = False
    moisture_conservation_applied: bool = False
    target_fruit_set_pct: float | None = Field(default=None, ge=0, le=100)
    target_female_pct: float | None = Field(default=None, ge=0, le=100)


@router.post("/simulate")
def simulate(body: SimIn, request: Request, user=Depends(require_roles(*READERS)), db=Depends(get_db)):
    if body.block_id is not None:
        b = db.get(Block, body.block_id)
        if b is None or b.estate_id != body.estate_id:
            raise HTTPException(404, "block not found in this estate")
    return _call(yp.simulate, db, body.model_dump(), request.app.state.settings)


@router.get("/export.csv")
def export(request: Request, estate_id: int = Query(...), horizon: int = Query(default=1, ge=1, le=6),
           user=Depends(require_roles(*READERS)), db=Depends(get_db)):
    ov = _call(yp.overview, db, estate_id, request.app.state.settings, horizon)
    buf = io.StringIO(); w = csv.writer(buf)
    w.writerow(["Estate", "Block", "Area (ha)", "Risk", "Latest actual (t/Ha/mo)", "Latest month",
                "Healthy baseline (t/Ha/mo)", "Predicted with current issues (t/Ha/mo)", "Predicted (t/Ha/yr)",
                "Range low (t/Ha/mo)", "Range high (t/Ha/mo)", "M1 pollination loss (t/Ha/mo)", "M1 loss %",
                "M2 nutrition/climate loss (t/Ha/mo)", "M2 loss %", "After M3 solutions (t/Ha/mo)",
                "After M3 solutions (t/Ha/yr)", "Recoverable gain (t/Ha/yr)", "M1 issues", "M2 issues", "Note"])
    for b in ov["blocks"]:
        if not b["available"]:
            w.writerow([ov["estate"]["name"], b["code"], b["area_ha"], (b["severity"] or "").upper()] + [""] * 16 + [b.get("reason", "")])
            continue
        w.writerow([ov["estate"]["name"], b["code"], b["area_ha"], (b["severity"] or "").upper(), b["latest_actual_t_ha"],
                    b["latest_period"], b["baseline_t_ha_mo"], b["predicted_t_ha_mo"], b["predicted_t_ha_yr"], b["low_t_ha"],
                    b["high_t_ha"], b["m1_loss_t_ha"], b["m1_loss_pct"], b["m2_loss_t_ha"], b["m2_loss_pct"],
                    b["potential_t_ha_mo"], b["potential_t_ha_yr"], b["recoverable_gain_t_ha_yr"],
                    "; ".join(d["measured"] for d in b["m1_drivers"]), "; ".join(d["measured"] for d in b["m2_drivers"]),
                    b.get("ridge_note") or ""])
    w.writerow([]); w.writerow([f"Method: {yp.LAYER_NOTE}"])
    return Response(content="\ufeff" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="agrinexa_yield_prediction_estate_{estate_id}.csv"'})
