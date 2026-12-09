"""Module 3 - Block solution engine.

Turns the measured Module 1 signals (captures, AI / census sex ratio, fruit set) and Module 2 signals (leaf DRIS
status, rainfall, yield vs age peer) into (a) a structured list of active field deficits per block and (b) concrete,
rule-based solution recommendations that a manager can hand to a worker as a Module 4 task.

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
from .models import Block, Estate

RULES = {
    "female_ratio_high_pct": 85.0,   # > 85 % female -> male (pollen) shortage -> assisted pollination
    "female_ratio_low_pct": 60.0,    # < 60 % female -> stress-driven male shift -> moisture + K support
    "fruit_set_low_pct": 65.0,       # measured fruit set < 65 % -> pollination deficit
    "min_sexed_flowers": 5,          # smaller samples are too noisy to call a ratio
    "capture_stale_days": 90,        # no capture in 90 days -> camera / Meta-glasses capture
    "below_peer_pct": -10.0,         # 12-month yield > 10 % below age peers
    "rain_low_mm_month": 100.0,      # mean of the last 3 reported months below 100 mm -> moisture stress
}

FERTILISER = {  # nutrient -> (product, indicative dose range kg/palm/yr for mature palms, how)
    "N": ("Urea (46 % N)", "1.0-1.5", "split in 2-3 rounds in the weeded palm circle"),
    "P": ("Rock phosphate (CIRP)", "1.0-1.5", "one round, broadcast in the palm circle / frond heap edge"),
    "K": ("Muriate of potash (MOP, 60 % K2O)", "1.5-2.5", "split in 2-3 rounds; avoid the driest months"),
    "Mg": ("Kieserite (27 % MgO)", "0.75-1.5", "split in 2 rounds"),
    "B_ppm": ("Borate (e.g. sodium borate)", "0.05-0.10", "one round, spread evenly in the palm circle"),
}
NUTRIENT_NAME = {"N": "Nitrogen", "P": "Phosphorus", "K": "Potassium", "Mg": "Magnesium", "B_ppm": "Boron"}


def _solution(code: str, title: str, module: str, detail: str, **extra) -> dict:
    return {"code": code, "title": title, "module": module, "detail": detail, **extra}


def _rain_signal(analytics: dict) -> dict | None:
    pts = [m for m in analytics.get("monthly_series", []) if m.get("rain_mm") is not None][-3:]
    if len(pts) < 3:
        return None
    mean = round(sum(m["rain_mm"] for m in pts) / 3, 1)
    return {"mean_mm_month": mean, "months": [m["ym"] for m in pts]}


def block_solutions(row: dict, rain: dict | None, today: date) -> tuple[list[dict], list[dict]]:
    """Deficits + solutions for one analytics block row (pure function, unit-tested)."""
    deficits, sols = [], []
    f1 = row.get("f1_pollination") or {}
    # ---------------- Module 1 ----------------
    sexed_census = (f1.get("male_tags") or 0) + (f1.get("female_tags") or 0)
    sexed_ai = (f1.get("ai_male") or 0) + (f1.get("ai_female") or 0)
    ratio, ratio_src = None, None
    if sexed_census >= RULES["min_sexed_flowers"]:
        ratio, ratio_src = f1.get("sex_ratio_female_pct"), f"field census ({sexed_census} sexed inflorescences)"
    elif sexed_ai >= RULES["min_sexed_flowers"]:
        ratio, ratio_src = f1.get("ai_sex_ratio_female_pct"), f"AI Stage-2 classifier ({sexed_ai} sexed detections)"
    fs = f1.get("fruit_set_pct")
    pollination_needed = False
    if ratio is not None and ratio > RULES["female_ratio_high_pct"]:
        deficits.append({"code": "low_male_ratio", "module": "M1", "label": f"Few male flowers: {ratio}% female",
                         "value": ratio, "source": ratio_src})
        pollination_needed = True
    if fs is not None and fs < RULES["fruit_set_low_pct"]:
        deficits.append({"code": "low_fruit_set", "module": "M1", "label": f"Low fruit set: {fs}%", "value": fs,
                         "source": "field census bunch analysis"})
        pollination_needed = True
    if pollination_needed:
        sols.append(_solution(
            "assisted_pollination", "Assisted pollination", "M1",
            "Collect fresh pollen from male inflorescences at anthesis (or stored viable pollen), mix with talc and "
            "dust / spray it onto receptive female inflorescences. Repeat over 2-4 rounds, 2-3 days apart, while "
            "females are receptive.", rounds="2-4", executed_as="pollen_spray"))
    low_female = ratio is not None and ratio < RULES["female_ratio_low_pct"]
    if low_female:
        deficits.append({"code": "low_female_ratio", "module": "M1", "label": f"Few female flowers: {ratio}% female",
                         "value": ratio, "source": ratio_src})
    last = f1.get("last_capture")
    stale = last is None or date.fromisoformat(last) < today - timedelta(days=RULES["capture_stale_days"])
    if stale:
        deficits.append({"code": "no_recent_capture", "module": "M1",
                         "label": "No capture yet" if last is None else f"Last capture {last}", "value": last,
                         "source": "Module 1 observations"})
        sols.append(_solution(
            "capture_inspection", "Camera / Meta-glasses capture", "M1",
            "Walk the block and capture close-up photos of open inflorescences with the field camera or Meta smart "
            "glasses so the AI can count flowers and measure the male / female ratio.", executed_as="no_action"))
    # ---------------- Module 2 ----------------
    leaf = row.get("leaf") or {}
    for k, st in (leaf.get("statuses") or {}).items():
        if st == "low" and k in FERTILISER:
            prod, dose, how = FERTILISER[k]
            deficits.append({"code": f"low_leaf_{k.split('_')[0].lower()}", "module": "M2",
                             "label": f"Low leaf {NUTRIENT_NAME[k]} (sampled {leaf.get('sampled_on')})",
                             "value": leaf.get(f"{k.split('_')[0].lower()}_{'ppm' if k == 'B_ppm' else 'pct'}"),
                             "source": f"leaf analysis {leaf.get('sampling_year')} (DRIS NBI {leaf.get('dris_nbi')})"})
            sols.append(_solution(
                "fertiliser", f"{NUTRIENT_NAME[k]} fertiliser", "M2",
                f"Apply {prod}, {how}. Indicative dose {dose} kg/palm/yr for mature palms - the agronomist confirms "
                f"the final dose from the leaf and soil results.", product=prod, nutrient_focus=k.split("_")[0],
                dose_kg_per_palm_range=dose, dose_is_indicative=True, executed_as="fertiliser"))
    dry = rain is not None and rain["mean_mm_month"] < RULES["rain_low_mm_month"]
    if dry:
        deficits.append({"code": "moisture_stress", "module": "M2",
                         "label": f"Low rainfall: {rain['mean_mm_month']} mm/month ({', '.join(rain['months'])})",
                         "value": rain["mean_mm_month"], "source": "estate weather (Open-Meteo / W1 monthly)"})
    if dry or low_female:
        sols.append(_solution(
            "moisture_conservation", "Moisture conservation + potassium support", "M2",
            "Mulch with empty fruit bunches (EFB) in the palm circle / inter-rows, keep frond heaps, dig or clear "
            "silt pits and check drainage; make sure potassium (MOP) and the nutrition programme are up to date.",
            executed_as="moisture_pruning"))
    vp = row.get("vs_peer_pct")
    if vp is not None and vp < RULES["below_peer_pct"]:
        deficits.append({"code": "below_peer_yield", "module": "M2", "label": f"Yield {vp}% vs age peers",
                         "value": vp, "source": f"12-month yield {row.get('avg_12m_t_ha')} t/Ha"})
        if not sols or all(s["code"] == "capture_inspection" for s in sols):
            sols.append(_solution(
                "general_inspection", "Yield-gap inspection", "M2",
                "Inspect for the cause of the yield gap: harvesting standard, pests / disease, palm damage, "
                "water-logging or drought, and record what is found.", executed_as="no_action"))
    return deficits, sols


def compute_solutions(db, estate_id: int, settings) -> dict:
    est = db.get(Estate, estate_id)
    if est is None:
        raise LookupError("estate not found")
    error = None
    try:
        a = f2.compute_estate_analytics(db, estate_id, settings)
        rows = a["blocks"]
    except Exception as e:  # noqa: BLE001 - no yield/leaf data still allows Module 1 rules
        error, a = str(e), {"monthly_series": []}
        ctx = f2._f1_context_by_block(db, estate_id)
        rows = [{"block_id": b.id, "code": b.code, "f1_pollination": ctx.get(b.id, {})}
                for b in db.scalars(select(Block).where(Block.estate_id == estate_id).order_by(Block.code))]
    rain = _rain_signal(a)
    today = date.today()
    blocks = []
    for r in rows:
        d, s = block_solutions(r, rain, today)
        blocks.append({"block_id": r["block_id"], "code": r["code"], "deficits": d, "solutions": s})
    blocks.sort(key=lambda b: (-sum(1 for x in b["deficits"] if x["code"] != "no_recent_capture"), -len(b["deficits"]), b["code"]))
    return {"estate": {"id": est.id, "name": est.name, "data_class": est.data_class}, "rules": RULES,
            "rain": rain, "analytics_error": error, "blocks": blocks,
            "summary": {"blocks": len(blocks), "blocks_with_deficits": sum(1 for b in blocks if b["deficits"]),
                        "by_solution": {c: sum(1 for b in blocks if any(s["code"] == c for s in b["solutions"]))
                                        for c in ("assisted_pollination", "fertiliser", "moisture_conservation",
                                                  "capture_inspection", "general_inspection")}}}
