"""Module 3 (Scenario Simulator) service.

Counterfactual what-if simulation built strictly on the Module 2 evaluated Ridge models:

* **ML model forecast** - produced only by perturbing real input features (rainfall lags, DRIS / leaf
  recency, annual water deficit and fertiliser) and re-scoring the loaded monthly or annual Ridge model.
* **Operational harvest sensitivity** - a transparent post-model multiplier
  (`harvest_adjusted = model_yield * harvest_recovery_pct / 100`), reported as its own layer and never
  presented as a trained prediction.

Uncertainty bands reuse Module 2's convention (`feature2_service.forecast_interval`) and
out-of-distribution warnings flag any simulated driver outside the estate's observed range.
"""
from __future__ import annotations

import statistics
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from sqlalchemy import select

from . import feature2_service as f2
from .models import Block, Estate
from .models_f2 import BlockYieldRecord, CohortAnnualMetric, EstateWeatherMonthly, LeafSampleRecord
from .models_f3 import ScenarioRun

WEATHER_FEATURES = {"rain_lag1", "rain_3m_sum", "rain_lag6", "rain_lag12", "temp_lag1", "solar_lag1"}
NUTRITION_FEATURES = {"has_leaf", "years_since_leaf", "leaf_n", "leaf_p", "leaf_k", "leaf_mg", "dris_nbi", "dris_k"}
CARRYOVER_FEATURES = {"lag_1m", "lag_2m", "lag_3m", "lag_12m", "roll_3m", "roll_6m", "roll_12m", "roll_12m_std",
                      "block_rel_peer", "prev_yield_t_ha", "prev_abw_kg", "prev_bunch_no"}
DRIVER_LABELS = {
    "climate": "Climate (rainfall / water deficit)",
    "nutrition": "Nutrition (DRIS / fertiliser)",
    "interaction": "Fertiliser x rainfall interaction",
    "carryover": "Autoregressive carryover",
    "other": "Other / zero-floor clipping",
    "harvest_recovery": "Harvest round recovery (operational)",
}
MIN_MONTHLY_HISTORY = 12


def _group(feature: str) -> str:
    if feature in WEATHER_FEATURES or feature == "prev_water_deficit_mm":
        return "climate"
    if feature in NUTRITION_FEATURES or feature == "prev_fert_kg_palm":
        return "nutrition"
    if feature == "prev_fert_x_rain_ok":
        return "interaction"
    if feature in CARRYOVER_FEATURES:
        return "carryover"
    return "other"


@dataclass
class _Ridge:
    kind: str
    names: list[str]
    mu: np.ndarray
    sd: np.ndarray
    w: np.ndarray
    bias: float
    interval: dict | None
    meta: dict
    extra: dict = field(default_factory=dict)

    def score(self, x: np.ndarray) -> float:
        return float(max(0.0, ((x - self.mu) / self.sd) @ self.w + self.bias))

    def contributions(self, x_base: np.ndarray, x_sim: np.ndarray) -> dict[str, float]:
        out: dict[str, float] = defaultdict(float)
        for name, c in zip(self.names, self.w * (x_sim - x_base) / self.sd):
            if c:
                out[_group(name)] += float(c)
        return out


def _ridge_from(kind: str, art: dict, names: list[str], interval: dict | None, meta: dict, **extra) -> _Ridge:
    m = _Ridge(kind, names, np.array(art["mean"], dtype=np.float64), np.array(art["std"], dtype=np.float64),
               np.array(art["weights"], dtype=np.float64), float(art["bias"]), interval, meta, extra)
    m.meta["caveats"] = _sign_caveats(m)
    return m


def _sign_caveats(m: _Ridge) -> list[str]:
    """Flag learned climate responses that run against agronomic expectation (the model is shown as-is, not altered)."""
    eff = {n: float(w / sd) for n, w, sd in zip(m.names, m.w, m.sd)}
    out = []
    if m.kind == "annual" and eff.get("prev_water_deficit_mm", 0.0) < 0:
        out.append("This annual model learned that a larger water deficit (drier year) raises next-year yield. That runs "
                   "against agronomic expectation and likely reflects its small single-year training split: do not use "
                   "its drought response for decisions.")
    if m.kind == "monthly" and sum(eff.get(n, 0.0) for n in ("rain_lag1", "rain_3m_sum", "rain_lag6", "rain_lag12")) < 0:
        out.append("This monthly model's combined rainfall response is negative (more rain lowers forecast yield). Treat "
                   "rainfall scenarios with caution.")
    return out


