"""Yield Prediction: block- and estate-level yield adjusted for Module 1 + Module 2 issues, and the expected
recovery after Module 3 solutions.

Three transparent layers per block (nothing is invented; every number is traceable):

Layer A - trained ML baseline
    The active Module 2 Ridge model (monthly `ridge_model.json`, or annual `ridge_annual_model.json`), scored on the
    block's real inputs through the Module 3 simulator internals. `ridge_current` = the model's forecast under the
    block's CURRENT inputs; uncertainty = Module 2 `forecast_interval` (held-out MAE / quantiles).

Layer B - Module 2 issue impact
    * Ridge counterfactual (model-based): where the model has the driver (monthly mode: DRIS NBI + leaf recency),
      the block is re-scored with the imbalance corrected (NBI -> NBI_TARGET, leaf refreshed). A positive gap is the
      model-measured M2 loss. A negative gap (model says fixing would LOWER yield) is reported and counted as 0.
    * Documented agronomic weights for M2 issues the Ridge model has no feature for (acidic soil, individual low
      leaf nutrients, low / excess rainfall, nutrient imbalance in annual mode). See M2_RULES.
    `below_peer_yield` is shown as a driver but carries no extra penalty: that gap is already in the yield history
    the model forecasts from.

Layer C - Module 1 pollination impact (rule-based, NOT trained)
    The historical yield tables carry no camera flower counts, so no model can learn this yet. Bounded agronomic
    penalties from the live M1 signals (AI / census female %, fruit set) are applied on top of Layer A+B. See
    M1_RULES. Labelled as a rule-based adjustment everywhere it is shown.

Outputs (per month and annualised): healthy baseline, issue-adjusted prediction (issues untreated), potential after
Module 3 solutions, recoverable gain, loss breakdown and a confidence range.
"""
from __future__ import annotations

import statistics
from collections import defaultdict
from datetime import date

from . import feature2_service as f2
from . import feature3_service as f3
from . import solutions_service as sol
from .models import Estate

NBI_TARGET = 30.0               # a balanced leaf (DRIS NBI) after a corrective fertiliser plan
LEAF_STALE_YEARS = 2
MAX_M1_PCT = 0.30               # combined pollination penalty cap
MAX_M2_RULE_PCT = 0.20          # combined rule-based M2 penalty cap

# Module 1: code -> (description, penalty function(value) -> fraction, recovery fraction by its M3 solution, solution)
M1_RULES = {
    "low_male_ratio": ("Pollen shortage (few male flowers): poorer fruit set on the next bunches",
                       lambda fp: _clamp((fp - 85.0) / 15.0 * 0.15, 0.03, 0.15), 0.80, "Assisted pollination"),
    "low_fruit_set": ("Incomplete bunch set: bunch weight falls roughly with fruit set below 65%",
                      lambda fs: _clamp((65.0 - fs) / 65.0, 0.03, 0.20), 0.75, "Assisted pollination"),
    "low_female_ratio": ("Stress shifts flowers to male: fewer female bunches later",
                         lambda fp: _clamp((60.0 - fp) / 60.0 * 0.20, 0.02, 0.15), 0.40, "Moisture conservation"),
}
# Module 2 issues the Ridge model has no feature for: code -> (description, fraction, recovery fraction, solution)
M2_RULES = {
    "low_soil_ph": ("Acidic soil (pH < 4.5) locks up nutrients", 0.05, 0.50, "Lime (GML)"),
    "low_leaf": ("Low leaf nutrient (per nutrient, up to 4)", 0.02, 0.60, "Fertiliser plan"),
    "water_deficit": ("Low rainfall (< 100 mm/month, 3-month mean)", 0.05, 0.50, "Moisture conservation"),
    "wet_stress": ("Wet stress (> 350 mm/month with high humidity)", 0.03, 0.50, "Drainage & canopy"),
    "dris_imbalance_rule": ("Leaf nutrients out of balance (annual model has no leaf feature)", 0.04, 0.60, "Fertiliser plan"),
}
RIDGE_RECOVERY = 0.70           # share of the model-measured M2 gap a fertiliser plan recovers within the horizon

