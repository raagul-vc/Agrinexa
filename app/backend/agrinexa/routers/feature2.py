"""Feature 2 (Self-Learning Intelligence) API endpoints.

Provides:
- Estate yield analytics, age-peer benchmarking, leaf DRIS nutrient balance & next-month yield forecasts
- One-click idempotent import of audited T1 + W1 historical 42-block records
- Live logging of monthly yields, leaf lab samples (with auto-DRIS), treatments, and verified field feedback
- Self-learning model registry, candidate retraining, and manual admin activation
"""
from __future__ import annotations

import csv
import io
from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from .. import feature2_service as f2
from ..deps import audit, current_user, get_db, require_roles
from ..models import Block, Estate, ModelVersion, TrainingJob, now
from ..models_f2 import (
    BlockYieldRecord,
    CohortAnnualMetric,
    EstateWeatherMonthly,
    FieldFeedbackLog,
    LeafSampleRecord,
    SoilSampleRecord,
    TreatmentLog,
)

router = APIRouter(prefix="/api/feature2")


@router.get("/summary")
def summary(estate_id: int = Query(...), user=Depends(current_user), db=Depends(get_db)):
    """Cheap record counts for one estate (no model scoring) - used by the Home page module flow."""
    if db.get(Estate, estate_id) is None:
        raise HTTPException(404, "estate not found")

    def count(model, *where):
        return db.scalar(select(func.count(model.id)).where(model.estate_id == estate_id, *where)) or 0

    monthly = count(BlockYieldRecord)
    annual = count(CohortAnnualMetric, CohortAnnualMetric.is_budget == False)  # noqa: E712
    yr_model, yr_where = (BlockYieldRecord, ()) if monthly else (CohortAnnualMetric, (CohortAnnualMetric.is_budget == False,))  # noqa: E712
    y0, y1 = db.execute(select(func.min(yr_model.year), func.max(yr_model.year))
                        .where(yr_model.estate_id == estate_id, *yr_where)).one() if (monthly or annual) else (None, None)
    blocks = db.scalar(select(func.count(func.distinct(yr_model.block_id))).where(yr_model.estate_id == estate_id, *yr_where)) or 0
    return {
        "estate_id": estate_id,
        "yield_mode": "monthly" if monthly else ("annual" if annual else None),
        "monthly_yield_rows": monthly, "annual_cohort_rows": annual, "blocks_with_yield": blocks,
        "year_from": y0, "year_to": y1,
        "leaf_samples": count(LeafSampleRecord), "soil_samples": count(SoilSampleRecord),
        "treatments": count(TreatmentLog), "weather_months": count(EstateWeatherMonthly),
    }


@router.get("/overview")
def overview(request: Request, estate_id: int = Query(...), user=Depends(current_user), db=Depends(get_db)):
    try:
        return f2.compute_estate_analytics(db, estate_id, request.app.state.settings)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


class ImportT1In(BaseModel):
    estate_id: int | None = None


@router.post("/import-t1")
def import_t1(body: ImportT1In, request: Request, user=Depends(require_roles("admin", "manager", "agronomist")), db=Depends(get_db)):
    try:
        res = f2.import_t1_estate(db, user, request.app.state.settings, estate_id=body.estate_id)
    except FileNotFoundError as exc:
        raise HTTPException(404, f"Historical source file not found: {exc}") from exc
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
    audit(db, user, "import_t1_history", "estate", res["estate_id"], added_yields=res["yield_rows_added"])
    db.commit()
    return res


@router.post("/import-phc-yaligimba")
def import_phc_yaligimba(request: Request, user=Depends(require_roles("admin", "manager", "agronomist")), db=Depends(get_db)):
    try:
        res = f2.import_phc_yaligimba(db, user, request.app.state.settings)
    except FileNotFoundError as exc:
        raise HTTPException(404, f"PHC Yaligimba file not found: {exc}") from exc
    audit(db, user, "import_phc_yaligimba", "estate", res["estate_id"], annual_rows=res["annual_records_added"])
    db.commit()
    return res


@router.post("/import-phc-lokutu")
def import_phc_lokutu(request: Request, user=Depends(require_roles("admin", "manager", "agronomist")), db=Depends(get_db)):
    try:
        res = f2.import_phc_lokutu(db, user, request.app.state.settings)
    except FileNotFoundError as exc:
        raise HTTPException(404, f"PHC Lokutu file not found: {exc}") from exc
    audit(db, user, "import_phc_lokutu", "estate", res["estate_id"], treatments=res["treatments_added"])
    db.commit()
    return res