def _interval_meta(iv: dict | None) -> dict | None:
    return {"coverage": iv["coverage"], "basis": iv["basis"]} if iv else None


def _load_monthly_model(db, settings) -> _Ridge | None:
    mv, art, peers = f2.load_active_f2_model(db, settings)
    if not art:
        return None
    run_dir = f2.resolve_run_dir(mv, "ridge_model.json", settings.data_dir / "runs" / "feature2" / "yield_baseline_v1")
    iv = f2.forecast_interval(f2._read_json(run_dir / "eval_summary.json"))
    meta = {"name": mv.name if mv else "feature2-yield-baseline (unregistered)", "kind": "monthly Ridge",
            "metrics": (mv.metrics if mv else {}) or {}, "interval": _interval_meta(iv)}
    return _ridge_from("monthly", art, art["feature_names"], iv, meta, peers=peers or {}, seed_types=art.get("seed_types", []))


def _load_annual_model(db, settings) -> _Ridge | None:
    mv = f2.load_active_annual_mv(db)
    run_dir = f2.resolve_run_dir(mv, "ridge_annual_model.json", settings.data_dir / "runs" / "feature2" / "phc_annual_v1")
    art = f2._read_json(run_dir / "ridge_annual_model.json")
    if not art:
        return None
    summary = f2._read_json(run_dir / "phc_eval_summary.json")
    iv = f2.forecast_interval(summary)
    metrics = (mv.metrics if mv else None) or (
        {"source": summary.get("split"), **{f"test_{k}": v for k, v in (summary.get("holdout") or summary.get("ridge_test_2023") or {}).items()
                                            if k in ("mae", "rmse", "r2")}} if summary else {})
    meta = {"name": mv.name if mv else "feature2-phc-annual-ridge-v1", "kind": "annual cohort Ridge",
            "metrics": metrics, "interval": _interval_meta(iv)}
    return _ridge_from("annual", art, art.get("feature_names") or f2.ANNUAL_FEATURES, iv, meta)


def _bounds(vals: list[float]) -> dict | None:
    v = sorted(x for x in vals if x is not None)
    if not v:
        return None
    return {"min": round(v[0], 3), "p25": round(float(np.quantile(v, 0.25)), 3), "median": round(statistics.median(v), 3),
            "p75": round(float(np.quantile(v, 0.75)), 3), "max": round(v[-1], 3), "n": len(v)}


# --------------------------------------------------------------------------------------------- estate data
class _EstateData:
    def __init__(self, db, estate_id: int):
        self.estate = db.get(Estate, estate_id)
        if self.estate is None:
            raise LookupError("estate not found")
        self.blocks = {b.id: b for b in db.scalars(select(Block).where(Block.estate_id == estate_id).order_by(Block.code))}
        self.yields = db.scalars(select(BlockYieldRecord).where(BlockYieldRecord.estate_id == estate_id)
                                 .order_by(BlockYieldRecord.year, BlockYieldRecord.month)).all()
        self.annual = [] if self.yields else db.scalars(
            select(CohortAnnualMetric).where(CohortAnnualMetric.estate_id == estate_id, CohortAnnualMetric.is_budget == False)  # noqa: E712
            .order_by(CohortAnnualMetric.year)).all()
        self.mode = "monthly" if self.yields else ("annual" if self.annual else "empty")
        self.weather: dict[tuple[int, int], dict] = {}
        self.leaves: dict[int, list[LeafSampleRecord]] = defaultdict(list)
        if self.mode == "monthly":
            for w in db.scalars(select(EstateWeatherMonthly).where(EstateWeatherMonthly.estate_id == estate_id)):
                self.weather[(w.year, w.month)] = {"rain": w.rain_mm_month, "temp": w.temp_c, "solar": w.solar_mj_m2_day}
            for ls in db.scalars(select(LeafSampleRecord).where(LeafSampleRecord.estate_id == estate_id)):
                self.leaves[ls.block_id].append(ls)
        self.y_by_blk: dict[int, list[BlockYieldRecord]] = defaultdict(list)
        for y in self.yields:
            self.y_by_blk[y.block_id].append(y)
        self.a_by_blk: dict[int, list[CohortAnnualMetric]] = defaultdict(list)
        for a in self.annual:
            self.a_by_blk[a.block_id].append(a)

    # Observed historical ranges used for OOD checks and data-grounded presets
    def bounds(self) -> dict:
        if self.mode == "monthly":
            return {
                "rain_mm_month": _bounds([w["rain"] for w in self.weather.values()]),
                "dris_nbi": _bounds([ls.dris_nbi for lst in self.leaves.values() for ls in lst]),
            }
        if self.mode == "annual":
            return {
                "water_deficit_mm": _bounds([a.water_deficit_mm for a in self.annual]),
                "fert_kg_per_palm": _bounds([a.fert_kg_per_palm for a in self.annual]),
            }
        return {}

    def block_list(self) -> list[dict]:
        out = []
        for b in self.blocks.values():
            if self.mode == "monthly":
                mature = [r for r in self.y_by_blk.get(b.id, []) if r.plant_status != "TBM"]
                if len(mature) < MIN_MONTHLY_HISTORY:
                    continue
                latest = f"{mature[-1].year}-{mature[-1].month:02d}"
            elif self.mode == "annual":
                seq = self.a_by_blk.get(b.id, [])
                if not seq:
                    continue
                latest = str(seq[-1].year)
            else:
                continue
            out.append({"block_id": b.id, "code": b.code, "area_ha": b.area_ha, "latest_period": latest})
        return out