LAYER_NOTE = ("Layer A is the trained Module 2 Ridge forecast. Layer B uses the Ridge model itself where it has the "
              "driver (leaf DRIS) plus documented agronomic weights for other Module 2 issues. Layer C (pollination) is a "
              "transparent rule-based adjustment: historical yield records have no camera flower counts, so it is not "
              "a trained prediction. Recovery shares after Module 3 solutions are agronomic assumptions, listed with "
              "every result.")


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


def _combine(fracs: list[float], cap: float) -> float:
    keep = 1.0
    for f in fracs:
        keep *= 1.0 - f
    return min(cap, 1.0 - keep)


def rules_table() -> dict:
    """The documented weights, for the API and the UI."""
    return {
        "m1": [{"code": k, "about": v[0], "recovery_pct": round(v[2] * 100), "solution": v[3]} for k, v in M1_RULES.items()],
        "m2": [{"code": k, "about": v[0], "penalty_pct": round(v[1] * 100, 1), "recovery_pct": round(v[2] * 100),
                "solution": v[3]} for k, v in M2_RULES.items()],
        "ridge_recovery_pct": round(RIDGE_RECOVERY * 100), "nbi_target": NBI_TARGET,
        "caps": {"m1_pct": MAX_M1_PCT * 100, "m2_rule_pct": MAX_M2_RULE_PCT * 100},
    }


# ----------------------------------------------------------------------------------------------- issue layers
def m1_issues(deficits: list[dict], female_pct: float | None, overrides: dict | None = None) -> list[dict]:
    """Pollination penalties from M3 deficits. overrides: {'female_pct': x, 'fruit_set_pct': y} for what-ifs."""
    o = overrides or {}
    out = []
    codes = {d["code"]: d for d in deficits}
    fp = o.get("female_pct", female_pct)
    fs = o.get("fruit_set_pct", codes["low_fruit_set"]["value"] if "low_fruit_set" in codes else None)
    if fp is not None and fp > sol.RULES["female_ratio_high_pct"] and ("low_male_ratio" in codes or "female_pct" in o):
        out.append(("low_male_ratio", f"{fp:.0f}% female flowers", M1_RULES["low_male_ratio"][1](fp)))
    if fs is not None and fs < sol.RULES["fruit_set_low_pct"]:
        out.append(("low_fruit_set", f"fruit set {fs:.0f}%", M1_RULES["low_fruit_set"][1](fs)))
    if fp is not None and fp < sol.RULES["female_ratio_low_pct"] and ("low_female_ratio" in codes or "female_pct" in o):
        out.append(("low_female_ratio", f"{fp:.0f}% female flowers", M1_RULES["low_female_ratio"][1](fp)))
    return [{"code": c, "measured": m, "about": M1_RULES[c][0], "penalty_frac": round(p, 4),
             "recovery_frac": M1_RULES[c][2], "solution": M1_RULES[c][3], "layer": "rule"} for c, m, p in out]


def m2_rule_issues(deficits: list[dict], mode: str) -> list[dict]:
    out = []
    codes = [d["code"] for d in deficits]
    lows = [d for d in deficits if d["code"].startswith("low_leaf_")][:4]
    for d in lows:
        out.append(("low_leaf", d["label"], M2_RULES["low_leaf"][1]))
    for c in ("low_soil_ph", "water_deficit", "wet_stress"):
        if c in codes:
            out.append((c, next(d["label"] for d in deficits if d["code"] == c), M2_RULES[c][1]))
    if mode == "annual" and "dris_imbalance" in codes:
        out.append(("dris_imbalance_rule", "Leaf nutrients out of balance", M2_RULES["dris_imbalance_rule"][1]))
    return [{"code": c, "measured": m, "about": M2_RULES[c][0], "penalty_frac": p, "recovery_frac": M2_RULES[c][2],
             "solution": M2_RULES[c][3], "layer": "rule"} for c, m, p in out]


