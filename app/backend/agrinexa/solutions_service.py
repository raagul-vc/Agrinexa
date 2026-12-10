"""Module 3 - Block solution engine.

Turns the measured Module 1 signals (captures, AI / census sex ratio, fruit set) and Module 2 signals (leaf DRIS
status, rainfall, yield vs age peer) into (a) a structured list of active field deficits per block and (b) concrete,
rule-based solution recommendations that a manager can hand to a worker team as a Module 4 task. Each block gets at
most ONE bundled solution per worker team (pollination / nutrition & soil / water & crop health).

Honesty rules
* Every deficit carries the measured value and its source; a block without data gets no deficit for that signal.
* Thresholds are fixed agronomic rules of thumb (listed in RULES and returned by the API), not model output.
* Fertiliser doses are INDICATIVE ranges for mature palms (general Malaysian practice); the agronomist sets the
  final dose from the leaf / soil results. They are labelled as such.
"""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import select

from . import feature2_service as f2
from .models import WORKER_TEAMS, Block, Estate

RULES = {
    "female_ratio_high_pct": 85.0,   # > 85 % female -> male (pollen) shortage -> assisted pollination
    "female_ratio_low_pct": 60.0,    # < 60 % female -> stress-driven male shift -> moisture + K support
    "fruit_set_low_pct": 65.0,       # measured fruit set < 65 % -> pollination deficit
    "min_sexed_flowers": 5,          # smaller samples are too noisy to call a ratio
    "capture_stale_days": 90,        # no capture in 90 days -> camera / Meta-glasses capture
    "below_peer_pct": -10.0,         # 12-month yield > 10 % below age peers
    "rain_low_mm_month": 100.0,      # mean of the last 3 reported months below 100 mm -> water deficit
    "rain_high_mm_month": 350.0,     # latest reported month above 350 mm -> wet stress
    "rh_high_pct": 85.0,             # 7-day mean relative humidity >= 85 % (Open-Meteo) confirms wet stress
    "dris_nbi_high": 60.0,           # DRIS nutrient balance index >= 60 -> marked imbalance, check crop health
    "soil_ph_low": 4.5,              # soil pH (H2O) below 4.5 -> lime / GML
}
HEALTH_REPORT_CATEGORIES = ("pest", "disease", "water_drainage", "palm_damage")

FERTILISER = {  # nutrient -> (product, indicative dose range kg/palm/yr for mature palms, how)
    "N": ("Urea (46 % N)", "1.0-1.5", "split in 2-3 rounds in the weeded palm circle"),
    "P": ("Rock phosphate (CIRP)", "1.0-1.5", "one round, broadcast in the palm circle / frond heap edge"),
    "K": ("Muriate of potash (MOP, 60 % K2O)", "1.5-2.5", "split in 2-3 rounds; avoid the driest months"),
    "Mg": ("Kieserite (27 % MgO)", "0.75-1.5", "split in 2 rounds"),
    "B_ppm": ("Borate (e.g. sodium borate)", "0.05-0.10", "one round, spread evenly in the palm circle"),
}
LIME = ("Ground magnesium limestone (GML) / agricultural lime", "1.0-2.0", "broadcast in the palm circle, not mixed with urea")
NUTRIENT_NAME = {"N": "Nitrogen", "P": "Phosphorus", "K": "Potassium", "Mg": "Magnesium", "B_ppm": "Boron"}
GROUPS = {"pollination": "M1 pollination", "nutrition": "M2 nutrients & soil", "water": "Water / humidity",
          "health": "Crop health"}


def _deficit(code, module, group, label, value, source):
    return {"code": code, "module": module, "group": group, "group_label": GROUPS[group], "label": label,
            "value": value, "source": source}


def _solution(code: str, team: str, title: str, module: str, detail: str, steps: list[str], deficit_codes: list[str],
              **extra) -> dict:
    return {"code": code, "team": team, "team_label": WORKER_TEAMS[team], "title": title, "module": module,
            "detail": detail, "steps": steps, "deficit_codes": deficit_codes, **extra}


