"""Module 4 (Inspection Agent): block inspection priority from measured evidence across Modules 1, 2 and 4.

The priority is a transparent, rule-based triage, not a trained or validated model. Each block's score is a
sum of points for evidence that already exists in the database:

  * Module 4 - open worker field reports (points by reported severity, capped per block)
  * Module 2 - leaf nutrient below the DRIS "low" band (the existing Module 2 block signal)
  * Module 2 - 12-month yield more than 10 % below the age-peer median (the existing Module 2 block signal)
  * Module 1 - measured fruit set below 65 % in the field census (the existing Module 2 block signal)
  * Module 2 - treatments applied in a follow-up window with no verified outcome recorded since

The point values and bands are defaults an agronomist can change in the app (every change is audited).
How often each evidence type was confirmed by a verified inspection is measured from the database and shown
as a hit rate; nothing is claimed beyond those counts.
"""
from __future__ import annotations

import logging
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select

from .models import AppSetting, Block, Estate, User, now
from .models_f2 import FieldFeedbackLog, TreatmentLog
from .models_f4 import ACTIVE_TASK, FieldReport, InspectionTask

log = logging.getLogger("agrinexa.feature4")

RULES_KEY = "m4_priority_rules"
DEFAULT_RULES = {
    "points": {"report_high": 40, "report_medium": 25, "report_low": 10, "leaf_low": 15, "below_peer": 20,
               "low_fruit_set": 20, "treatment_followup": 15},
    "report_points_cap": 60,
    "bands": {"high": 50, "medium": 25},
    "followup_min_days": 60,
    "followup_max_days": 365,
    "cooldown_days": 21,
    "due_days": {"high": 3, "medium": 7, "low": 14, "none": 14},
}
SIGNALS = {  # key -> (source module, human label)
    "report_high": (4, "Field report · high severity"),
    "report_medium": (4, "Field report · medium severity"),
    "report_low": (4, "Field report · low severity"),
    "leaf_low": (2, "Leaf nutrients low"),
    "below_peer": (2, "Harvest below similar-age blocks"),
    "low_fruit_set": (1, "Low fruit set"),
    "treatment_followup": (2, "Treatment result not checked yet"),
    "m3_high": (3, "High risk in Block Solutions"),
}
DATA_SIGNALS = ("leaf_low", "below_peer", "low_fruit_set", "treatment_followup", "m3_high")
METHOD_NOTE = ("Rule-based triage: points for evidence already recorded in Modules 1, 2 and 4. The weights are "
               "agronomist-set defaults, not a trained or validated model. Equal scores are ordered by more open field "
               "reports, then the larger age-peer gap, then the larger DRIS imbalance (NBI).")


def _merge(base: dict, over: dict) -> dict:
    out = {k: (dict(v) if isinstance(v, dict) else v) for k, v in base.items()}
    for k, v in (over or {}).items():
        if k in out and isinstance(out[k], dict) and isinstance(v, dict):
            out[k].update({kk: vv for kk, vv in v.items() if kk in out[k]})
        elif k in out:
            out[k] = v
    return out


def load_rules(db) -> tuple[dict, dict]:
    row = db.get(AppSetting, RULES_KEY)
    rules = _merge(DEFAULT_RULES, row.value if row else {})
    meta = {"customised": row is not None,
            "updated_at": row.updated_at.isoformat() if row else None,
            "updated_by": (db.get(User, row.updated_by).username if row and row.updated_by and db.get(User, row.updated_by) else None)}
    return rules, meta