@router.post("/upload-csv")
async def upload_csv(
    request: Request,
    estate_id: int = Form(...),
    kind: str = Form(..., pattern="^(yields|leaf_samples|treatments)$"),
    file: UploadFile = File(...),
    user=Depends(require_roles("admin", "manager", "agronomist")),
    db=Depends(get_db),
):
    if db.get(Estate, estate_id) is None:
        raise HTTPException(404, f"estate {estate_id} not found")
    raw = await file.read()
    if not raw.strip():
        raise HTTPException(422, "CSV file is empty")
    if len(raw) > 10 * 1024 * 1024:
        raise HTTPException(413, "CSV file exceeds 10 MB limit")
    try:
        res = f2.upload_estate_csv(db, user, estate_id, kind, raw, request.app.state.settings)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "CSV conflicts with existing records (duplicate block/period rows); nothing was imported") from exc
    audit(db, user, "upload_f2_csv", "estate", estate_id, kind=kind, rows=res["rows_processed"])
    db.commit()
    return res


_CSV_TEMPLATES = {
    "yields": "block_code,year,month,yield_t_ha,plant_status\nBLK-A1,2026,12,1.45,TM-Utama\n",
    "leaf_samples": "block_code,sampled_on,n_pct,p_pct,k_pct,ca_pct,mg_pct,b_ppm,notes\nBLK-A1,2026-12-01,2.48,0.160,1.02,0.62,0.26,18.5,Frond 17 sample\n",
    "treatments": "block_code,applied_on,category,product_name,nutrient_focus,dose_kg_per_palm,notes\nBLK-A1,2026-12-01,fertiliser,MOP (KCl),K,2.0,Post-harvest round\n",
}


@router.get("/csv-template/{kind}")
def csv_template(kind: str, user=Depends(current_user)):
    body = _CSV_TEMPLATES.get(kind)
    if body is None:
        raise HTTPException(404, "unknown template kind; expected yields, leaf_samples, or treatments")
    return Response(
        content=body,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="agrinexa_{kind}_template.csv"'},
    )


NUT_NAME = {"N": "N", "P": "P", "K": "K", "Mg": "Mg", "Ca": "Ca", "B_ppm": "B"}
STATUS_WORD = {"optimal": "OK", "low": "Low", "high": "High", "missing": "Not tested"}


def _leaf_summary(leaf: dict | None) -> str:
    """'OK' or e.g. 'Low: N, K; High: Ca' from the latest leaf test statuses."""
    if not leaf or not leaf.get("statuses"):
        return "No leaf test"
    by = {}
    for k, st in leaf["statuses"].items():
        by.setdefault(st, []).append(NUT_NAME.get(k, k))
    parts = [f"{STATUS_WORD.get(st, st)}: {', '.join(v)}" for st, v in sorted(by.items()) if st != "optimal"]
    return "; ".join(parts) or "OK"


def _soil_word(ph) -> str:
    return "" if ph is None else ("Acidic" if ph < 4.5 else "Normal")