def _presets(mode: str, bounds: dict) -> list[dict]:
    if mode == "monthly":
        nbi = bounds.get("dris_nbi")
        nbi_shift = round(nbi["p25"] - nbi["median"], 2) if nbi else 0.0
        return [
            {"key": "severe_drought", "label": "Severe Drought", "params": {"rain_delta_pct": -50.0},
             "description": "Rainfall 50% below baseline for every simulated month."},
            {"key": "normal", "label": "Normal Weather", "params": {"rain_delta_pct": 0.0},
             "description": "Observed / calendar-median rainfall, current nutrition, timely harvest."},
            {"key": "balanced", "label": "Balanced Fertiliser + Rain",
             "params": {"rain_delta_pct": 10.0, "nbi_delta": nbi_shift, "leaf_refresh": bool(nbi)},
             "description": "Rainfall +10% and DRIS NBI moved to the estate's best-quartile (p25) balance."},
            {"key": "delayed_harvest", "label": "Delayed Harvest Stress", "params": {"harvest_recovery_pct": 90.0},
             "description": "Missed / delayed harvest rounds recover only 90% of model yield (operational layer)."},
        ]
    if mode == "annual":
        wd, fert = bounds.get("water_deficit_mm"), bounds.get("fert_kg_per_palm")
        return [
            {"key": "severe_drought", "label": "Severe Drought",
             "params": {"water_deficit_mm": wd["min"]} if wd else {},
             "description": "Water deficit at the worst year observed on this estate."},
            {"key": "normal", "label": "Normal Weather",
             "params": {"water_deficit_mm": wd["median"]} if wd else {},
             "description": "Median observed water deficit, current fertiliser, timely harvest."},
            {"key": "balanced", "label": "Balanced Fertiliser + Rain",
             "params": {**({"water_deficit_mm": wd["median"]} if wd else {}), **({"fert_kg_per_palm": fert["p75"]} if fert else {})},
             "description": "Median water deficit with fertiliser at the estate's upper-quartile (p75) rate."},
            {"key": "delayed_harvest", "label": "Delayed Harvest Stress", "params": {"harvest_recovery_pct": 90.0},
             "description": "Missed / delayed harvest rounds recover only 90% of model yield (operational layer)."},
        ]
    return []


def get_simulator_context(db, estate_id: int, settings) -> dict:
    data = _EstateData(db, estate_id)
    model = (_load_monthly_model(db, settings) if data.mode == "monthly"
             else _load_annual_model(db, settings) if data.mode == "annual" else None)
    bounds = data.bounds()
    return {
        "estate": {"id": data.estate.id, "name": data.estate.name, "data_class": data.estate.data_class},
        "mode": data.mode,
        "unit": "t/Ha/mo" if data.mode == "monthly" else "t/Ha/yr",
        "max_horizon": 6 if data.mode == "monthly" else 1,
        "blocks": data.block_list(),
        "bounds": bounds,
        "model": model.meta if model else None,
        "presets": _presets(data.mode, bounds),
    }