def validate_rules(r: dict) -> dict:
    """Return a clean rules dict or raise ValueError with a readable message."""
    r = _merge(DEFAULT_RULES, r)
    for k, v in r["points"].items():
        if not isinstance(v, (int, float)) or not 0 <= v <= 100:
            raise ValueError(f"points.{k} must be between 0 and 100")
    if not 0 <= r["report_points_cap"] <= 200:
        raise ValueError("report_points_cap must be between 0 and 200")
    hi, med = r["bands"]["high"], r["bands"]["medium"]
    if not (0 < med < hi <= 500):
        raise ValueError("bands must satisfy 0 < medium < high <= 500")
    if not (0 <= r["followup_min_days"] < r["followup_max_days"] <= 730):
        raise ValueError("follow-up window must satisfy 0 <= min < max <= 730 days")
    if not 0 <= r["cooldown_days"] <= 180:
        raise ValueError("cooldown_days must be between 0 and 180")
    for k, v in r["due_days"].items():
        if not isinstance(v, int) or not 1 <= v <= 90:
            raise ValueError(f"due_days.{k} must be a whole number between 1 and 90")
    return r


def band_for(score: float, rules: dict) -> str:
    if score >= rules["bands"]["high"]:
        return "high"
    if score >= rules["bands"]["medium"]:
        return "medium"
    return "low" if score > 0 else "none"


def _m2_rows(db, estate_id: int, settings) -> tuple[dict[int, dict], str | None, str | None, dict | None]:
    """Module 2 block rows keyed by block id. Module 4 must keep working if Module 2 cannot compute."""
    from .feature2_service import compute_estate_analytics
    try:
        a = compute_estate_analytics(db, estate_id, settings)
    except Exception as exc:  # noqa: BLE001 - degrade to Module 4/1 evidence only, and say so
        log.exception("module 2 analytics unavailable for estate %s", estate_id)
        return {}, None, f"Module 2 signals unavailable ({type(exc).__name__})", None
    return {r["block_id"]: r for r in a.get("blocks", [])}, a.get("yield_mode"), None, a


def _m3_high(row: dict, rain, today: date) -> list[str]:
    """Module 3 (Block Solutions) high-risk causes from measured Module 1 + 2 data for one block.

    Field reports are scored by Module 4's own report points, so they are not counted twice here."""
    from .solutions_service import block_severity, block_solutions
    if not row:
        return []
    deficits, _ = block_solutions(row, rain, today, None, None)
    if block_severity(deficits) != "high":
        return []
    return [d["label"] for d in deficits if d["code"] != "no_recent_capture"]


def _reason(key: str, evidence: str, points: float, suppressed: str | None = None, **extra) -> dict:
    module, label = SIGNALS[key]
    return {"key": key, "module": module, "label": label, "evidence": evidence,
            "points": 0 if suppressed else points, "rule_points": points, "suppressed": suppressed, **extra}