def _csv_response(rows: list[list], filename: str) -> Response:
    buf = io.StringIO()
    csv.writer(buf).writerows(rows)
    return Response(content="\ufeff" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


def _analytics(db, estate_id, settings):
    try:
        return f2.compute_estate_analytics(db, estate_id, settings)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.get("/export.csv")
def export_blocks_csv(request: Request, estate_id: int = Query(...), user=Depends(current_user), db=Depends(get_db)):
    """Estate overview: one short plain-English row per block."""
    from .. import solutions_service as sol
    settings = request.app.state.settings
    ov = _analytics(db, estate_id, settings)
    risk = {b["block_id"]: b for b in sol.compute_solutions(db, estate_id, settings, analytics=ov)["blocks"]}
    unit = ov.get("yield_unit", "t/Ha")
    out = [["Estate", "Block", "Planted", "Age (years)", "Area (ha)", "Latest harvest month", f"Latest harvest ({unit})",
            f"12-month average ({unit})", "Vs similar-age blocks (%)", f"Expected next ({unit})", "Leaf test date",
            "Leaf nutrients", "Soil pH", "Soil", "Female flowers (%)", "Photos analysed", "Last photo", "Fruit set (%)",
            "Treatments logged", "Risk", "Main issue"]]
    for b in sorted(ov["blocks"], key=lambda x: (len(x["code"]), x["code"])):
        f1 = b.get("f1_pollination") or {}
        leaf = b.get("leaf") or None
        ph = (b.get("soil_latest") or {}).get("ph_h2o")
        r = risk.get(b["block_id"], {})
        out.append([ov["estate"]["name"], b["code"], b.get("planting_year"), b["plant_age_years"], b.get("area_ha"),
                    b["latest_year_month"], b["latest_yield_t_ha"], b["avg_12m_t_ha"], b["vs_peer_pct"],
                    b["forecast_next_t_ha"], (leaf or {}).get("sampled_on", ""), _leaf_summary(leaf), ph, _soil_word(ph),
                    r.get("female_pct"), f1.get("f1_captures", 0), f1.get("last_capture") or "", f1.get("fruit_set_pct"),
                    b["treatments_count"], (r.get("severity") or "").upper(), r.get("primary_issue", "")])
    return _csv_response(out, f"agrinexa_field_overview_estate_{estate_id}.csv")


@router.get("/blocks/{block_id}/export.csv")
def export_block_csv(block_id: int, request: Request, user=Depends(current_user), db=Depends(get_db)):
    """Everything recorded for ONE block, in labelled sections (opens in Excel)."""
    from .. import solutions_service as sol
    from ..models import Observation
    det = block_detail(block_id, request, user, db)
    blk = det["block"]
    settings = request.app.state.settings
    ov = _analytics(db, blk["estate_id"], settings)
    row = next((b for b in ov["blocks"] if b["block_id"] == block_id), {})
    r = next((b for b in sol.compute_solutions(db, blk["estate_id"], settings, analytics=ov)["blocks"]
              if b["block_id"] == block_id), {})
    leaf = row.get("leaf") or None
    ph = (row.get("soil_latest") or {}).get("ph_h2o")
    unit = ov.get("yield_unit", "t/Ha")
    out: list[list] = [[f"Block {blk['code']} - {ov['estate']['name']}"], []]
    out += [["SUMMARY"], ["Planted", blk["planting_year"]], ["Age (years)", row.get("plant_age_years")],
            ["Area (ha)", blk["area_ha"]], [f"Latest harvest ({unit})", row.get("latest_yield_t_ha"), row.get("latest_year_month")],
            [f"12-month average ({unit})", row.get("avg_12m_t_ha")], ["Vs similar-age blocks (%)", row.get("vs_peer_pct")],
            [f"Expected next ({unit})", row.get("forecast_next_t_ha"), row.get("forecast_target")],
            ["Leaf nutrients", _leaf_summary(leaf)], ["Soil pH", ph, _soil_word(ph)],
            ["Female flowers (%)", r.get("female_pct")], ["Risk", (r.get("severity") or "").upper()],
            ["Main issue", r.get("primary_issue", "")], []]
    out += [["PROBLEMS FOUND (Block Solutions)"], ["Problem", "Source"]]
    out += [[d["label"], d["source"]] for d in r.get("deficits", [])] or [["None"]]
    out += [[], ["RECOMMENDED SOLUTIONS"], ["Team", "Solution", "What to do"]]
    out += [[s["team_label"], s["title"], " ".join(s["steps"])] for s in r.get("solutions", [])] or [["None"]]
    out += [[], ["MONTHLY HARVEST"], ["Month", f"Harvest ({unit})", "Palm age", "Source"]]
    out += [[y["ym"], y["yield_t_ha"], y["plant_age_years"], y["data_source"]] for y in det["yields"]] or [["No records"]]
    if det["cohort_annual"]:
        out += [[], ["YEARLY HARVEST"], ["Year", "Harvest (t/Ha/yr)", "Bunches per palm", "Bunch weight (kg)", "Fertiliser (kg/palm)"]]
        out += [[a["year"], a["yield_t_ha"], a["bunch_no_per_palm"], a["abw_kg"], a["fert_kg_per_palm"]] for a in det["cohort_annual"]]
    st = (leaf or {}).get("statuses") or {}
    word = lambda k: STATUS_WORD.get(st.get(k), "")  # noqa: E731 - status of the latest test only
    out += [[], ["LEAF TESTS (status shown for the latest test)"], ["Date", "N %", "P %", "K %", "Mg %", "Ca %", "B ppm"]]
    for i, ls in enumerate(det["leaf_samples"]):
        out.append([ls["sampled_on"], ls["n_pct"], ls["p_pct"], ls["k_pct"], ls["mg_pct"], ls["ca_pct"], ls["b_ppm"]])
        if i == 0 and st:
            out.append(["status", word("N"), word("P"), word("K"), word("Mg"), word("Ca"), word("B_ppm")])
    if not det["leaf_samples"]:
        out.append(["No leaf test"])
    out += [[], ["SOIL SAMPLES"], ["Date", "pH", "Soil", "Organic C %", "Available P ppm", "Exch. K", "CEC", "Base sat. %"]]
    out += [[s["sampled_on"], s["ph_h2o"], _soil_word(s["ph_h2o"]), s["c_org_pct"], s["p_avail_ppm"], s["k_exch"], s["cec"],
             s["base_sat_pct"]] for s in det["soil_samples"]] or [["No soil sample"]]
    out += [[], ["TREATMENTS"], ["Date", "Type", "Product", "Nutrient", "Dose (kg/palm)", "Area (ha)", "Notes"]]
    out += [[t["applied_on"], t["category"], t["product_name"], t["nutrient_focus"], t["dose_kg_per_palm"], t["area_treated_ha"],
             t["notes"]] for t in det["treatments"]] or [["None logged"]]
    out += [[], ["FIELD OUTCOME FEEDBACK"], ["Date", "Issue", "Action", "Outcome", "Helpful", "Notes"]]
    out += [[f["observed_on"], f["issue_category"], f["action_taken"], f["outcome_status"], f["recommendation_helpful"], f["notes"]]
            for f in det["feedback"]] or [["None"]]
    obs = db.scalars(select(Observation).where(Observation.block_id == block_id, Observation.status == "done")
                     .order_by(Observation.observed_on.desc(), Observation.id.desc())).all()
    out += [[], ["POLLINATION PHOTOS (Module 1)"], ["Date", "Palm", "Captured with", "Flowers", "Female", "Male", "Dead male"]]
    out += [[o.observed_on.isoformat(), o.palm.tag if o.palm else "", o.source or "upload", o.flower_count, o.female_count,
             o.male_count, o.male_dead_count] for o in obs] or [["No photos"]]
    return _csv_response(out, f"agrinexa_block_{blk['code']}.csv")


@router.get("/blocks/{block_id}")
def block_detail(block_id: int, request: Request, user=Depends(current_user), db=Depends(get_db)):
    b = db.get(Block, block_id)
    if b is None:
        raise HTTPException(404, "block not found")
    yields = db.scalars(
        select(BlockYieldRecord).where(BlockYieldRecord.block_id == block_id)
        .order_by(BlockYieldRecord.year, BlockYieldRecord.month)
    ).all()
    cohort_annual = db.scalars(
        select(CohortAnnualMetric).where(CohortAnnualMetric.block_id == block_id)
        .order_by(CohortAnnualMetric.year)
    ).all()
    leaves = db.scalars(
        select(LeafSampleRecord).where(LeafSampleRecord.block_id == block_id)
        .order_by(LeafSampleRecord.sampling_year.desc(), LeafSampleRecord.sampled_on.desc())
    ).all()
    soils = db.scalars(
        select(SoilSampleRecord).where(SoilSampleRecord.block_id == block_id)
        .order_by(SoilSampleRecord.sampling_year.desc())
    ).all()
    treats = db.scalars(
        select(TreatmentLog).where(TreatmentLog.block_id == block_id).order_by(TreatmentLog.applied_on.desc())
    ).all()
    fbs = db.scalars(
        select(FieldFeedbackLog).where(FieldFeedbackLog.block_id == block_id).order_by(FieldFeedbackLog.observed_on.desc())
    ).all()
    return {
        "block": {"id": b.id, "estate_id": b.estate_id, "code": b.code, "planting_year": b.planting_year, "area_ha": b.area_ha},
        "yields": [
            {"id": y.id, "year": y.year, "month": y.month, "ym": f"{y.year}-{y.month:02d}",
             "plant_age_years": y.plant_age_years, "plant_status": y.plant_status,
             "yield_t_ha": round(y.yield_t_ha, 3), "ffb_t": y.ffb_t, "data_source": y.data_source}
            for y in yields[-36:]
        ],
        "cohort_annual": [
            {"year": a.year, "plant_age_years": a.plant_age_years, "abw_kg": a.abw_kg,
             "bunch_no_per_palm": a.bunch_no_per_palm, "yield_t_ha": round(a.yield_t_ha, 3),
             "fert_kg_per_palm": a.fert_kg_per_palm, "water_deficit_mm": a.water_deficit_mm}
            for a in cohort_annual
        ],
        "leaf_samples": [
            {"id": ls.id, "sampled_on": ls.sampled_on.isoformat(), "sampling_year": ls.sampling_year,
             "event_code": ls.event_code, "n_pct": ls.n_pct, "p_pct": ls.p_pct, "k_pct": ls.k_pct,
             "ca_pct": ls.ca_pct, "mg_pct": ls.mg_pct, "b_ppm": ls.b_ppm,
             "dris_nbi": ls.dris_nbi, "most_limiting": ls.most_limiting, "dris_indices": ls.dris_indices, "notes": ls.notes}
            for ls in leaves
        ],
        "soil_samples": [
            {"id": ss.id, "sampled_on": ss.sampled_on.isoformat(), "sampling_year": ss.sampling_year,
             "event_code": ss.event_code, "ph_h2o": ss.ph_h2o, "c_org_pct": ss.c_org_pct, "p_avail_ppm": ss.p_avail_ppm,
             "k_exch": ss.k_exch, "cec": ss.cec, "base_sat_pct": ss.base_sat_pct, "anomalies": ss.anomalies, "notes": ss.notes}
            for ss in soils
        ],
        "treatments": [
            {"id": tr.id, "applied_on": tr.applied_on.isoformat(), "category": tr.category,
             "product_name": tr.product_name, "nutrient_focus": tr.nutrient_focus,
             "dose_kg_per_palm": tr.dose_kg_per_palm, "area_treated_ha": tr.area_treated_ha, "notes": tr.notes}
            for tr in treats
        ],
        "feedback": [
            {"id": fb.id, "observed_on": fb.observed_on.isoformat(), "issue_category": fb.issue_category,
             "action_taken": fb.action_taken, "outcome_status": fb.outcome_status,
             "verified_yield_t_ha": fb.verified_yield_t_ha, "recommendation_helpful": fb.recommendation_helpful, "notes": fb.notes}
            for fb in fbs
        ],
    }


class YieldIn(BaseModel):
    block_id: int
    year: int = Field(ge=2000, le=2050)
    month: int = Field(ge=1, le=12)
    yield_t_ha: float = Field(ge=0.0, le=15.0)
    plant_status: str = Field(default="TM-Utama", max_length=24)
    ffb_t: float | None = Field(default=None, ge=0.0)


@router.post("/yields", status_code=201)
def add_yield(body: YieldIn, user=Depends(require_roles("admin", "manager", "agronomist", "worker")), db=Depends(get_db)):
    b = db.get(Block, body.block_id)
    if b is None:
        raise HTTPException(404, "block not found")
    existing = db.scalar(
        select(BlockYieldRecord).where(
            BlockYieldRecord.block_id == b.id,
            BlockYieldRecord.year == body.year,
            BlockYieldRecord.month == body.month,
        )
    )
    age = (body.year - b.planting_year) if b.planting_year else None
    if existing:
        existing.yield_t_ha = body.yield_t_ha
        existing.plant_status = body.plant_status
        existing.ffb_t = body.ffb_t
        existing.data_source = "manual"
        rec = existing
    else:
        rec = BlockYieldRecord(
            estate_id=b.estate_id, block_id=b.id, year=body.year, month=body.month,
            plant_age_years=age, plant_status=body.plant_status, area_ha=b.area_ha,
            yield_t_ha=body.yield_t_ha, ffb_t=body.ffb_t, data_source="manual",
        )
        db.add(rec)
    db.flush()
    audit(db, user, "log_block_yield", "m2_block_yield", rec.id, block=b.code, ym=f"{body.year}-{body.month:02d}")
    db.commit()
    return {"id": rec.id, "block": b.code, "ym": f"{body.year}-{body.month:02d}", "yield_t_ha": rec.yield_t_ha}


class LeafSampleIn(BaseModel):
    block_id: int
    sampled_on: date
    n_pct: float = Field(gt=0.0, le=10.0)
    p_pct: float = Field(gt=0.0, le=5.0)
    k_pct: float = Field(gt=0.0, le=10.0)
    ca_pct: float = Field(gt=0.0, le=10.0)
    mg_pct: float = Field(gt=0.0, le=5.0)
    b_ppm: float | None = Field(default=None, gt=0.0, le=200.0)
    notes: str = Field(default="", max_length=500)


@router.post("/leaf-samples", status_code=201)
def add_leaf_sample(body: LeafSampleIn, request: Request, user=Depends(require_roles("admin", "agronomist")), db=Depends(get_db)):
    b = db.get(Block, body.block_id)
    if b is None:
        raise HTTPException(404, "block not found")
    f2._ensure_ml_on_path(request.app.state.settings)
    from ml.feature2.dris import score_leaf_sample

    dris = score_leaf_sample(body.n_pct, body.p_pct, body.k_pct, body.ca_pct, body.mg_pct, body.b_ppm)
    rec = LeafSampleRecord(
        estate_id=b.estate_id, block_id=b.id, sampled_on=body.sampled_on, sampling_year=body.sampled_on.year,
        event_code=f"LAB_{b.code}_{body.sampled_on.isoformat()}",
        n_pct=body.n_pct, p_pct=body.p_pct, k_pct=body.k_pct, ca_pct=body.ca_pct, mg_pct=body.mg_pct, b_ppm=body.b_ppm,
        dris_nbi=dris["nbi"], most_limiting=dris["most_limiting"], dris_indices=dris["indices"],
        notes=body.notes, recorded_by=user.id,
    )
    db.add(rec)
    db.flush()
    audit(db, user, "log_leaf_sample", "m2_leaf_sample", rec.id, block=b.code, dris_nbi=rec.dris_nbi)
    db.commit()
    return {"id": rec.id, "dris_nbi": rec.dris_nbi, "most_limiting": rec.most_limiting, "indices": rec.dris_indices, "statuses": dris["statuses"]}


class TreatmentIn(BaseModel):
    block_id: int
    applied_on: date
    category: str = Field(pattern="^(fertiliser|biological|ameliorant|pruning|other)$")
    product_name: str = Field(min_length=1, max_length=120)
    nutrient_focus: str = Field(default="NPK", max_length=32)
    dose_kg_per_palm: float | None = Field(default=None, ge=0.0, le=50.0)
    area_treated_ha: float | None = Field(default=None, ge=0.0, le=500.0)
    notes: str = Field(default="", max_length=500)


@router.post("/treatments", status_code=201)
def add_treatment(body: TreatmentIn, user=Depends(require_roles("admin", "manager", "agronomist", "worker")), db=Depends(get_db)):
    b = db.get(Block, body.block_id)
    if b is None:
        raise HTTPException(404, "block not found")
    rec = TreatmentLog(
        estate_id=b.estate_id, block_id=b.id, applied_on=body.applied_on, category=body.category,
        product_name=body.product_name.strip(), nutrient_focus=body.nutrient_focus.strip() or "NPK",
        dose_kg_per_palm=body.dose_kg_per_palm, area_treated_ha=body.area_treated_ha or b.area_ha,
        notes=body.notes.strip(), recorded_by=user.id,
    )
    db.add(rec)
    db.flush()
    audit(db, user, "log_treatment", "m2_treatment", rec.id, block=b.code, product=rec.product_name)
    db.commit()
    return {"id": rec.id, "block": b.code, "product_name": rec.product_name}


class FeedbackIn(BaseModel):
    block_id: int
    observed_on: date
    treatment_id: int | None = None
    issue_category: str = Field(pattern="^(pollination_deficit|nutrient_imbalance|moisture_stress|pest_disease|other)$")
    recommended_action: str = Field(default="", max_length=200)
    action_taken: str = Field(default="", max_length=200)
    outcome_status: str = Field(default="pending", pattern="^(pending|improved|no_change|declined)$")
    verified_yield_t_ha: float | None = Field(default=None, ge=0.0, le=15.0)
    recommendation_helpful: bool | None = None
    notes: str = Field(default="", max_length=500)


@router.post("/feedback", status_code=201)
def add_feedback(body: FeedbackIn, user=Depends(require_roles("admin", "manager", "agronomist", "worker")), db=Depends(get_db)):
    b = db.get(Block, body.block_id)
    if b is None:
        raise HTTPException(404, "block not found")
    rec = FieldFeedbackLog(
        estate_id=b.estate_id, block_id=b.id, observed_on=body.observed_on, treatment_id=body.treatment_id,
        issue_category=body.issue_category, recommended_action=body.recommended_action.strip(),
        action_taken=body.action_taken.strip(), outcome_status=body.outcome_status,
        verified_yield_t_ha=body.verified_yield_t_ha, recommendation_helpful=body.recommendation_helpful,
        notes=body.notes.strip(), recorded_by=user.id,
    )
    db.add(rec)
    db.flush()
    audit(db, user, "log_field_feedback", "m2_feedback", rec.id, block=b.code, outcome=rec.outcome_status)
    db.commit()
    return {"id": rec.id, "block": b.code, "outcome_status": rec.outcome_status}


class FeedbackPatchIn(BaseModel):
    outcome_status: str = Field(pattern="^(pending|improved|no_change|declined)$")
    verified_yield_t_ha: float | None = Field(default=None, ge=0.0, le=50.0)
    recommendation_helpful: bool | None = None
    notes: str | None = Field(default=None, max_length=500)


@router.patch("/feedback/{feedback_id}")
def update_feedback(feedback_id: int, body: FeedbackPatchIn, user=Depends(require_roles("admin", "manager", "agronomist", "worker")), db=Depends(get_db)):
    rec = db.get(FieldFeedbackLog, feedback_id)
    if rec is None:
        raise HTTPException(404, "feedback record not found")
    rec.outcome_status = body.outcome_status
    if body.verified_yield_t_ha is not None:
        rec.verified_yield_t_ha = body.verified_yield_t_ha
    if body.recommendation_helpful is not None:
        rec.recommendation_helpful = body.recommendation_helpful
    if body.notes is not None:
        rec.notes = body.notes.strip()
    audit(db, user, "verify_field_feedback", "m2_feedback", rec.id, outcome=rec.outcome_status)
    db.commit()
    return {"id": rec.id, "outcome_status": rec.outcome_status, "verified_yield_t_ha": rec.verified_yield_t_ha}


@router.get("/models")
def list_models(request: Request, user=Depends(current_user), db=Depends(get_db)):
    f2.ensure_f2_baseline_registered(db, request.app.state.settings)
    mvs = db.scalars(select(ModelVersion).where(ModelVersion.feature == "feature2").order_by(ModelVersion.id.desc())).all()
    jobs = db.scalars(select(TrainingJob).where(TrainingJob.feature == "feature2").order_by(TrainingJob.id.desc()).limit(10)).all()
    return {
        "models": [
            {"id": m.id, "name": m.name, "lifecycle": m.lifecycle, "status": m.status, "live": m.lifecycle == "active",
             "metrics": m.metrics, "settings": m.settings, "notes": m.notes, "created_at": m.created_at.isoformat(),
             "activated_at": m.activated_at.isoformat() if m.activated_at else None}
            for m in mvs
        ],
        "jobs": [
            {"id": j.id, "status": j.status, "run_name": j.run_name, "data_summary": j.data_summary,
             "created_at": j.created_at.isoformat(), "model_version_id": j.model_version_id}
            for j in jobs
        ],
    }


class RetrainF2In(BaseModel):
    estate_id: int | None = None


@router.post("/retrain", status_code=201)
def retrain(body: RetrainF2In, request: Request, admin=Depends(require_roles("admin")), db=Depends(get_db)):
    if body.estate_id is not None and db.get(Estate, body.estate_id) is None:
        raise HTTPException(404, f"estate {body.estate_id} not found")
    try:
        res = f2.run_self_learning_retrain(db, admin, body.estate_id, request.app.state.settings)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    audit(db, admin, "retrain_f2_yield", "model_version", res["model_version_id"], name=res["name"], mode=res.get("mode"))
    db.commit()
    return res


@router.post("/models/{model_id}/activate")
def activate_model(model_id: int, admin=Depends(require_roles("admin")), db=Depends(get_db)):
    mv = db.get(ModelVersion, model_id)
    if mv is None or mv.feature != "feature2":
        raise HTTPException(404, "Feature 2 model version not found")
    # Monthly and annual-cohort models are separate tracks: activating one never retires the other.
    for prev in db.scalars(select(ModelVersion).where(ModelVersion.feature == "feature2", ModelVersion.lifecycle == "active")):
        if prev.id != mv.id and f2.is_annual_model(prev) == f2.is_annual_model(mv):
            prev.lifecycle = "retired"
    mv.lifecycle = "active"
    mv.activated_at = datetime.now(timezone.utc)
    mv.activated_by = admin.id
    audit(db, admin, "activate_f2_model", "model_version", mv.id, name=mv.name)
    db.commit()
    return {"id": mv.id, "name": mv.name, "lifecycle": mv.lifecycle}


@router.get("/deficits")
def deficits(request: Request, estate_id: int = Query(...), user=Depends(current_user), db=Depends(get_db)):
    """Active field deficits per block (Module 1 + Module 2 signals) - the input to the Module 3 solution engine."""
    from .. import solutions_service as sol
    try:
        res = sol.compute_solutions(db, estate_id, request.app.state.settings)
    except LookupError as exc:
        raise HTTPException(404, "estate not found") from exc
    return {"estate": res["estate"], "rules": res["rules"], "rain": res["rain"],
            "blocks": [{"block_id": b["block_id"], "code": b["code"], "deficits": b["deficits"]} for b in res["blocks"]]}


# ------------------------------------------------------------------ sensor / IoT ingest (weather stations, soil probes)
INGEST_ROLES = ("admin", "manager", "agronomist")


class WeatherIngestIn(BaseModel):
    estate_id: int
    year: int = Field(ge=1990, le=2100)
    month: int = Field(ge=1, le=12)
    rain_mm_month: float = Field(ge=0.0, le=3000.0)
    temp_c: float | None = Field(default=None, ge=-10.0, le=50.0)
    rh_pct: float | None = Field(default=None, ge=0.0, le=100.0)
    solar_mj_m2_day: float | None = Field(default=None, ge=0.0, le=45.0)
    wind_ms: float | None = Field(default=None, ge=0.0, le=60.0)
    source: str = Field(default="sensor", min_length=1, max_length=40)


@router.post("/ingest/weather")
def ingest_weather(body: WeatherIngestIn, user=Depends(require_roles(*INGEST_ROLES)), db=Depends(get_db)):
    """Upsert one estate-month of weather from a weather station or other feed."""
    est = db.get(Estate, body.estate_id)
    if est is None:
        raise HTTPException(404, "estate not found")
    if date(body.year, body.month, 1) > date.today():
        raise HTTPException(422, "month is in the future")
    row = db.scalar(select(EstateWeatherMonthly).where(EstateWeatherMonthly.estate_id == est.id,
                                                       EstateWeatherMonthly.year == body.year,
                                                       EstateWeatherMonthly.month == body.month))
    created = row is None
    if created:
        if body.temp_c is None or body.solar_mj_m2_day is None:
            raise HTTPException(422, "temp_c and solar_mj_m2_day are required when a month is recorded for the first time")
        row = EstateWeatherMonthly(estate_id=est.id, year=body.year, month=body.month, rain_mm_month=body.rain_mm_month,
                                   temp_c=body.temp_c, solar_mj_m2_day=body.solar_mj_m2_day)
        db.add(row)
    row.rain_mm_month = body.rain_mm_month
    for k in ("temp_c", "rh_pct", "solar_mj_m2_day", "wind_ms"):
        v = getattr(body, k)
        if v is not None:
            setattr(row, k, v)
    row.source = body.source
    db.flush()
    audit(db, user, "ingest_weather", "m2_weather_month", row.id, estate=est.name, ym=f"{body.year}-{body.month:02d}",
          rain_mm=body.rain_mm_month, source=body.source, created=created)
    db.commit()
    return {"id": row.id, "estate_id": est.id, "year": row.year, "month": row.month, "rain_mm_month": row.rain_mm_month,
            "temp_c": row.temp_c, "rh_pct": row.rh_pct, "source": row.source, "created": created}


class SoilIngestIn(BaseModel):
    block_id: int
    sampled_on: date
    ph_h2o: float | None = Field(default=None, ge=2.0, le=10.0)
    c_org_pct: float | None = Field(default=None, ge=0.0, le=60.0)
    n_total_pct: float | None = Field(default=None, ge=0.0, le=10.0)
    p_avail_ppm: float | None = Field(default=None, ge=0.0, le=2000.0)
    k_exch: float | None = Field(default=None, ge=0.0, le=50.0)
    ca_exch: float | None = Field(default=None, ge=0.0, le=100.0)
    mg_exch: float | None = Field(default=None, ge=0.0, le=50.0)
    cec: float | None = Field(default=None, ge=0.0, le=200.0)
    base_sat_pct: float | None = Field(default=None, ge=0.0, le=150.0)
    source: str = Field(default="manual", min_length=1, max_length=40)
    notes: str = Field(default="", max_length=500)


SOIL_FIELDS = ("ph_h2o", "c_org_pct", "n_total_pct", "p_avail_ppm", "k_exch", "ca_exch", "mg_exch", "cec", "base_sat_pct")


@router.post("/ingest/soil", status_code=201)
def ingest_soil(body: SoilIngestIn, user=Depends(require_roles(*INGEST_ROLES)), db=Depends(get_db)):
    """Record one soil sample / soil-probe reading for a block."""
    b = db.get(Block, body.block_id)
    if b is None:
        raise HTTPException(404, "block not found")
    if body.sampled_on > date.today():
        raise HTTPException(422, "sampled_on is in the future")
    vals = {k: getattr(body, k) for k in SOIL_FIELDS}
    if all(v is None for v in vals.values()):
        raise HTTPException(422, "give at least one soil measurement (e.g. ph_h2o or cec)")
    anomalies = ["base_sat_pct > 100"] if (body.base_sat_pct or 0) > 100 else []
    rec = SoilSampleRecord(estate_id=b.estate_id, block_id=b.id, sampled_on=body.sampled_on,
                           sampling_year=body.sampled_on.year, event_code=f"{body.source.upper()}_{b.code}_{body.sampled_on.isoformat()}"[:64],
                           anomalies=anomalies, notes=body.notes, **vals)
    db.add(rec)
    db.flush()
    audit(db, user, "ingest_soil", "m2_soil_sample", rec.id, block=b.code, source=body.source,
          **{k: v for k, v in vals.items() if v is not None})
    db.commit()
    return {"id": rec.id, "block_id": b.id, "block": b.code, "sampling_year": rec.sampling_year, "anomalies": anomalies,
            **{k: v for k, v in vals.items() if v is not None}}