def _rain_signal(analytics: dict) -> dict | None:
    pts = [m for m in analytics.get("monthly_series", []) if m.get("rain_mm") is not None][-3:]
    if len(pts) < 3:
        return None
    mean = round(sum(m["rain_mm"] for m in pts) / 3, 1)
    return {"mean_mm_month": mean, "months": [m["ym"] for m in pts],
            "latest_mm": round(pts[-1]["rain_mm"], 1), "latest_ym": pts[-1]["ym"]}


def _ratio(f1: dict):
    """The female % the pollination rule uses (census first, then AI Stage-2), or None when the sample is too small."""
    if (f1.get("male_tags") or 0) + (f1.get("female_tags") or 0) >= RULES["min_sexed_flowers"]:
        return f1.get("sex_ratio_female_pct")
    if (f1.get("ai_male") or 0) + (f1.get("ai_female") or 0) >= RULES["min_sexed_flowers"]:
        return f1.get("ai_sex_ratio_female_pct")
    return None


def block_solutions(row: dict, rain: dict | None, today: date, wx: dict | None = None,
                    reports: list[dict] | None = None) -> tuple[list[dict], list[dict]]:
    """Deficits + AT MOST ONE bundled solution per worker team for one analytics block row (pure, unit-tested).

    wx: optional Open-Meteo 7-day summary ({"rh_mean_pct", "rain_total_mm"}); reports: open M4 field reports
    on the block ({"category", "severity"}).
    """
    deficits, sols = [], []
    f1 = row.get("f1_pollination") or {}
    # ================= Pollination team (Module 1) =================
    sexed_census = (f1.get("male_tags") or 0) + (f1.get("female_tags") or 0)
    sexed_ai = (f1.get("ai_male") or 0) + (f1.get("ai_female") or 0)
    ratio, ratio_src = None, None
    if sexed_census >= RULES["min_sexed_flowers"]:
        ratio, ratio_src = f1.get("sex_ratio_female_pct"), f"field census ({sexed_census} sexed inflorescences)"
    elif sexed_ai >= RULES["min_sexed_flowers"]:
        ratio, ratio_src = f1.get("ai_sex_ratio_female_pct"), f"AI Stage-2 classifier ({sexed_ai} sexed detections)"
    fs = f1.get("fruit_set_pct")
    poll_codes, poll_steps = [], []
    if ratio is not None and ratio > RULES["female_ratio_high_pct"]:
        deficits.append(_deficit("low_male_ratio", "M1", "pollination", f"Few male flowers: {ratio}% female", ratio, ratio_src))
        poll_codes.append("low_male_ratio")
    if fs is not None and fs < RULES["fruit_set_low_pct"]:
        deficits.append(_deficit("low_fruit_set", "M1", "pollination", f"Low fruit set: {fs}%", fs, "field census bunch analysis"))
        poll_codes.append("low_fruit_set")
    if poll_codes:
        poll_steps.append("Assisted pollination: collect fresh pollen from male inflorescences at anthesis (or stored viable "
                          "pollen), mix with talc and dust / spray it onto receptive female inflorescences; repeat 2-4 rounds, "
                          "2-3 days apart, while females are receptive.")
    last = f1.get("last_capture")
    stale = last is None or date.fromisoformat(last) < today - timedelta(days=RULES["capture_stale_days"])
    if stale:
        deficits.append(_deficit("no_recent_capture", "M1", "pollination",
                                 "No capture yet" if last is None else f"Last capture {last}", last, "Module 1 observations"))
        poll_steps.append("Camera / Meta-glasses check: walk the block and capture close-up photos of open inflorescences so "
                          "the AI counts flowers and measures the female / male ratio.")
        poll_codes.append("no_recent_capture")
    if poll_steps:
        pollinate = any(c != "no_recent_capture" for c in poll_codes)
        sols.append(_solution(
            "assisted_pollination" if pollinate else "capture_inspection", "pollination",
            ("Assisted pollination" + (" + capture check" if stale else "")) if pollinate else "Camera / Meta-glasses capture",
            "M1", " ".join(poll_steps), poll_steps, poll_codes,
            executed_as="pollen_spray" if pollinate else "no_action", **({"rounds": "2-4"} if pollinate else {})))

    # ================= Nutrition & soil team (Module 2) =================
    leaf = row.get("leaf") or {}
    soil = row.get("soil_latest") or {}
    nut_codes, nut_steps, items, focus = [], [], [], []
    for k, st in (leaf.get("statuses") or {}).items():
        if st == "low" and k in FERTILISER:
            prod, dose, how = FERTILISER[k]; short = k.split("_")[0]
            code = f"low_leaf_{short.lower()}"
            deficits.append(_deficit(code, "M2", "nutrition", f"Low leaf {NUTRIENT_NAME[k]} (sampled {leaf.get('sampled_on')})",
                                     leaf.get(f"{short.lower()}_{'ppm' if k == 'B_ppm' else 'pct'}"),
                                     f"leaf test {leaf.get('sampling_year')}"))
            nut_codes.append(code); focus.append(short)
            items.append({"nutrient": short, "name": NUTRIENT_NAME[k], "product": prod, "dose_kg_per_palm_range": dose, "how": how})
            nut_steps.append(f"{NUTRIENT_NAME[k]}: {prod}, {dose} kg/palm/yr, {how}.")
    ph = soil.get("ph_h2o")
    if ph is not None and ph < RULES["soil_ph_low"]:
        deficits.append(_deficit("low_soil_ph", "M2", "nutrition", f"Acidic soil: pH {ph}", ph,
                                 f"soil analysis {soil.get('sampling_year')}"))
        nut_codes.append("low_soil_ph")
        items.append({"nutrient": "pH", "name": "Soil pH", "product": LIME[0], "dose_kg_per_palm_range": LIME[1], "how": LIME[2]})
        nut_steps.append(f"Soil pH {ph}: {LIME[0]}, {LIME[1]} kg/palm, {LIME[2]}.")
    if nut_steps:
        names = ", ".join(focus + (["lime"] if "low_soil_ph" in nut_codes else []))
        sols.append(_solution(
            "fertiliser", "nutrition", f"Nutrient & soil fertiliser plan ({names})", "M2",
            " ".join(nut_steps) + " Doses are indicative for mature palms - the agronomist confirms them from the leaf and "
            "soil results.", nut_steps, nut_codes, items=items, nutrient_focus=",".join(focus) or "lime",
            dose_is_indicative=True, executed_as="fertiliser"))

    # ================= Water & crop health team =================
    h_codes, h_steps = [], []
    low_female = ratio is not None and ratio < RULES["female_ratio_low_pct"]
    dry = rain is not None and rain["mean_mm_month"] < RULES["rain_low_mm_month"]
    if dry:
        deficits.append(_deficit("water_deficit", "M2", "water",
                                 f"Low rainfall: {rain['mean_mm_month']} mm/month ({', '.join(rain['months'])})",
                                 rain["mean_mm_month"], "estate monthly rainfall"))
        h_codes.append("water_deficit")
    if low_female:
        deficits.append(_deficit("low_female_ratio", "M1", "water", f"Few female flowers: {ratio}% female (water / stress)",
                                 ratio, ratio_src))
        h_codes.append("low_female_ratio")
    if dry or low_female:
        h_steps.append("Water deficit: mulch with empty fruit bunches (EFB) in the palm circle / inter-rows, keep frond heaps, "
                       "dig or clear silt pits and check water retention / irrigation; keep potassium (MOP) up to date.")
    rh = (wx or {}).get("rh_mean_pct")
    wet_rain = rain is not None and rain.get("latest_mm") is not None and rain["latest_mm"] > RULES["rain_high_mm_month"]
    if wet_rain and (rh is None or rh >= RULES["rh_high_pct"]):
        lab = f"High rainfall: {rain['latest_mm']} mm in {rain['latest_ym']}" + (f", humidity {rh}% (7 days)" if rh is not None else "")
        deficits.append(_deficit("wet_stress", "M2", "water", "High humidity / wet stress - " + lab, rain["latest_mm"],
                                 "estate monthly rainfall" + (" + Open-Meteo 7-day humidity" if rh is not None else "")))
        h_codes.append("wet_stress")
        h_steps.append("Wet stress: clear drains and collection drains, prune / aerate the canopy, check bunches for fungal and "
                       "bunch rot; expect pollen wash-out, so time any assisted pollination between rains.")
    vp = row.get("vs_peer_pct")
    if vp is not None and vp < RULES["below_peer_pct"]:
        deficits.append(_deficit("below_peer_yield", "M2", "health", f"Harvest {vp}% vs similar-age blocks", vp,
                                 f"12-month yield {row.get('avg_12m_t_ha')} t/Ha"))
        h_codes.append("below_peer_yield")
    nbi = leaf.get("dris_nbi")
    if nbi is not None and nbi >= RULES["dris_nbi_high"]:
        deficits.append(_deficit("dris_imbalance", "M2", "health", "Leaf nutrients out of balance", nbi,
                                 f"leaf analysis {leaf.get('sampling_year')}"))
        h_codes.append("dris_imbalance")
    reps = [r for r in (reports or []) if r.get("category") in HEALTH_REPORT_CATEGORIES]
    pest = False
    for cat in sorted({r["category"] for r in reps}):
        n = sum(1 for r in reps if r["category"] == cat)
        deficits.append(_deficit(f"report_{cat}", "M4", "health", f"Open field report: {cat.replace('_', ' ')} ({n})", n,
                                 "Module 4 worker field reports"))
        h_codes.append(f"report_{cat}"); pest = pest or cat in ("pest", "disease")
    if any(c in h_codes for c in ("below_peer_yield", "dris_imbalance")) or reps:
        h_steps.append("Crop health inspection: count fronds, check for Ganoderma (basal stem rot), bagworm / nettle "
                       "caterpillar, rat and rhinoceros-beetle damage, drainage, and the harvesting standard; record what is found.")
    if h_steps:
        only_water = all(c in ("water_deficit", "low_female_ratio") for c in h_codes)
        title = "Moisture conservation" if only_water else "Water & crop health plan"
        sols.append(_solution(
            "moisture_conservation" if only_water else "crop_health", "field_health", title, "M2", " ".join(h_steps), h_steps,
            h_codes, executed_as="moisture_pruning" if (dry or low_female or "wet_stress" in h_codes) and not pest
            else ("pest_control" if pest else "no_action")))
    return deficits, sols