# --------------------------------------------------------------------------------------------- simulation
def _ood(driver: str, label: str, values: list[float], b: dict | None, unit: str) -> dict | None:
    if not b or not values:
        return None
    lo, hi = min(values), max(values)
    if lo >= b["min"] - 1e-9 and hi <= b["max"] + 1e-9:
        return None
    shown = f"{lo:.1f}" if abs(lo - hi) < 1e-9 else f"{lo:.1f}-{hi:.1f}"
    return {"driver": driver, "simulated_min": round(lo, 3), "simulated_max": round(hi, 3),
            "observed_min": b["min"], "observed_max": b["max"],
            "message": f"Simulated {label} {shown} {unit} is outside this estate's observed range "
                       f"{b['min']:.1f}-{b['max']:.1f} {unit} (n={b['n']}): the model is extrapolating."}


def _peer_inputs(data: _EstateData, model: _Ridge):
    peers = model.extra.get("peers") or {}
    trained_age = {int(k): float(v) for k, v in peers.get("age_median_train", {}).items()}
    age_agg: dict[int, list[float]] = defaultdict(list)
    for y in data.yields:
        if y.plant_status != "TBM" and y.plant_age_years is not None:
            age_agg[y.plant_age_years].append(y.yield_t_ha)
    estate_age = {a: statistics.median(v) for a, v in age_agg.items()}
    global_med = (statistics.median(v for vals in age_agg.values() for v in vals)
                  if age_agg else float(peers.get("global_train_median", 1.35)))
    return {**trained_age, **estate_age}, peers.get("age_month_median_train", {}), global_med


def _sim_monthly_block(data, b, model, p, horizon, peer_in, clim) -> dict | None:
    rows = data.y_by_blk.get(b.id, [])
    mature = [r for r in rows if r.plant_status != "TBM"]
    if len(mature) < MIN_MONTHLY_HISTORY:
        return None
    last = mature[-1]
    age0 = last.plant_age_years if last.plant_age_years is not None else (
        (last.year - b.planting_year) if b.planting_year else 12)
    age_median, am_median, global_med = peer_in
    ymap_b = {(r.year, r.month): r.yield_t_ha for r in rows}
    ymap_s = dict(ymap_b)
    w_base = dict(data.weather)
    w_sim = dict(data.weather)
    sim_rain: list[float] = []
    # Scenario months are those after the last observed yield month that feed the rain lags of the horizon.
    for k in range(1, horizon):
        ym = f2._ym_shift(last.year, last.month, k)
        base_w = data.weather.get(ym) or clim.get(ym[1])
        if base_w is None:
            continue
        w_base[ym] = base_w
        rain = p["target_rain_mm"] if p.get("target_rain_mm") is not None else base_w["rain"] * (1.0 + p["rain_delta_pct"] / 100.0)
        rain = max(0.0, rain)
        w_sim[ym] = {**base_w, "rain": rain}
        sim_rain.append(rain)

    steps, contrib, sim_nbi = [], defaultdict(float), []
    for h in range(1, horizon + 1):
        ty, tm = f2._ym_shift(last.year, last.month, h)
        common = dict(year=ty, month=tm, age=age0 + (ty - last.year), area_ha=b.area_ha or last.area_ha or 20.0,
                      palms_per_ha=last.palms_per_ha or 136.0, seed_type=last.seed_type,
                      leaf_samples=data.leaves.get(b.id, []), age_median=age_median, age_month_median=am_median,
                      global_med=global_med, seed_types=model.extra.get("seed_types", []), feature_names=model.names)
        xb, _ = f2._build_feature_vector(yield_map=ymap_b, weather_map=w_base, **common)
        xs, feat = f2._build_feature_vector(yield_map=ymap_s, weather_map=w_sim, **common)
        if xb is None or xs is None:
            return None
        if feat.get("has_leaf"):
            if p.get("nbi_delta"):
                feat["dris_nbi"] = max(0.0, feat["dris_nbi"] + p["nbi_delta"])
            if p.get("leaf_refresh"):
                feat["years_since_leaf"] = 0.0
            sim_nbi.append(feat["dris_nbi"])
            xs = np.array([feat.get(c, 0.0) for c in model.names], dtype=np.float64)
        yb, ys = model.score(xb), model.score(xs)
        ymap_b[(ty, tm)], ymap_s[(ty, tm)] = yb, ys
        c = model.contributions(xb, xs)
        c["other"] += (ys - yb) - sum(c.values())  # zero-floor clipping residual, usually 0
        for g, v in c.items():
            contrib[g] += v
        steps.append(_step(f"{ty}-{tm:02d}", yb, ys, p["harvest_recovery_pct"], model.interval))
    return _block_result(b, steps, contrib, p, sim_rain=sim_rain, sim_nbi=sim_nbi, has_leaf=bool(data.leaves.get(b.id)))


