"""Excel-ready exports (CSV with UTF-8 BOM so Excel shows the text correctly) for estate managers.
The printable PDF report is rendered by the web app (browser 'Save as PDF') from the same API data."""
import csv, io
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select

from ..deps import audit, current_user, get_db
from ..models import Estate, Observation
from . import conditions as cond
from . import feature1


def _csv(rows, header, filename):
    buf = io.StringIO(); buf.write("﻿"); w = csv.writer(buf); w.writerow(header); w.writerows(rows)
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv; charset=utf-8",
                             headers={"Content-Disposition": f"attachment; filename={filename}"})


router = APIRouter(prefix="/api/feature1/reports")


@router.get("/blocks.csv")
def blocks_csv(request: Request, estate_id: int, days: int | None = Query(default=None, ge=1, le=3650),
               user=Depends(current_user), db=Depends(get_db)):
    est = db.get(Estate, estate_id)
    if est is None:
        raise HTTPException(404, "estate not found")
    bs = feature1.block_summary(estate_id=estate_id, days=days, user=user, db=db)
    cs = cond.conditions(request=request, estate_id=estate_id, end=None, user=user, db=db)
    by = {r["block_id"]: r for r in cs["blocks"]}
    rows = []
    for r in bs["blocks"]:
        c = by.get(r["block_id"], {}); f = c.get("factors", {})
        rows.append([est.name, est.data_class, r["code"], r["planting_year"] or "", r["area_ha"] or "", r["observations"],
                     r["inflorescences"] if r["inflorescences"] is not None else "", r["per_observation"] if r["per_observation"] is not None else "",
                     r["palms_observed"], r["pending_reviews"] if r["pending_reviews"] is not None else "", r["male_tags"], r["female_tags"],
                     r["weevils_per_spikelet"] if r["weevils_per_spikelet"] is not None else "", r["fruit_set_pct"] if r["fruit_set_pct"] is not None else "",
                     c.get("overall", ""), f.get("weevils_per_spikelet", {}).get("status", ""), f.get("male_at_anthesis", {}).get("status", ""),
                     f.get("fruit_set_pct", {}).get("status", ""), cs["rain_7d"]["value"] if cs["rain_7d"]["value"] is not None else "",
                     r["last_observed"] or "", r["sex_ratio_female_pct"] if r.get("sex_ratio_female_pct") is not None else ""])
    audit(db, user, "export_blocks_csv", "estate", estate_id, days=days); db.commit()
    return _csv(rows, ["estate", "data_class", "block", "planting_year", "area_ha", "captures", "inflorescences_detected",
                       "inflorescences_per_capture", "palms_observed", "awaiting_review", "male_tags", "female_tags",
                       "weevils_per_spikelet_measured", "fruit_set_pct_measured", "condition_overall", "condition_weevils",
                       "condition_male_anthesis", "condition_fruit_set", "rain_last_7d_mm", "last_capture", "female_sex_ratio_pct"],
                f"agrinexa_blocks_{est.name.replace(' ', '_')}_{date.today()}.csv")


@router.get("/captures.csv")
def captures_csv(estate_id: int, days: int | None = Query(default=None, ge=1, le=3650), user=Depends(current_user), db=Depends(get_db)):
    est = db.get(Estate, estate_id)
    if est is None:
        raise HTTPException(404, "estate not found")
    q = select(Observation).where(Observation.estate_id == estate_id).order_by(Observation.observed_on, Observation.id)
    if days:
        q = q.where(Observation.observed_on >= date.today() - timedelta(days=days))
    rows = [[o.id, est.name, o.data_class, o.block.code, o.palm.tag if o.palm else "", o.observed_on, o.media.kind, o.status,
             o.flower_count if o.flower_count is not None else "", len(o.detections), sum(1 for d in o.detections if d.reviews),
             o.model_version.name if o.model_version else "", o.user.username, o.notes] for o in db.scalars(q)]
    audit(db, user, "export_captures_csv", "estate", estate_id, days=days); db.commit()
    return _csv(rows, ["capture_id", "estate", "data_class", "block", "palm", "date", "media", "status", "inflorescences_detected",
                       "detections", "detections_reviewed", "model_version", "uploaded_by", "notes"],
                f"agrinexa_captures_{est.name.replace(' ', '_')}_{date.today()}.csv")