HIGH_RISK_CODES = ("low_fruit_set", "low_male_ratio", "below_peer_yield", "dris_imbalance", "report_pest", "report_disease")


def block_severity(deficits: list[dict]) -> str:
    """high / medium / low risk for one block (stale-capture alone never raises risk)."""
    codes = [d["code"] for d in deficits]
    active = [c for c in codes if c != "no_recent_capture"]
    if any(c in HIGH_RISK_CODES for c in codes) or len(active) >= 3:
        return "high"
    return "medium" if active else "low"


def primary_issue(deficits: list[dict]) -> str:
    """One-line summary of the most important problem of a block."""
    codes = [d["code"] for d in deficits]
    active = [c for c in codes if c != "no_recent_capture"]
    if not active:
        return "Capture needed" if codes else "No active deficit"
    if "low_fruit_set" in codes or "low_male_ratio" in codes:
        return "Assisted pollination needed"
    if "report_pest" in codes or "report_disease" in codes:
        return "Open " + " & ".join(c[7:] for c in ("report_pest", "report_disease") if c in codes) + " report"
    leaf = [c[9:].upper() if len(c) <= 10 else c[9:].capitalize() for c in codes if c.startswith("low_leaf_")]
    if leaf:
        return "Low leaf " + ", ".join(leaf) + (" + acidic soil" if "low_soil_ph" in codes else "")
    if "low_soil_ph" in codes:
        return "Acidic soil (lime)"
    if "below_peer_yield" in codes:
        return "Harvest below similar-age blocks"
    if any(c in codes for c in ("water_deficit", "wet_stress", "low_female_ratio", "dris_imbalance")) :
        return "Moisture & leaf health"
    return next(d["label"] for d in deficits if d["code"] != "no_recent_capture")