def _sim_annual_block(data, b, model, p) -> dict | None:
    seq = data.a_by_blk.get(b.id, [])
    if not seq:
        return None
    latest = seq[-1]
    t_age = (latest.plant_age_years + 1) if latest.plant_age_years is not None else 10
    xb = f2._annual_feature_vector(latest, b.area_ha, t_age)
    sim_prev = SimpleNamespace(**{k: getattr(latest, k) for k in (
        "water_deficit_mm", "fert_kg_per_palm", "area_ha", "sph", "yield_t_ha", "abw_kg", "bunch_no_per_palm")})
    if p.get("water_deficit_mm") is not None:
        sim_prev.water_deficit_mm = p["water_deficit_mm"]
    if p.get("fert_kg_per_palm") is not None:
        sim_prev.fert_kg_per_palm = p["fert_kg_per_palm"]
    elif p.get("fert_delta_pct"):
        sim_prev.fert_kg_per_palm = max(0.0, (latest.fert_kg_per_palm or 0.0) * (1.0 + p["fert_delta_pct"] / 100.0))
    xs = f2._annual_feature_vector(sim_prev, b.area_ha, t_age)
    yb, ys = model.score(xb), model.score(xs)
    c = model.contributions(xb, xs)
    c["other"] += (ys - yb) - sum(c.values())
    steps = [_step(str(latest.year + 1), yb, ys, p["harvest_recovery_pct"], model.interval)]
    return _block_result(b, steps, c, p, sim_wd=[sim_prev.water_deficit_mm or 0.0],
                         sim_fert=[sim_prev.fert_kg_per_palm or 0.0])


def _step(period: str, yb: float, ys: float, harvest_pct: float, iv: dict | None) -> dict:
    bl, bh = f2._apply_interval(yb, iv)
    ml, mh = f2._apply_interval(ys, iv)
    return {"period": period, "baseline_t_ha": round(yb, 4), "baseline_low": bl, "baseline_high": bh,
            "model_t_ha": round(ys, 4), "model_low": ml, "model_high": mh,
            "harvest_adjusted_t_ha": round(ys * harvest_pct / 100.0, 4)}


def _block_result(b, steps, contrib, p, **ood_inputs) -> dict:
    base = sum(s["baseline_t_ha"] for s in steps)
    model_t = sum(s["model_t_ha"] for s in steps)
    net = model_t * p["harvest_recovery_pct"] / 100.0
    lows = [s["model_low"] for s in steps]
    highs = [s["model_high"] for s in steps]
    contrib = dict(contrib)
    contrib["harvest_recovery"] = net - model_t
    area = b.area_ha
    return {
        "block_id": b.id, "code": b.code, "area_ha": area, "steps": steps,
        "baseline_t_ha": round(base, 4), "model_t_ha": round(model_t, 4),
        "model_low_t_ha": round(sum(lows), 4) if None not in lows else None,
        "model_high_t_ha": round(sum(highs), 4) if None not in highs else None,
        "harvest_adjusted_t_ha": round(net, 4),
        "model_delta_t_ha": round(model_t - base, 4), "delta_t_ha": round(net - base, 4),
        "delta_ffb_t": round((net - base) * area, 3) if area else None,
        "contrib": contrib, "_ood": ood_inputs,
    }


def _validate(p: dict, mode: str) -> dict:
    out = {
        "horizon_months": int(p.get("horizon_months") or (6 if mode == "monthly" else 1)),
        "rain_delta_pct": float(p.get("rain_delta_pct") or 0.0),
        "target_rain_mm": p.get("target_rain_mm"),
        "water_deficit_mm": p.get("water_deficit_mm"),
        "fert_kg_per_palm": p.get("fert_kg_per_palm"),
        "fert_delta_pct": float(p.get("fert_delta_pct") or 0.0),
        "nbi_delta": float(p.get("nbi_delta") or 0.0),
        "leaf_refresh": bool(p.get("leaf_refresh")),
        "harvest_recovery_pct": float(p.get("harvest_recovery_pct") if p.get("harvest_recovery_pct") is not None else 100.0),
    }
    limits = {"horizon_months": (1, 6), "rain_delta_pct": (-90, 200), "target_rain_mm": (0, 1500),
              "water_deficit_mm": (-1500, 0), "fert_kg_per_palm": (0, 15), "fert_delta_pct": (-100, 200),
              "nbi_delta": (-300, 300), "harvest_recovery_pct": (80, 100)}
    for k, (lo, hi) in limits.items():
        v = out[k]
        if v is not None and not (lo <= float(v) <= hi):
            raise ValueError(f"{k} must be between {lo} and {hi} (got {v})")
    if mode == "annual":
        out["horizon_months"] = 12  # one cohort year ahead
    return out