def compute_priorities(db, estate_id: int, settings, today: date | None = None) -> dict:
    estate = db.get(Estate, estate_id)
    if estate is None:
        raise ValueError("estate not found")
    today = today or date.today()
    rules, rules_meta = load_rules(db)
    pts = rules["points"]
    blocks = db.scalars(select(Block).where(Block.estate_id == estate_id).order_by(Block.code)).all()
    m2, mode, m2_error, analytics = _m2_rows(db, estate_id, settings)
    from .solutions_service import _rain_signal
    rain = _rain_signal(analytics) if analytics else None
    unit = "t/Ha/yr" if mode == "annual" else "t/Ha/mo"

    reports = defaultdict(list)
    for r in db.scalars(select(FieldReport).where(FieldReport.estate_id == estate_id, FieldReport.status == "open")
                        .order_by(FieldReport.observed_on.desc())):
        reports[r.block_id].append(r)
    active, last_verified = {}, {}
    for t in db.scalars(select(InspectionTask).where(InspectionTask.estate_id == estate_id)
                        .order_by(InspectionTask.id.desc())):
        if t.status in ACTIVE_TASK and t.block_id not in active:
            active[t.block_id] = t
        if t.status == "verified" and t.block_id not in last_verified:
            last_verified[t.block_id] = t

    lo, hi = today - timedelta(days=rules["followup_max_days"]), today - timedelta(days=rules["followup_min_days"])
    treats = defaultdict(list)
    for tr in db.scalars(select(TreatmentLog).where(TreatmentLog.estate_id == estate_id, TreatmentLog.applied_on >= lo,
                                                    TreatmentLog.applied_on <= hi).order_by(TreatmentLog.applied_on.desc())):
        treats[tr.block_id].append(tr)
    closed_after = defaultdict(list)  # verified outcomes: (observed_on, treatment_id)
    for fb in db.scalars(select(FieldFeedbackLog).where(FieldFeedbackLog.estate_id == estate_id,
                                                        FieldFeedbackLog.outcome_status != "pending")):
        closed_after[fb.block_id].append((fb.observed_on, fb.treatment_id))

    rows = []
    for b in blocks:
        reasons = []
        lv = last_verified.get(b.id)
        cooldown = None
        if lv and lv.verified_at and rules["cooldown_days"] > 0:
            vd = lv.verified_at.date()
            if (today - vd).days < rules["cooldown_days"]:
                cooldown = f"inspected and verified {vd.isoformat()} ({lv.outcome.replace('_', ' ') if lv.outcome else 'no outcome'})"

        rep_pts = 0.0
        for r in reports.get(b.id, []):
            k = f"report_{r.severity}"
            p = min(pts[k], max(rules["report_points_cap"] - rep_pts, 0))
            rep_pts += p
            reasons.append(_reason(k, f"{r.category.replace('_', ' ')} on {r.observed_on.isoformat()}"
                                      f"{' · palm ' + r.palm_tag if r.palm_tag else ''}: {r.description[:120]}",
                                   p, report_id=r.id))

        row = m2.get(b.id) or {}
        leaf = row.get("leaf")
        if leaf and any(v == "low" for v in (leaf.get("statuses") or {}).values()):
            lows = [n for n, v in leaf["statuses"].items() if v == "low"]
            age_note = (f" ({today.year - leaf['sampling_year']} years old)" if leaf.get("sampling_year") and today.year - leaf["sampling_year"] >= 2 else "")
            reasons.append(_reason("leaf_low", f"{', '.join(lows)} low in {leaf.get('sampling_year')} leaf sample{age_note}; "
                                               f"most limiting {leaf.get('most_limiting')}",
                                   pts["leaf_low"], cooldown))
        vp = row.get("vs_peer_pct")
        if vp is not None and vp < -10.0:
            reasons.append(_reason("below_peer", f"{vp}% vs blocks of the same age (median {row.get('peer_median_t_ha')} {unit}) "
                                                 f"(block {row.get('avg_12m_t_ha')} {unit})", pts["below_peer"], cooldown))
        f1p = row.get("f1_pollination") or {}
        fs = f1p.get("fruit_set_pct")
        if fs is not None and fs < 65.0:
            sr = f1p.get("sex_ratio_female_pct")
            pollen_note = "; low male availability - check assisted pollination" if (f1p.get("male_tags", 0) == 0 or (sr is not None and sr > 85.0)) else ""
            reasons.append(_reason("low_fruit_set", f"mean measured fruit set {fs}% (Module 1 field census{pollen_note})",
                                   pts["low_fruit_set"], cooldown))
        open_tr = [tr for tr in treats.get(b.id, [])
                   if not any(tid == tr.id or od >= tr.applied_on for od, tid in closed_after.get(b.id, []))]
        if open_tr:
            t0 = open_tr[0]
            reasons.append(_reason("treatment_followup",
                                   f"{len(open_tr)} treatment(s) {rules['followup_min_days']}-{rules['followup_max_days']} days "
                                   f"old without a verified outcome (latest {t0.product_name}, {t0.applied_on.isoformat()})",
                                   pts["treatment_followup"], cooldown))

        # Keep Module 4 in step with Module 3: a block that Block Solutions rates high risk from its measured
        # Module 1 + 2 data (e.g. 3+ low nutrients, strong nutrient imbalance, low fruit set, yield well below
        # peers) is lifted to the high band here too.
        causes = _m3_high(row, rain, today)
        if causes:
            base = sum(r["points"] for r in reasons)
            lift = max(rules["bands"]["high"] - base, 0)
            reasons.append(_reason("m3_high", "; ".join(causes[:4]) + (f" (+{len(causes) - 4} more)" if len(causes) > 4 else ""),
                                   lift, cooldown))
        score = round(sum(r["points"] for r in reasons), 1)
        at = active.get(b.id)
        rows.append({
            "block_id": b.id, "code": b.code, "planting_year": b.planting_year, "area_ha": b.area_ha,
            "score": score, "band": band_for(score, rules), "reasons": reasons,
            "open_reports": len(reports.get(b.id, [])),
            "active_task": ({"id": at.id, "status": at.status, "assignee": at.assignee.full_name or at.assignee.username,
                             "due_on": at.due_on.isoformat(), "overdue": at.due_on < today and at.status != "completed"}
                            if at else None),
            "last_inspection": ({"task_id": lv.id, "verified_on": lv.verified_at.date().isoformat() if lv.verified_at else None,
                                 "outcome": lv.outcome} if lv else None),
            "_peer": vp if (vp is not None and vp < -10.0 and not cooldown) else 0.0,
            "_nbi": (leaf.get("dris_nbi") or 0.0) if (leaf and not cooldown and any(r["key"] == "leaf_low" for r in reasons)) else 0.0,
            "has_m2_data": bool(row) and (row.get("yield_months") or leaf is not None or row.get("treatments_count")),
        })
    # Ties (common when many blocks share the same evidence types) are broken by evidence strength, so the order
    # stays explainable: more open field reports, then the larger age-peer gap, then the larger DRIS imbalance.
    rows.sort(key=lambda r: (-r["score"], -r["open_reports"], r["_peer"], -r["_nbi"], r["code"]))
    for r in rows:
        r.pop("_peer"); r.pop("_nbi")
    bands = defaultdict(int)
    for r in rows:
        bands[r["band"]] += 1
    return {
        "estate": {"id": estate.id, "name": estate.name, "data_class": estate.data_class},
        "generated_on": today.isoformat(), "method": METHOD_NOTE, "rules": rules, "rules_meta": rules_meta,
        "m2_mode": mode, "m2_error": m2_error, "bands": dict(bands), "blocks": rows,
    }