def combine_layers(ridge_current: float, ridge_gain: float, m1: list[dict], m2r: list[dict], *,
                   ridge_recovery: float = RIDGE_RECOVERY) -> dict:
    """Pure arithmetic of the three layers for one period value (t/Ha). Unit-tested."""
    gain = max(0.0, ridge_gain)
    healthy = ridge_current + gain
    m2_rule_pct = _combine([i["penalty_frac"] for i in m2r], MAX_M2_RULE_PCT)
    m2_rule_loss = healthy * m2_rule_pct
    m2_loss = gain + m2_rule_loss
    m1_pct = _combine([i["penalty_frac"] for i in m1], MAX_M1_PCT)
    m1_loss = (healthy - m2_loss) * m1_pct
    predicted = max(0.0, healthy - m2_loss - m1_loss)
    # recovery: each issue's share of its loss, after its M3 solution
    rec_m2 = gain * ridge_recovery
    tot_rule = sum(i["penalty_frac"] for i in m2r) or 1.0
    rec_m2 += sum(m2_rule_loss * i["penalty_frac"] / tot_rule * i["recovery_frac"] for i in m2r)
    tot_m1 = sum(i["penalty_frac"] for i in m1) or 1.0
    rec_m1 = sum(m1_loss * i["penalty_frac"] / tot_m1 * i["recovery_frac"] for i in m1)
    potential = min(healthy, predicted + rec_m1 + rec_m2)
    return {"healthy": healthy, "predicted": predicted, "potential": potential, "m1_loss": m1_loss, "m2_loss": m2_loss,
            "m2_ridge_loss": gain, "m2_rule_loss": m2_rule_loss, "m1_pct": m1_pct, "m2_rule_pct": m2_rule_pct,
            "recover_m1": rec_m1, "recover_m2": rec_m2}


# ----------------------------------------------------------------------------------------------- estate run
class _Ctx:
    """Everything one estate prediction needs, loaded once."""

    def __init__(self, db, estate_id: int, settings, horizon: int):
        self.est = db.get(Estate, estate_id)
        if self.est is None:
            raise LookupError("estate not found")
        self.settings = settings
        self.data = f3._EstateData(db, estate_id)
        self.mode = self.data.mode
        self.model = (f3._load_monthly_model(db, settings) if self.mode == "monthly"
                      else f3._load_annual_model(db, settings) if self.mode == "annual" else None)
        self.horizon = max(1, min(6, int(horizon))) if self.mode == "monthly" else 12
        try:
            self.analytics = f2.compute_estate_analytics(db, estate_id, settings)
        except Exception:  # noqa: BLE001 - M1 rules still work without M2 analytics
            self.analytics = None
        self.sol = sol.compute_solutions(db, estate_id, settings, analytics=self.analytics)
        self.rows = {r["block_id"]: r for r in (self.analytics or {}).get("blocks", [])}
        self.peer_in = self.clim = None
        if self.mode == "monthly" and self.model is not None:
            raw: dict[int, list[dict]] = defaultdict(list)
            for (_, m), w in self.data.weather.items():
                raw[m].append(w)
            self.clim = {m: {k: statistics.median(x[k] for x in ws) for k in ("rain", "temp", "solar")} for m, ws in raw.items()}
            self.peer_in = f3._peer_inputs(self.data, self.model)

    def params(self, **kw) -> dict:
        return f3._validate({"horizon_months": self.horizon, **kw}, self.mode)

    def ridge(self, block, **kw) -> dict | None:
        p = self.params(**kw)
        if self.mode == "monthly":
            return f3._sim_monthly_block(self.data, block, self.model, p, p["horizon_months"], self.peer_in, self.clim)
        return f3._sim_annual_block(self.data, block, self.model, p)


def _per_month(total: float, ctx: _Ctx) -> float:
    return total / ctx.horizon if ctx.mode == "monthly" else total / 12.0


def _r(v, n=3):
    return None if v is None else round(v, n)