def run_simulation(db, estate_id: int, payload: dict, settings) -> dict:
    data = _EstateData(db, estate_id)
    block_id = payload.get("block_id")
    if block_id is not None and block_id not in data.blocks:
        raise LookupError("block not found in this estate")
    if data.mode == "empty":
        raise ValueError("this estate has no yield history yet: import or upload Module 2 yield data first")
    p = _validate(payload, data.mode)
    model = _load_monthly_model(db, settings) if data.mode == "monthly" else _load_annual_model(db, settings)
    if model is None:
        raise ValueError(f"no trained {data.mode} Module 2 yield model is available on this server")
    bounds = data.bounds()

    targets = [data.blocks[block_id]] if block_id is not None else list(data.blocks.values())
    results, skipped = [], []
    if data.mode == "monthly":
        clim_raw: dict[int, list[dict]] = defaultdict(list)
        for (_, m), w in data.weather.items():
            clim_raw[m].append(w)
        clim = {m: {k: statistics.median(x[k] for x in ws) for k in ("rain", "temp", "solar")} for m, ws in clim_raw.items()}
        peer_in = _peer_inputs(data, model)
        for b in targets:
            r = _sim_monthly_block(data, b, model, p, p["horizon_months"], peer_in, clim)
            (results.append(r) if r else skipped.append(b.code))
    else:
        for b in targets:
            r = _sim_annual_block(data, b, model, p)
            (results.append(r) if r else skipped.append(b.code))
    if not results:
        need = f"{MIN_MONTHLY_HISTORY} consecutive mature months" if data.mode == "monthly" else "an annual cohort record"
        raise ValueError(f"no block could be simulated: each block needs {need} of history")

    # ---- OOD warnings (estate observed range)
    ood = []
    if data.mode == "monthly":
        rains = [v for r in results for v in r["_ood"]["sim_rain"]]
        nbis = [v for r in results for v in r["_ood"]["sim_nbi"]]
        ood += [_ood("rainfall", "monthly rainfall", rains, bounds.get("rain_mm_month"), "mm"),
                _ood("dris_nbi", "DRIS NBI", nbis, bounds.get("dris_nbi"), "")]
    else:
        ood += [_ood("water_deficit", "water deficit", [v for r in results for v in r["_ood"]["sim_wd"]], bounds.get("water_deficit_mm"), "mm"),
                _ood("fertiliser", "fertiliser rate", [v for r in results for v in r["_ood"]["sim_fert"]], bounds.get("fert_kg_per_palm"), "kg/palm")]
    ood = [o for o in ood if o]

    # ---- aggregate (single block or area-weighted estate rollup)
    if block_id is not None:
        agg = results[0]
        weights = [1.0]
    else:
        weights = [r["area_ha"] or 0.0 for r in results]
        if sum(weights) <= 0:
            weights = [1.0] * len(results)
    wsum = sum(weights)

    def wavg(key, rows=results):
        vals = [r[key] for r in rows]
        if any(v is None for v in vals):
            return None
        return round(sum(v * w for v, w in zip(vals, weights)) / wsum, 4)

    n_steps = len(results[0]["steps"])
    trajectory = []
    for i in range(n_steps):
        st = {"period": results[0]["steps"][i]["period"]}
        for k in ("baseline_t_ha", "baseline_low", "baseline_high", "model_t_ha", "model_low", "model_high", "harvest_adjusted_t_ha"):
            vals = [r["steps"][i][k] for r in results]
            st[k] = None if any(v is None for v in vals) else round(sum(v * w for v, w in zip(vals, weights)) / wsum, 4)
        trajectory.append(st)

    groups = ("climate", "nutrition", "interaction", "carryover", "other", "harvest_recovery")
    attribution = []
    for g in groups:
        v = sum(r["contrib"].get(g, 0.0) * w for r, w in zip(results, weights)) / wsum
        if g in ("interaction",) and data.mode == "monthly":
            continue
        attribution.append({"driver": g, "label": DRIVER_LABELS[g], "t_ha": round(v, 4), "kg_ha": round(v * 1000.0, 1),
                            "layer": "operational" if g == "harvest_recovery" else "model"})

    area_total = sum(r["area_ha"] or 0.0 for r in results) if block_id is None else (results[0]["area_ha"] or 0.0)
    kpis = {
        "baseline_t_ha": wavg("baseline_t_ha"), "model_t_ha": wavg("model_t_ha"),
        "model_low_t_ha": wavg("model_low_t_ha"), "model_high_t_ha": wavg("model_high_t_ha"),
        "harvest_adjusted_t_ha": wavg("harvest_adjusted_t_ha"),
        "model_delta_t_ha": wavg("model_delta_t_ha"), "delta_t_ha": wavg("delta_t_ha"),
        "harvest_delta_t_ha": round(sum(r["contrib"]["harvest_recovery"] * w for r, w in zip(results, weights)) / wsum, 4),
        "area_ha": round(area_total, 2) if area_total else None,
        "baseline_ffb_t": round(sum(r["baseline_t_ha"] * (r["area_ha"] or 0) for r in results), 2) if area_total else None,
        "harvest_adjusted_ffb_t": round(sum(r["harvest_adjusted_t_ha"] * (r["area_ha"] or 0) for r in results), 2) if area_total else None,
        "delta_ffb_t": round(sum(r["delta_ffb_t"] or 0.0 for r in results), 2) if area_total else None,
        "blocks_simulated": len(results), "blocks_skipped": len(skipped),
    }

    rollup = None
    if block_id is None:
        ranked = sorted(results, key=lambda r: abs(r["delta_t_ha"]), reverse=True)
        rollup = {
            "blocks_without_area": [r["code"] for r in results if not r["area_ha"]],
            "skipped_blocks": skipped[:50],
            "top_sensitive": [
                {k: r[k] for k in ("block_id", "code", "area_ha", "baseline_t_ha", "model_t_ha", "harvest_adjusted_t_ha",
                                   "model_delta_t_ha", "delta_t_ha", "delta_ffb_t")}
                for r in ranked[:5]
            ],
        }

    if data.mode == "monthly":
        drivers = {
            "modelled": ["rainfall lags (rain_lag1, rain_3m_sum, rain_lag6, rain_lag12)", "DRIS NBI and leaf-sample recency",
                         "autoregressive yield lags (earlier simulated months feed later ones)"],
            "sensitivity_bounded": ["DRIS NBI shift: the agronomic response of NBI to a fertiliser plan is your assumption, not modelled",
                                    "harvest round recovery % (post-model operational multiplier)"],
            "not_modelled": ["fertiliser kg/palm (no fertiliser feature in the monthly model)", "temperature and solar changes",
                             "prices, costs and ROI"],
        }
    else:
        drivers = {
            "modelled": ["previous-year water deficit", "previous-year fertiliser kg/palm",
                         "fertiliser x rain interaction fert / (1 + |wd| / 300)", "previous-year yield, ABW and bunch number carryover"],
            "sensitivity_bounded": ["harvest round recovery % (post-model operational multiplier)"],
            "not_modelled": ["within-year timing of rain or fertiliser", "prices, costs and ROI"],
        }

    notes = [*model.meta.get("caveats", []),
        f"ML model forecast: {model.meta['name']} re-scored on perturbed real input features only; no new model was trained.",
        f"Harvest recovery {p['harvest_recovery_pct']:.0f}% is an operational multiplier applied after the model "
        "(harvest_adjusted = model x recovery / 100). It is not a trained prediction.",
    ]
    if model.interval:
        notes.append(f"Uncertainty band: {model.interval['basis']}. Multi-period totals add step bands, i.e. they assume fully "
                     "correlated errors (conservative)." if data.mode == "monthly" else
                     f"Uncertainty band: {model.interval['basis']}.")
    else:
        notes.append("No evaluation summary found for this model, so no uncertainty band is shown.")
    if data.mode == "monthly":
        notes.append("Rainfall scenarios start after the last observed yield month and act through lagged rain, so the first "
                     "forecast month is unaffected by the climate scenario (causal, as trained).")
        if not data.weather:
            notes.append("No monthly weather history for this estate: rainfall scenarios cannot be applied.")
        if p["nbi_delta"] and not any(r["_ood"]["has_leaf"] for r in results):
            notes.append("No leaf samples on the simulated blocks: the DRIS NBI shift had no effect.")
        if p["fert_kg_per_palm"] is not None or p["fert_delta_pct"] or p["water_deficit_mm"] is not None:
            notes.append("Fertiliser kg/palm and water deficit are annual-cohort inputs and were ignored in monthly mode.")
    else:
        if p["rain_delta_pct"] or p["target_rain_mm"] is not None or p["nbi_delta"]:
            notes.append("Monthly rainfall % and DRIS NBI shifts were ignored: the annual cohort model uses water deficit and fertiliser.")
    if ood:
        notes.append("One or more simulated drivers are outside observed history: treat those results as extrapolation.")
    if block_id is None and rollup["blocks_without_area"]:
        notes.append(f"{len(rollup['blocks_without_area'])} block(s) have no area, so they add no tonnes to estate FFB totals.")

    return {
        "estate": {"id": data.estate.id, "name": data.estate.name, "data_class": data.estate.data_class},
        "mode": data.mode,
        "unit": "t/Ha/mo" if data.mode == "monthly" else "t/Ha/yr",
        "scope": "block" if block_id is not None else "estate",
        "block": {"id": results[0]["block_id"], "code": results[0]["code"], "area_ha": results[0]["area_ha"]} if block_id is not None else None,
        "horizon_months": p["horizon_months"],
        "periods": [s["period"] for s in trajectory],
        "params": p,
        "model": model.meta,
        "kpis": kpis,
        "trajectory": trajectory,
        "attribution": attribution,
        "ood_warnings": ood,
        "estate_rollup": rollup,
        "drivers": drivers,
        "honesty_notes": notes,
    }


