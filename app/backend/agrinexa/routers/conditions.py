"""Pollination condition GUIDANCE per block (Feature 1). Not a prediction.

Factors come only from measured / detected data: weevils per male spikelet at anthesis (field census), male
inflorescences at anthesis, measured fruit set (bunch analysis), rain in the last 7 days (gridded weather), and
inflorescences detected per capture (context). Every factor is also compared with the estate median.

Status (ok / watch / risk) is given ONLY for factors where an agronomist has set thresholds in the app; there is no
published, validated weevils-per-spikelet or rainfall threshold for fruit set, so none is built in.
"""
import statistics
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select

from .. import weather
from ..deps import audit, current_user, get_db, require_roles
from ..models import AppSetting, Block, Estate, Observation, Palm, now
from ..models_census import InflorescenceTag
from .feature1 import sex_ratio_female_pct

router = APIRouter(prefix="/api/feature1/conditions")
KEY = "f1_condition_thresholds"
EVIDENCE = {
    "weevils_per_spikelet": "Weevil abundance is strongly related to fruit set (Insects 2021, PMC8000653), but no validated "
                            "critical number per spikelet has been established (MPOB 1997 could not determine one).",
    "male_at_anthesis": "Weevils breed on male inflorescences at anthesis; few male inflorescences at anthesis means fewer "
                        "pollinators and less pollen.",
    "fruit_set_pct": "Reference only: open-pollinated bunches averaged about 80 % fruit set in a Malaysian study; assisted vs "
                     "natural pollination 66.9 % vs 56.1 % in West Kalimantan. Not a threshold.",
    "rain_7d_mm": "High rainfall reduces weevil activity and pollen viability (reported for Sabah estates); no validated mm limit.",
}


class Thresholds(BaseModel):
    """All optional. 'watch' / 'risk' boundaries; lower is worse except rain (higher is worse)."""
    weevils_watch: float | None = Field(default=None, ge=0, le=10000)
    weevils_risk: float | None = Field(default=None, ge=0, le=10000)
    male_watch: int | None = Field(default=None, ge=0, le=10000)
    male_risk: int | None = Field(default=None, ge=0, le=10000)
    fruit_set_watch: float | None = Field(default=None, ge=0, le=100)
    fruit_set_risk: float | None = Field(default=None, ge=0, le=100)
    rain_watch_mm: float | None = Field(default=None, ge=0, le=2000)
    rain_risk_mm: float | None = Field(default=None, ge=0, le=2000)
    window_days: int = Field(default=30, ge=7, le=365)
    fruit_set_days: int = Field(default=180, ge=30, le=730)
    source_note: str = Field(default="", max_length=1000)

    @model_validator(mode="after")
    def order(self):
        for lo_bad, w, r in (("weevils", self.weevils_watch, self.weevils_risk), ("male", self.male_watch, self.male_risk),
                             ("fruit set", self.fruit_set_watch, self.fruit_set_risk)):
            if w is not None and r is not None and r > w:
                raise ValueError(f"{lo_bad}: the risk value must be lower than the watch value")
        if self.rain_watch_mm is not None and self.rain_risk_mm is not None and self.rain_risk_mm < self.rain_watch_mm:
            raise ValueError("rain: the risk value must be higher than the watch value")
        return self


def load_thresholds(db) -> tuple[Thresholds, dict]:
    row = db.get(AppSetting, KEY)
    t = Thresholds(**(row.value if row else {}))
    meta = {"set": row is not None, "updated_at": row.updated_at.isoformat() if row else None,
            "updated_by": row.updated_by if row else None}
    return t, meta


def status_low(v, watch, risk):  # lower is worse
    if v is None:
        return "no_data"
    if watch is None and risk is None:
        return "not_assessed"
    if risk is not None and v < risk:
        return "risk"
    if watch is not None and v < watch:
        return "watch"
    return "ok"


def status_high(v, watch, risk):  # higher is worse
    if v is None:
        return "no_data"
    if watch is None and risk is None:
        return "not_assessed"
    if risk is not None and v > risk:
        return "risk"
    if watch is not None and v > watch:
        return "watch"
    return "ok"


RANK = {"risk": 3, "watch": 2, "ok": 1}


def worst(statuses):
    assessed = [s for s in statuses if s in RANK]
    return max(assessed, key=RANK.get) if assessed else "not_assessed"


@router.get("/thresholds")
def get_thresholds(user=Depends(current_user), db=Depends(get_db)):
    t, meta = load_thresholds(db)
    return {"thresholds": t.model_dump(), **meta, "evidence": EVIDENCE}