def predict_block(ctx: _Ctx, block_id: int) -> dict:
    b = ctx.data.blocks[block_id]
    sb = next((x for x in ctx.sol["blocks"] if x["block_id"] == block_id), {"deficits": [], "solutions": []})
    deficits = sb.get("deficits", [])
    row = ctx.rows.get(block_id, {})
    out = {"block_id": b.id, "code": b.code, "area_ha": b.area_ha, "severity": sb.get("severity"),
           "primary_issue": sb.get("primary_issue"), "female_pct": sb.get("female_pct"),
           "latest_actual_t_ha": row.get("latest_yield_t_ha"), "latest_period": row.get("latest_year_month"),
           "solutions": [{"code": s["code"], "title": s["title"], "team": s["team"]} for s in sb.get("solutions", [])],
           "available": False}
    if ctx.model is None:
        out["reason"] = "No trained Module 2 yield model on this server."
        return out
    cur = ctx.ridge(b)
    if cur is None:
        out["reason"] = ("Needs 12 mature months of yield history" if ctx.mode == "monthly" else "Needs an annual cohort record")
        return out
    ridge_cur = _per_month(cur["baseline_t_ha"], ctx)
    # Layer B (model part): correct the leaf imbalance in the Ridge inputs
    ridge_gain, ridge_note, nbi = 0.0, None, None
    leaf = row.get("leaf") or {}
    if ctx.mode == "monthly" and leaf:
        nbi = leaf.get("dris_nbi")
        stale = leaf.get("sampling_year") is not None and leaf["sampling_year"] < date.today().year - LEAF_STALE_YEARS
        fix = {}
        if nbi is not None and nbi >= sol.RULES["dris_nbi_high"]:
            fix["nbi_delta"] = max(-300.0, -(nbi - NBI_TARGET))   # simulator limit
        if stale:
            fix["leaf_refresh"] = True
        if fix:
            fx = ctx.ridge(b, **fix)
            raw_gain = _per_month(fx["model_t_ha"] - fx["baseline_t_ha"], ctx) if fx else 0.0
            if raw_gain < 0:
                ridge_note = (f"The Ridge model predicts {abs(raw_gain):.3f} t/Ha/mo LESS if the leaf imbalance is corrected; "
                              "counted as 0 (no model-measured nutrition loss).")
            ridge_gain = max(0.0, raw_gain)
    m1 = m1_issues(deficits, sb.get("female_pct"))
    m2r = m2_rule_issues(deficits, ctx.mode)
    L = combine_layers(ridge_cur, ridge_gain, m1, m2r)
    iv = ctx.model.interval
    if ctx.mode == "monthly":
        lo, hi = f2._apply_interval(L["predicted"], iv)
    else:  # annual interval is in t/Ha/yr
        lo_y, hi_y = f2._apply_interval(L["predicted"] * 12, iv)
        lo, hi = (lo_y / 12 if lo_y is not None else None), (hi_y / 12 if hi_y is not None else None)
    m2_drivers = ([{"code": "dris_imbalance", "measured": f"DRIS NBI {nbi:.0f}" if nbi is not None else "leaf test outdated",
                    "about": "Ridge model re-scored with the leaf imbalance corrected", "loss_t_ha_mo": _r(L["m2_ridge_loss"], 4),
                    "layer": "ridge", "solution": "Fertiliser plan", "recovery_frac": RIDGE_RECOVERY}]
                  if L["m2_ridge_loss"] > 0 else [])
    tot_rule = sum(i["penalty_frac"] for i in m2r) or 1.0
    for i in m2r:
        m2_drivers.append({**i, "loss_t_ha_mo": _r(L["m2_rule_loss"] * i["penalty_frac"] / tot_rule, 4)})
    tot_m1 = sum(i["penalty_frac"] for i in m1) or 1.0
    m1_drivers = [{**i, "loss_t_ha_mo": _r(L["m1_loss"] * i["penalty_frac"] / tot_m1, 4)} for i in m1]
    info = [{"code": d["code"], "label": d["label"]} for d in deficits if d["code"] == "below_peer_yield"]
    out.update({
        "available": True,
        "ridge_forecast_t_ha_mo": _r(ridge_cur),
        "baseline_t_ha_mo": _r(L["healthy"]), "baseline_t_ha_yr": _r(L["healthy"] * 12),
        "predicted_t_ha_mo": _r(L["predicted"]), "predicted_t_ha_yr": _r(L["predicted"] * 12),
        "potential_t_ha_mo": _r(L["potential"]), "potential_t_ha_yr": _r(L["potential"] * 12),
        "low_t_ha": _r(lo), "high_t_ha": _r(hi),
        "m1_loss_t_ha": _r(L["m1_loss"], 4), "m1_loss_pct": _r(L["m1_pct"] * 100, 1),
        "m2_loss_t_ha": _r(L["m2_loss"], 4), "m2_loss_pct": _r(L["m2_loss"] / L["healthy"] * 100 if L["healthy"] else 0, 1),
        "recoverable_gain_t_ha_mo": _r(L["potential"] - L["predicted"], 4),
        "recoverable_gain_t_ha_yr": _r((L["potential"] - L["predicted"]) * 12, 3),
        "loss_breakdown": {"m1_pollination_loss": _r(L["m1_loss"], 4), "m2_nutrition_climate_loss": _r(L["m2_loss"], 4),
                           "m2_model_part": _r(L["m2_ridge_loss"], 4), "m2_rule_part": _r(L["m2_rule_loss"], 4)},
        "m1_drivers": m1_drivers, "m2_drivers": m2_drivers, "info_drivers": info,
        "m1_reason": "; ".join(f"{i['measured']}: {i['about']}" for i in m1) or None,
        "ridge_note": ridge_note, "horizon_months": ctx.horizon,
    })
    return out