# --------------------------------------------------------------------------------------------- saved scenarios
def _summary(res: dict) -> dict:
    k = res["kpis"]
    return {
        "mode": res["mode"], "unit": res["unit"], "scope": res["scope"],
        "block_code": res["block"]["code"] if res["block"] else None,
        "periods": [res["periods"][0], res["periods"][-1]],
        "baseline_t_ha": k["baseline_t_ha"], "model_t_ha": k["model_t_ha"],
        "model_low_t_ha": k["model_low_t_ha"], "model_high_t_ha": k["model_high_t_ha"],
        "harvest_adjusted_t_ha": k["harvest_adjusted_t_ha"], "delta_t_ha": k["delta_t_ha"],
        "model_delta_t_ha": k["model_delta_t_ha"], "delta_ffb_t": k["delta_ffb_t"],
        "blocks_simulated": k["blocks_simulated"], "ood_count": len(res["ood_warnings"]),
        "model_name": res["model"]["name"],
    }


def scenario_out(s: ScenarioRun) -> dict:
    return {"id": s.id, "estate_id": s.estate_id, "block_id": s.block_id, "name": s.name,
            "horizon_months": s.horizon_months, "params": s.params, "summary": s.summary,
            "created_by": s.created_by, "created_at": s.created_at.isoformat() if s.created_at else None}