def compute_solutions(db, estate_id: int, settings, analytics: dict | None = None) -> dict:
    from .models_f4 import FieldReport
    from . import weather
    est = db.get(Estate, estate_id)
    if est is None:
        raise LookupError("estate not found")
    error = None
    try:
        a = analytics if analytics is not None else f2.compute_estate_analytics(db, estate_id, settings)
        rows = a["blocks"]
    except Exception as e:  # noqa: BLE001 - no yield/leaf data still allows Module 1 rules
        error, a = str(e), {"monthly_series": []}
        ctx = f2._f1_context_by_block(db, estate_id)
        rows = [{"block_id": b.id, "code": b.code, "f1_pollination": ctx.get(b.id, {})}
                for b in db.scalars(select(Block).where(Block.estate_id == estate_id).order_by(Block.code))]
    rain = _rain_signal(a)
    today = date.today()
    wx = None
    try:
        w = weather.get_window(db, est, today, 7, settings)
        if w.get("available"):
            wx = {"rh_mean_pct": w.get("rh_mean_pct"), "rain_total_mm": w.get("rain_total_mm"), "end": w.get("end")}
    except Exception:  # noqa: BLE001 - humidity is optional context
        wx = None
    reports: dict[int, list[dict]] = {}
    for r in db.scalars(select(FieldReport).where(FieldReport.estate_id == estate_id, FieldReport.status.in_(("open", "linked")))):
        reports.setdefault(r.block_id, []).append({"category": r.category, "severity": r.severity})
    blocks = []
    for r in rows:
        d, s = block_solutions(r, rain, today, wx, reports.get(r["block_id"]))
        blocks.append({"block_id": r["block_id"], "code": r["code"], "deficits": d, "solutions": s,
                       "groups": sorted({x["group"] for x in d}), "severity": block_severity(d),
                       "primary_issue": primary_issue(d), "latest_yield_t_ha": r.get("latest_yield_t_ha"),
                       "vs_peer_pct": r.get("vs_peer_pct"), "plant_age_years": r.get("plant_age_years"),
                       "leaf_year": (r.get("leaf") or {}).get("sampling_year"),
                       "soil_ph": (r.get("soil_latest") or {}).get("ph_h2o"),
                       "female_pct": _ratio(r.get("f1_pollination") or {})})
    rank = {"high": 0, "medium": 1, "low": 2}
    blocks.sort(key=lambda b: (rank[b["severity"]], -sum(1 for x in b["deficits"] if x["code"] != "no_recent_capture"), b["code"]))
    return {"estate": {"id": est.id, "name": est.name, "data_class": est.data_class}, "rules": RULES,
            "rain": rain, "humidity": wx, "analytics_error": error, "blocks": blocks, "teams": WORKER_TEAMS,
            "summary": {"blocks": len(blocks), "blocks_with_deficits": sum(1 for b in blocks if b["deficits"]),
                        "by_severity": {v: sum(1 for b in blocks if b["severity"] == v) for v in ("high", "medium", "low")},
                        "by_team": {t: sum(1 for b in blocks if any(s["team"] == t for s in b["solutions"]))
                                    for t in ("pollination", "nutrition", "field_health")},
                        "by_solution": {c: sum(1 for b in blocks if any(s["code"] == c for s in b["solutions"]))
                                        for c in ("assisted_pollination", "capture_inspection", "fertiliser",
                                                  "moisture_conservation", "crop_health")}}}