def _wavg(rows, key):
    vals = [(r[key], r["area_ha"] or 1.0) for r in rows if r.get(key) is not None]
    w = sum(a for _, a in vals)
    return round(sum(v * a for v, a in vals) / w, 4) if w else None


def overview(db, estate_id: int, settings, horizon: int = 1) -> dict:
    ctx = _Ctx(db, estate_id, settings, horizon)
    blocks = [predict_block(ctx, bid) for bid in ctx.data.blocks]
    blocks.sort(key=lambda r: (len(r["code"]), r["code"]))
    ok = [r for r in blocks if r["available"]]
    gain_t = sum((r["recoverable_gain_t_ha_yr"] or 0) * (r["area_ha"] or 0) for r in ok)
    kpis = {
        "predicted_t_ha_mo": _wavg(ok, "predicted_t_ha_mo"), "predicted_t_ha_yr": _wavg(ok, "predicted_t_ha_yr"),
        "baseline_t_ha_yr": _wavg(ok, "baseline_t_ha_yr"),
        "potential_t_ha_mo": _wavg(ok, "potential_t_ha_mo"), "potential_t_ha_yr": _wavg(ok, "potential_t_ha_yr"),
        "recoverable_gain_t_ha_yr": _wavg(ok, "recoverable_gain_t_ha_yr"),
        "recoverable_gain_t_yr": round(gain_t, 1),
        "m1_loss_t_ha_mo": _wavg(ok, "m1_loss_t_ha"), "m2_loss_t_ha_mo": _wavg(ok, "m2_loss_t_ha"),
        "blocks_m1_loss": sum(1 for r in ok if (r["m1_loss_t_ha"] or 0) > 0),
        "blocks_m2_loss": sum(1 for r in ok if (r["m2_loss_t_ha"] or 0) > 0),
        "blocks_predicted": len(ok), "blocks_total": len(blocks),
    }
    return {"estate": {"id": ctx.est.id, "name": ctx.est.name}, "mode": ctx.mode,
            "unit_mo": "t/Ha/mo", "unit_yr": "t/Ha/yr", "horizon_months": ctx.horizon,
            "model": ctx.model.meta if ctx.model else None, "kpis": kpis, "blocks": blocks,
            "rules": rules_table(), "layers_note": LAYER_NOTE}


def block_prediction(db, estate_id: int, block_id: int, settings, horizon: int = 1) -> dict:
    ctx = _Ctx(db, estate_id, settings, horizon)
    if block_id not in ctx.data.blocks:
        raise LookupError("block not found in this estate")
    p = predict_block(ctx, block_id)
    hist = [{"period": f"{y.year}-{y.month:02d}", "t_ha": round(y.yield_t_ha, 3)} for y in ctx.data.y_by_blk.get(block_id, [])][-24:] \
        if ctx.mode == "monthly" else [{"period": str(a.year), "t_ha": round(a.yield_t_ha / 12, 3)} for a in ctx.data.a_by_blk.get(block_id, [])]
    return {"estate": {"id": ctx.est.id, "name": ctx.est.name}, "mode": ctx.mode, "model": ctx.model.meta if ctx.model else None,
            "prediction": p, "history": hist, "rules": rules_table(), "layers_note": LAYER_NOTE}