def save_scenario(db, user, payload: dict, settings) -> dict:
    name = (payload.get("name") or "").strip()
    if not name:
        raise ValueError("scenario name is required")
    res = run_simulation(db, payload["estate_id"], payload, settings)
    s = ScenarioRun(estate_id=payload["estate_id"], block_id=payload.get("block_id"), name=name[:120],
                    horizon_months=res["horizon_months"], params=res["params"], summary=_summary(res), created_by=user.id)
    db.add(s)
    db.commit()
    db.refresh(s)
    return scenario_out(s)


def list_scenarios(db, estate_id: int) -> list[dict]:
    if db.get(Estate, estate_id) is None:
        raise LookupError("estate not found")
    rows = db.scalars(select(ScenarioRun).where(ScenarioRun.estate_id == estate_id)
                      .order_by(ScenarioRun.created_at.desc(), ScenarioRun.id.desc())).all()
    return [scenario_out(s) for s in rows]


def delete_scenario(db, user, scenario_id: int) -> None:
    s = db.get(ScenarioRun, scenario_id)
    if s is None:
        raise LookupError("scenario not found")
    if s.created_by != user.id and user.role not in ("admin", "manager", "agronomist"):
        raise PermissionError("only the scenario's author, a manager, an agronomist or an admin can delete it")
    db.delete(s)
    db.commit()