def priority_for_block(db, block: Block, settings) -> dict:
    p = compute_priorities(db, block.estate_id, settings)
    return next(r for r in p["blocks"] if r["block_id"] == block.id) | {"rules": p["rules"]}


def hit_rates(db, estate_id: int | None = None) -> dict:
    """How often each evidence type that raised a task was confirmed by a verified inspection (measured counts)."""
    q = select(InspectionTask).where(InspectionTask.status == "verified")
    if estate_id is not None:
        q = q.where(InspectionTask.estate_id == estate_id)
    tasks = db.scalars(q).all()
    by = defaultdict(lambda: {"n": 0, "confirmed": 0})
    judged = confirmed = no_access = 0
    for t in tasks:
        if t.outcome == "could_not_access":
            no_access += 1
            continue
        judged += 1
        ok = t.outcome == "issue_confirmed"
        confirmed += ok
        for k in {r["key"] for r in (t.reasons or []) if r.get("points", 0) > 0}:
            by[k]["n"] += 1; by[k]["confirmed"] += ok
    sig = [{"key": k, "module": SIGNALS[k][0], "label": SIGNALS[k][1], "n": v["n"], "confirmed": v["confirmed"],
            "rate": round(v["confirmed"] / v["n"], 3) if v["n"] else None}
           for k, v in by.items() if k in SIGNALS]
    sig.sort(key=lambda s: -s["n"])
    return {"verified_tasks": len(tasks), "judged": judged, "confirmed": confirmed, "could_not_access": no_access,
            "rate": round(confirmed / judged, 3) if judged else None, "by_signal": sig,
            "note": "Share of verified inspections where the inspector confirmed an issue. Fewer than 10 judged "
                    "inspections is too few to judge a signal."}


def utc_now() -> datetime:
    return now()


def as_utc(d: datetime | None) -> datetime | None:
    return d.replace(tzinfo=timezone.utc) if d is not None and d.tzinfo is None else d