def simulate(db, payload: dict, settings) -> dict:
    """What-if: Module 3 Ridge simulator (rain / NBI / leaf refresh / harvest recovery / horizon) + M1 and M2 recovery."""
    estate_id, block_id = payload["estate_id"], payload.get("block_id")
    horizon = int(payload.get("horizon_months") or 1)
    ctx = _Ctx(db, estate_id, settings, horizon)
    if block_id is not None and block_id not in ctx.data.blocks:
        raise LookupError("block not found in this estate")
    sim = f3.run_simulation(db, estate_id, {**{k: payload.get(k) for k in (
        "rain_delta_pct", "nbi_delta", "leaf_refresh", "harvest_recovery_pct", "target_rain_mm")},
        "horizon_months": horizon, "block_id": block_id}, settings)
    targets = [block_id] if block_id is not None else list(ctx.data.blocks)
    preds = [predict_block(ctx, bid) for bid in targets]
    preds = [p for p in preds if p["available"]]
    if not preds:
        raise ValueError("no block has enough yield history to predict")
    poll, fert, moist = (bool(payload.get("assisted_pollination_applied")), bool(payload.get("fertiliser_applied")),
                         bool(payload.get("moisture_conservation_applied")))
    ov = {k: float(payload[k]) for k in ("target_fruit_set_pct", "target_female_pct") if payload.get(k) is not None}
    def fracs(sb, o, apply):
        m1 = m1_issues(sb["deficits"], sb.get("female_pct"), o)
        m2r = m2_rule_issues(sb["deficits"], ctx.mode)
        if apply:
            cut = lambda i, on: {**i, "penalty_frac": i["penalty_frac"] * (1 - i["recovery_frac"])} if on else i  # noqa: E731
            m1 = [cut(i, (poll and i["solution"] == "Assisted pollination") or (moist and i["solution"] == "Moisture conservation")) for i in m1]
            m2r = [cut(i, (fert and i["solution"] in ("Fertiliser plan", "Lime (GML)")) or
                       (moist and i["solution"] in ("Moisture conservation", "Drainage & canopy"))) for i in m2r]
        return (1 - _combine([i["penalty_frac"] for i in m1], MAX_M1_PCT)) * (1 - _combine([i["penalty_frac"] for i in m2r], MAX_M2_RULE_PCT))

    o = {}
    if "target_fruit_set_pct" in ov:
        o["fruit_set_pct"] = ov["target_fruit_set_pct"]
    if "target_female_pct" in ov:
        o["female_pct"] = ov["target_female_pct"]
    k = sim["kpis"]
    ridge_ratio = (k["harvest_adjusted_t_ha"] / k["baseline_t_ha"]) if k["baseline_t_ha"] else 1.0
    band = ((k["model_low_t_ha"] / k["model_t_ha"]) if k["model_low_t_ha"] is not None and k["model_t_ha"] else None,
            (k["model_high_t_ha"] / k["model_t_ha"]) if k["model_high_t_ha"] is not None and k["model_t_ha"] else None)
    cur_sum = new_sum = w = 0.0
    m1_new = m2_new = 0.0
    for p in preds:
        sb = next(x for x in ctx.sol["blocks"] if x["block_id"] == p["block_id"])
        a = p["area_ha"] or 1.0
        cur = p["predicted_t_ha_mo"]
        f_now, f_new = fracs(sb, {}, False), fracs(sb, o, True)
        cur_sum += cur * a
        new_sum += cur * ridge_ratio * (f_new / f_now if f_now else 1.0) * a
        w += a
    current, predicted = cur_sum / w, new_sum / w
    return {"estate": {"id": ctx.est.id, "name": ctx.est.name}, "mode": ctx.mode, "scope": sim["scope"],
            "block": sim["block"], "horizon_months": sim["horizon_months"],
            "params": {**sim["params"], "assisted_pollination_applied": poll, "fertiliser_applied": fert,
                       "moisture_conservation_applied": moist, **ov},
            "current_predicted_t_ha_mo": round(current, 4), "current_predicted_t_ha_yr": round(current * 12, 3),
            "simulated_t_ha_mo": round(predicted, 4), "simulated_t_ha_yr": round(predicted * 12, 3),
            "change_t_ha_mo": round(predicted - current, 4), "change_t_ha_yr": round((predicted - current) * 12, 3),
            "low_t_ha_mo": None if band[0] is None else round(predicted * band[0], 4),
            "high_t_ha_mo": None if band[1] is None else round(predicted * band[1], 4),
            "ridge_change_pct": round((ridge_ratio - 1) * 100, 2),
            "trajectory": sim["trajectory"], "honesty_notes": [*sim["honesty_notes"], LAYER_NOTE]}