@router.put("/thresholds")
def put_thresholds(body: Thresholds, user=Depends(require_roles("agronomist", "admin")), db=Depends(get_db)):
    row = db.get(AppSetting, KEY) or AppSetting(key=KEY)
    old = dict(row.value or {})
    row.value, row.updated_by, row.updated_at = body.model_dump(), user.id, now()
    db.add(row); audit(db, user, "set_condition_thresholds", "app_setting", None, old=old, new=body.model_dump()); db.commit()
    return {"thresholds": body.model_dump(), "set": True}


@router.get("")
def conditions(request: Request, estate_id: int, end: date | None = Query(default=None), user=Depends(current_user), db=Depends(get_db)):
    est = db.get(Estate, estate_id)
    if est is None:
        raise HTTPException(404, "estate not found")
    t, meta = load_thresholds(db)
    end = min(end or date.today(), date.today())
    since, fs_since = end - timedelta(days=t.window_days), end - timedelta(days=t.fruit_set_days)
    wx = weather.get_window(db, est, end, 7, request.app.state.settings,
                            fetch=getattr(request.app.state, "weather_fetch", weather.http_fetch))
    rain = wx.get("rain_total_mm") if wx.get("available") else None
    rain_status = status_high(rain, t.rain_watch_mm, t.rain_risk_mm)
    rows = []
    for b in sorted(est.blocks, key=lambda x: x.code):
        tags = db.scalars(select(InflorescenceTag).join(Palm).where(Palm.block_id == b.id)).all()
        ant = [(tg, v) for tg in tags for v in tg.visits if v.stage == "anthesis" and since <= v.visit_date <= end]
        wps = [v.weevils_per_spikelet for tg, v in ant if tg.sex == "male" and v.weevils_per_spikelet is not None]
        male = len({tg.id for tg, _ in ant if tg.sex == "male"})
        fs = [tg.bunch.fruit_set_pct for tg in tags if tg.bunch and tg.bunch.fruit_set_pct is not None and fs_since <= tg.bunch.harvest_date <= end]
        done = db.scalars(select(Observation).where(Observation.block_id == b.id, Observation.status == "done",
                                                    Observation.observed_on >= since, Observation.observed_on <= end)).all()
        wv = round(statistics.mean(wps), 2) if wps else None
        fsv = round(statistics.mean(fs), 1) if fs else None
        has_census = bool(tags)
        mt = sum(tg.sex == "male" for tg in tags)
        ft = sum(tg.sex == "female" for tg in tags)
        f = {
            "weevils_per_spikelet": {"value": wv, "n": len(wps), "status": status_low(wv, t.weevils_watch, t.weevils_risk)},
            "male_at_anthesis": {"value": male if has_census else None, "n": len(ant),
                                 "status": status_low(male if has_census else None, t.male_watch, t.male_risk)},
            "female_sex_ratio_pct": {"value": sex_ratio_female_pct(mt, ft), "n": mt + ft, "status": "context"},
            "fruit_set_pct": {"value": fsv, "n": len(fs), "status": status_low(fsv, t.fruit_set_watch, t.fruit_set_risk)},
            "inflorescences_per_capture": {"value": round(sum(o.flower_count or 0 for o in done) / len(done), 2) if done else None,
                                           "n": len(done), "status": "context"},
        }
        rows.append({"block_id": b.id, "code": b.code, "factors": f})
    # compare every block with the estate median (relative view needs no threshold)
    for key in ("weevils_per_spikelet", "male_at_anthesis", "female_sex_ratio_pct", "fruit_set_pct", "inflorescences_per_capture"):
        vals = [r["factors"][key]["value"] for r in rows if r["factors"][key]["value"] is not None]
        med = statistics.median(vals) if len(vals) >= 2 else None
        for r in rows:
            v = r["factors"][key]["value"]
            r["factors"][key]["estate_median"] = med
            r["factors"][key]["vs_median_pct"] = round((v - med) / med * 100) if (v is not None and med) else None
    for r in rows:
        r["overall"] = worst([r["factors"][k]["status"] for k in ("weevils_per_spikelet", "male_at_anthesis", "fruit_set_pct")] + [rain_status])
        r["data_available"] = sum(1 for k in ("weevils_per_spikelet", "male_at_anthesis", "fruit_set_pct")
                                  if r["factors"][k]["value"] is not None)
    return {"estate": {"id": est.id, "name": est.name, "data_class": est.data_class},
            "window": {"start": since.isoformat(), "end": end.isoformat(), "days": t.window_days, "fruit_set_days": t.fruit_set_days},
            "rain_7d": {"value": rain, "rainy_days": wx.get("rainy_days_ge_1mm"), "status": rain_status,
                        "available": bool(wx.get("available")), "reason": wx.get("reason")},
            "thresholds": t.model_dump(), "thresholds_meta": meta, "evidence": EVIDENCE, "blocks": rows,
            "wording": "Guidance from measured field data and agronomist-set thresholds. Not a prediction of fruit set."}
