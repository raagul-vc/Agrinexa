"""Module 5 (Plantation Network): cross-estate view, federated Ridge (FedRidge), edge packaging and edge nodes.

Honesty rules this module keeps:
  * Real estates and demo estates are listed separately; demo data never enters a cross-estate pool.
  * Monthly (t/Ha/mo) and annual (t/Ha/yr) yields are never put on one scale or pooled together.
  * FedRidge combines only per-estate sufficient statistics. It is exact: the weights equal a centralised
    Ridge fit on the same rows, and every round reports the measured difference.
  * Artifact sizes and SHA-256 come from the files on disk; benchmarks are timed on this server's CPU and
    labelled as such; edge telemetry is only what a device or operator reported.
"""
from __future__ import annotations

import hashlib
import json
import platform
import statistics
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
from sqlalchemy import func, select

from . import feature2_service as f2
from .models import AppSetting, Block, Estate, ModelVersion, Observation, Palm, TrainingJob
from .models_census import InflorescenceTag
from .models_f2 import (BlockYieldRecord, CohortAnnualMetric, EstateWeatherMonthly, LeafSampleRecord,
                        SoilSampleRecord, TreatmentLog)
from .models_f3 import ScenarioRun
from .models_f4 import ACTIVE_TASK, FieldReport, InspectionTask
from .models_f5 import DEVICE_TIERS, EdgeNode, FederatedSyncRound

NUTRIENTS = ("N", "P", "K", "Ca", "Mg")
ONLINE_MINUTES = 15
STALE_HOURS = 24
BENCH_KEY = "m5_last_benchmark"
DEFAULT_MONTHLY_FEATURES = [
    "sin_m", "cos_m", "age", "age_sq", "area_ha", "palms_per_ha",
    "lag_1m", "lag_2m", "lag_3m", "lag_12m", "roll_3m", "roll_6m", "roll_12m", "roll_12m_std",
    "block_rel_peer", "peer_age_month", "rain_lag1", "rain_3m_sum", "rain_lag6", "rain_lag12",
    "temp_lag1", "solar_lag1", "has_leaf", "years_since_leaf", "leaf_n", "leaf_p", "leaf_k",
    "leaf_mg", "dris_nbi", "dris_k",
]
MIN_MONTHLY_ROWS = 120
# Which device tiers can run which package, and why (no on-device benchmark exists for any tier).
TIER_SUPPORT = {
    "feature1": {
        "jetson_nano": (True, "Needs a PyTorch + torchvision runtime on the device; not yet benchmarked on a Jetson."),
        "camera_gateway": (True, "Needs a PyTorch + torchvision runtime on the gateway; not yet benchmarked there."),
        "rpi_cpu": (False, "No ONNX / TFLite export in this build; Faster R-CNN on a Raspberry Pi CPU is not supported."),
        "android_field": (False, "No mobile (TFLite / ONNX) export in this build; the Android app should queue photos for the server."),
    },
    "feature2": {t: (True, "Pure linear model: feature_names, mean, std, weights and bias in the manifest; one dot product per forecast.")
                 for t in DEVICE_TIERS},
}


class NetworkError(Exception):
    """Raised with an HTTP status for the router."""

    def __init__(self, status: int, msg: str):
        super().__init__(msg)
        self.status = status


# ------------------------------------------------------------------ shared helpers
_SHA_CACHE: dict[tuple[str, int, float], str] = {}


def file_facts(path: Path) -> dict | None:
    if not path.exists():
        return None
    st = path.stat()
    key = (str(path), st.st_size, st.st_mtime)
    if key not in _SHA_CACHE:
        h = hashlib.sha256()
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        _SHA_CACHE[key] = h.hexdigest()
    return {"file": path.name, "path": str(path), "size_bytes": st.st_size, "size_kb": round(st.st_size / 1024, 1),
            "size_mb": round(st.st_size / (1024 * 1024), 2), "sha256": _SHA_CACHE[key],
            "modified_at": datetime.fromtimestamp(st.st_mtime, timezone.utc).isoformat()}


def _monthly_rows(db, estate_id: int) -> int:
    return db.scalar(select(func.count(BlockYieldRecord.id)).where(BlockYieldRecord.estate_id == estate_id,
                                                                    BlockYieldRecord.plant_status != "TBM")) or 0


def _annual_rows(db, estate_id: int) -> int:
    return db.scalar(select(func.count(CohortAnnualMetric.id)).where(CohortAnnualMetric.estate_id == estate_id,
                                                                      CohortAnnualMetric.is_budget == False)) or 0  # noqa: E712


def pooling_status(db, e: Estate) -> dict:
    """Can this estate join a monthly FedRidge round? Always says why not."""
    monthly, annual = _monthly_rows(db, e.id), _annual_rows(db, e.id)
    if e.data_class != "real":
        return {"compatible": False, "reason": f"{e.data_class} data excluded", "schema": None, "monthly_rows": monthly}
    if monthly == 0 and annual > 0:
        return {"compatible": False, "reason": "annual schema — cannot mix with monthly weights", "schema": "annual_ridge",
                "monthly_rows": 0}
    if monthly == 0:
        return {"compatible": False, "reason": "no monthly yield records", "schema": None, "monthly_rows": 0}
    if monthly < MIN_MONTHLY_ROWS:
        return {"compatible": False, "reason": f"only {monthly} mature block-months (needs {MIN_MONTHLY_ROWS})",
                "schema": "monthly_ridge", "monthly_rows": monthly}
    return {"compatible": True, "reason": "monthly Ridge schema", "schema": "monthly_ridge", "monthly_rows": monthly}


# ------------------------------------------------------------------ 1. cross-estate overview
def _leaf_profile(db, estate_id: int, settings) -> dict | None:
    latest: dict[int, LeafSampleRecord] = {}
    for ls in db.scalars(select(LeafSampleRecord).where(LeafSampleRecord.estate_id == estate_id)):
        cur = latest.get(ls.block_id)
        if cur is None or (ls.sampling_year, ls.sampled_on) > (cur.sampling_year, cur.sampled_on):
            latest[ls.block_id] = ls
    if not latest:
        return None
    f2._ensure_ml_on_path(settings)
    from ml.feature2.dris import score_leaf_sample
    most, low = Counter(), Counter()
    years = []
    for ls in latest.values():
        sc = score_leaf_sample(ls.n_pct, ls.p_pct, ls.k_pct, ls.ca_pct, ls.mg_pct, ls.b_ppm)
        if sc["most_limiting"] in NUTRIENTS:
            most[sc["most_limiting"]] += 1
        for n in NUTRIENTS:
            if sc["statuses"].get(n) == "low":
                low[n] += 1
        years.append(ls.sampling_year)
    n = len(latest)
    return {"blocks_sampled": n, "years": [min(years), max(years)],
            "most_limiting_share": {k: round(most[k] / n, 3) for k in NUTRIENTS},
            "low_share": {k: round(low[k] / n, 3) for k in NUTRIENTS},
            "dominant_limiting": most.most_common(1)[0][0] if most else None}


def _estate_card(db, e: Estate, settings) -> dict:
    from . import feature4_service as f4
    eid = e.id
    obs = db.scalar(select(func.count(Observation.id)).where(Observation.estate_id == eid, Observation.status == "done")) or 0
    tags = db.scalars(select(InflorescenceTag).join(Palm, InflorescenceTag.palm_id == Palm.id)
                      .join(Block, Palm.block_id == Block.id).where(Block.estate_id == eid)).all()
    visits = sum(len(t.visits) for t in tags)
    fruit = [t.bunch.fruit_set_pct for t in tags if t.bunch and t.bunch.fruit_set_pct is not None]

    monthly, annual = _monthly_rows(db, eid), _annual_rows(db, eid)
    leaf_n = db.scalar(select(func.count(LeafSampleRecord.id)).where(LeafSampleRecord.estate_id == eid)) or 0
    soil_n = db.scalar(select(func.count(SoilSampleRecord.id)).where(SoilSampleRecord.estate_id == eid)) or 0
    treats = db.scalars(select(TreatmentLog).where(TreatmentLog.estate_id == eid)).all()
    if monthly:
        mode, unit = "monthly", "t/Ha/mo"
        last = db.execute(select(BlockYieldRecord.year, BlockYieldRecord.month).where(BlockYieldRecord.estate_id == eid)
                          .order_by(BlockYieldRecord.year.desc(), BlockYieldRecord.month.desc()).limit(1)).first()
        y0, m0 = f2._ym_shift(last[0], last[1], -11)
        vals = [r.yield_t_ha for r in db.scalars(select(BlockYieldRecord).where(
            BlockYieldRecord.estate_id == eid, BlockYieldRecord.plant_status != "TBM",
            (BlockYieldRecord.year * 12 + BlockYieldRecord.month) >= (y0 * 12 + m0)))]
        period = f"{y0}-{m0:02d} to {last[0]}-{last[1]:02d}"
        yrs = db.execute(select(func.min(BlockYieldRecord.year), func.max(BlockYieldRecord.year)).where(BlockYieldRecord.estate_id == eid)).first()
    elif annual:
        mode, unit = "annual", "t/Ha/yr"
        ly = db.scalar(select(func.max(CohortAnnualMetric.year)).where(CohortAnnualMetric.estate_id == eid, CohortAnnualMetric.is_budget == False))  # noqa: E712
        vals = [r.yield_t_ha for r in db.scalars(select(CohortAnnualMetric).where(
            CohortAnnualMetric.estate_id == eid, CohortAnnualMetric.year == ly, CohortAnnualMetric.is_budget == False))]  # noqa: E712
        period = str(ly)
        yrs = db.execute(select(func.min(CohortAnnualMetric.year), func.max(CohortAnnualMetric.year)).where(
            CohortAnnualMetric.estate_id == eid, CohortAnnualMetric.is_budget == False)).first()  # noqa: E712
    else:
        mode = "nutrient_only" if (leaf_n or soil_n or treats) else "pollination_only" if (obs or tags) else "empty"
        unit, vals, period, yrs = None, [], None, (None, None)
    focus = Counter((t.nutrient_focus or "unspecified").strip() or "unspecified" for t in treats)
    tot_t = sum(focus.values())
    hr = f4.hit_rates(db, eid)
    return {
        "id": eid, "name": e.name, "region": e.region, "data_class": e.data_class, "blocks": len(e.blocks),
        "yield_mode": mode,
        "m1": {"captures": obs, "tags": len(tags), "census_visits": visits, "bunch_analyses": len(fruit),
               "mean_fruit_set_pct": round(statistics.mean(fruit), 1) if fruit else None},
        "m2": {"monthly_rows": monthly, "annual_rows": annual, "unit": unit, "years": list(yrs) if yrs and yrs[0] else None,
               "median_yield": round(statistics.median(vals), 3) if vals else None, "median_period": period,
               "median_n": len(vals), "leaf_labs": leaf_n, "soil_labs": soil_n, "treatments": len(treats),
               "treatment_focus": [{"focus": k, "count": v, "share": round(v / tot_t, 3)} for k, v in focus.most_common(6)],
               "leaf_profile": _leaf_profile(db, eid, settings)},
        "m3": {"saved_scenarios": db.scalar(select(func.count(ScenarioRun.id)).where(ScenarioRun.estate_id == eid)) or 0},
        "m4": {"open_reports": db.scalar(select(func.count(FieldReport.id)).where(FieldReport.estate_id == eid, FieldReport.status == "open")) or 0,
               "active_inspections": db.scalar(select(func.count(InspectionTask.id)).where(InspectionTask.estate_id == eid, InspectionTask.status.in_(ACTIVE_TASK))) or 0,
               "verified_inspections": hr["verified_tasks"], "hit_rate": hr["rate"], "hit_rate_n": hr["judged"]},
        "m5": {"edge_nodes": db.scalar(select(func.count(EdgeNode.id)).where(EdgeNode.estate_id == eid)) or 0},
        "pooling": pooling_status(db, e),
        # Modules whose screens have data for this estate (used for the "Open" actions).
        "open_modules": [m for m, ok in (
            ("m1", bool(obs or tags) or e.data_class == "demo"),
            ("m2", bool(monthly or annual or leaf_n or soil_n or treats)),
            ("m3", bool(monthly or annual)),
            ("m4", len(e.blocks) > 0),
        ) if ok],
    }


def get_network_overview(db, settings) -> dict:
    cards = [_estate_card(db, e, settings) for e in db.scalars(select(Estate).order_by(Estate.id))]
    real = [c for c in cards if c["data_class"] == "real"]
    other = [c for c in cards if c["data_class"] != "real"]
    by_unit = defaultdict(list)
    for c in real:
        if c["m2"]["unit"]:
            by_unit[c["m2"]["unit"]].append({"estate_id": c["id"], "name": c["name"], "median_yield": c["m2"]["median_yield"],
                                             "period": c["m2"]["median_period"], "n": c["m2"]["median_n"]})
    dris = [{"estate_id": c["id"], "name": c["name"], **c["m2"]["leaf_profile"]} for c in real if c["m2"]["leaf_profile"]]
    totals = {k: sum(c[m][k] for c in real) for m, k in (("m1", "captures"), ("m1", "tags"), ("m2", "leaf_labs"),
                                                         ("m2", "soil_labs"), ("m2", "treatments"), ("m4", "open_reports"))}
    return {
        "real": real, "non_real": other,
        "real_totals": totals,
        "yield_by_unit": dict(by_unit),
        "dris_matrix": dris,
        "pooling": {"compatible": [c["id"] for c in real if c["pooling"]["compatible"]],
                    "note": "Only real estates with the monthly Ridge schema can share one FedRidge model. Annual cohorts "
                            "(t/Ha/yr) use a different feature schema and unit; demo data is never pooled."},
        "notes": ["Yields are compared only within the same unit (t/Ha/mo vs t/Ha/yr are separate groups).",
                  "Demo and test estates are listed separately and never enter real-estate totals or pools."],
    }


# ------------------------------------------------------------------ 2. federated Ridge (FedRidge)
def _feature_schema(db, settings) -> tuple[list[str], list[str]]:
    _, art, _ = f2.load_active_f2_model(db, settings)
    if art:
        return list(art["feature_names"]), list(art.get("seed_types", []))
    return list(DEFAULT_MONTHLY_FEATURES), []


def _local_partition(db, e: Estate, feature_names, seed_types) -> dict:
    """Runs 'on the estate': builds its causal rows from its own data only (its own age-peer medians,
    weather and leaf labs). Newest 20 % of its months are held out. Returns arrays that stay local."""
    recs = db.scalars(select(BlockYieldRecord).where(BlockYieldRecord.estate_id == e.id, BlockYieldRecord.plant_status != "TBM")
                      .order_by(BlockYieldRecord.year, BlockYieldRecord.month)).all()
    yms = sorted({(r.year, r.month) for r in recs})
    cutoff = yms[max(1, int(len(yms) * 0.8))]
    age_tr, am_tr, by_blk = defaultdict(list), defaultdict(list), defaultdict(list)
    for r in recs:
        by_blk[r.block_id].append(r)
        if (r.year, r.month) < cutoff and r.plant_age_years is not None:
            age_tr[r.plant_age_years].append(r.yield_t_ha); am_tr[(r.plant_age_years, r.month)].append(r.yield_t_ha)
    gmed = statistics.median([v for vs in age_tr.values() for v in vs]) if age_tr else 1.35
    age_med = {a: statistics.median(v) for a, v in age_tr.items()}
    am_med = {k: statistics.median(v) for k, v in am_tr.items()}
    wmap = {(w.year, w.month): {"rain": w.rain_mm_month, "temp": w.temp_c, "solar": w.solar_mj_m2_day}
            for w in db.scalars(select(EstateWeatherMonthly).where(EstateWeatherMonthly.estate_id == e.id))}
    leaves = defaultdict(list)
    for ls in db.scalars(select(LeafSampleRecord).where(LeafSampleRecord.estate_id == e.id)):
        leaves[ls.block_id].append(ls)
    Xtr, ytr, Xho, yho = [], [], [], []
    for bid, rows in by_blk.items():
        ymap = {(r.year, r.month): r.yield_t_ha for r in rows}
        for r in rows:
            vec, _ = f2._build_feature_vector(
                year=r.year, month=r.month, age=r.plant_age_years or 12, area_ha=r.area_ha or 20.0,
                palms_per_ha=r.palms_per_ha or 136.0, seed_type=r.seed_type, yield_map=ymap, weather_map=wmap,
                leaf_samples=leaves.get(bid, []), age_median=age_med, age_month_median=am_med, global_med=gmed,
                seed_types=seed_types, feature_names=feature_names)
            if vec is None:
                continue
            (Xtr if (r.year, r.month) < cutoff else Xho).append(vec)
            (ytr if (r.year, r.month) < cutoff else yho).append(r.yield_t_ha)
    if len(Xtr) < 60 or len(Xho) < 12:
        raise NetworkError(422, f"{e.name}: not enough causal rows after the 12-month history filter "
                                f"(train {len(Xtr)}, held-out {len(Xho)})")
    return {"X_tr": np.array(Xtr), "y_tr": np.array(ytr), "X_ho": np.array(Xho), "y_ho": np.array(yho),
            "cutoff": f"{cutoff[0]}-{cutoff[1]:02d}", "peer": {"age_median_train": age_med,
            "age_month_median_train": {f"{k[0]}:{k[1]}": v for k, v in am_med.items()}, "global_train_median": gmed}}


# The three messages an estate sends. Each is a fixed-size aggregate; none contains a row.
def _msg_counts(p):  # round 1
    return {"n": len(p["y_tr"]), "sum_x": p["X_tr"].sum(axis=0), "sum_y": float(p["y_tr"].sum())}


def _msg_gram(p, mu, ybar):  # round 2: centred on the GLOBAL means, for numerical stability
    Xc = p["X_tr"] - mu
    return {"xtx": Xc.T @ Xc, "xty": Xc.T @ (p["y_tr"] - ybar)}


def _msg_eval(X, y, w, b, mu, sd):  # round 3: held-out error sums with the shared model
    pred = np.clip(((X - mu) / sd) @ w + b, 0.0, None)
    err = pred - y
    return {"n": len(y), "abs": float(np.abs(err).sum()), "sq": float((err ** 2).sum()), "bias": float(err.sum()),
            "y": float(y.sum()), "y2": float((y ** 2).sum()), "w03": int((np.abs(err) <= 0.30).sum()),
            "w05": int((np.abs(err) <= 0.50).sum())}


def _metrics(m: dict) -> dict:
    n = m["n"]
    ss_tot = m["y2"] - (m["y"] ** 2) / n
    return {"n": n, "mae": round(m["abs"] / n, 4), "rmse": round((m["sq"] / n) ** 0.5, 4),
            "r2": round(1.0 - m["sq"] / ss_tot, 4) if ss_tot > 0 else 0.0, "bias": round(m["bias"] / n, 4),
            "within_0_30_t_ha": round(m["w03"] / n, 4), "within_0_50_t_ha": round(m["w05"] / n, 4)}


def _sum_msgs(ms: list[dict]) -> dict:
    return {k: sum(m[k] for m in ms) for k in ms[0]}


def fed_ridge_solve(parts: list[dict], alpha: float) -> dict:
    """Coordinator: sees only the per-estate messages, never X or y."""
    r1 = [_msg_counts(p) for p in parts]
    N = sum(m["n"] for m in r1)
    mu = sum(m["sum_x"] for m in r1) / N
    ybar = sum(m["sum_y"] for m in r1) / N
    r2 = [_msg_gram(p, mu, ybar) for p in parts]
    xtx, xty = sum(m["xtx"] for m in r2), sum(m["xty"] for m in r2)
    sd = np.sqrt(np.clip(np.diag(xtx) / N, 0.0, None))
    sd = np.where(sd < 1e-8, 1.0, sd)
    A = xtx / np.outer(sd, sd) + alpha * np.eye(len(mu))
    w = np.linalg.solve(A, xty / sd)
    return {"w": w, "b": float(ybar), "mu": mu, "sd": sd, "n": N, "per_estate_n": [m["n"] for m in r1],
            "message_floats": int(len(mu) * (len(mu) + 2) + 2)}


def pooled_ridge(parts: list[dict], alpha: float):
    """Centralised reference fit on the stacked rows (used only to prove the aggregation is exact)."""
    X = np.vstack([p["X_tr"] for p in parts]); y = np.concatenate([p["y_tr"] for p in parts])
    mu = X.mean(axis=0); sd = X.std(axis=0); sd = np.where(sd < 1e-8, 1.0, sd)
    Xn = (X - mu) / sd; yb = float(y.mean())
    w = np.linalg.solve(Xn.T @ Xn + alpha * np.eye(X.shape[1]), Xn.T @ (y - yb))
    return w, yb, mu, sd


def run_federated_ridge_round(db, user, estate_ids: list[int], alpha: float, promote: bool, settings) -> dict:
    if not estate_ids:
        raise NetworkError(422, "choose at least one estate")
    if len(set(estate_ids)) != len(estate_ids):
        raise NetworkError(422, "each estate can join a round only once")
    if not (0.01 <= alpha <= 1000):
        raise NetworkError(422, "alpha must be between 0.01 and 1000")
    estates = []
    for eid in estate_ids:
        e = db.get(Estate, eid)
        if e is None:
            raise NetworkError(404, f"estate {eid} not found")
        st = pooling_status(db, e)
        if e.data_class != "real":
            raise NetworkError(422, f"{e.name}: {e.data_class} data excluded from federated rounds")
        if not st["compatible"]:
            raise NetworkError(422, f"{e.name}: {st['reason']}")
        estates.append(e)
    feature_names, seed_types = _feature_schema(db, settings)
    if not seed_types:
        seed_types = sorted({s for (s,) in db.execute(select(BlockYieldRecord.seed_type).where(
            BlockYieldRecord.estate_id.in_(estate_ids)).distinct())})
    parts = [_local_partition(db, e, feature_names, seed_types) for e in estates]

    fed = fed_ridge_solve(parts, alpha)
    w, b, mu, sd = fed["w"], fed["b"], fed["mu"], fed["sd"]
    pw, pb, pmu, psd = pooled_ridge(parts, alpha)
    max_diff = float(max(np.max(np.abs(w - pw)), abs(b - pb)))

    evals = [_msg_eval(p["X_ho"], p["y_ho"], w, b, mu, sd) for p in parts]
    fed_metrics = _metrics(_sum_msgs(evals))
    Xho = np.vstack([p["X_ho"] for p in parts]); yho = np.concatenate([p["y_ho"] for p in parts])
    pooled_metrics = _metrics(_msg_eval(Xho, yho, pw, pb, pmu, psd))
    per_estate = []
    for e, p, ev in zip(estates, parts, evals):
        lw, lb, lmu, lsd = pooled_ridge([p], alpha)  # the estate's own local-only model, for comparison
        per_estate.append({"estate_id": e.id, "name": e.name, "train_rows": len(p["y_tr"]), "holdout_rows": len(p["y_ho"]),
                           "holdout_from": p["cutoff"], "federated": _metrics(ev),
                           "local_only": _metrics(_msg_eval(p["X_ho"], p["y_ho"], lw, lb, lmu, lsd))})
    weights = {"feature_names": feature_names, "mean": mu.tolist(), "std": sd.tolist(), "weights": w.tolist(),
               "bias": b, "alpha": alpha, "seed_types": seed_types}
    wsha = hashlib.sha256(json.dumps(weights, sort_keys=True).encode()).hexdigest()
    single = len(estates) == 1
    note = ("single-estate local baseline — add a second monthly real estate to test true cross-estate pooling"
            if single else f"{len(estates)} estates pooled through sufficient statistics only")
    run_name = datetime.now(timezone.utc).strftime("fedridge_%Y%m%d_%H%M%S_%f")
    rnd = FederatedSyncRound(round_name=run_name, schema_mode="monthly_ridge", estate_ids=[e.id for e in estates],
                             total_samples=fed["n"], alpha=alpha, weights_sha256=wsha, max_diff_vs_pooled=max_diff,
                             metrics={"federated_holdout": fed_metrics, "pooled_holdout": pooled_metrics, "per_estate": per_estate,
                                      "single_estate": single, "message_floats_per_estate": fed["message_floats"],
                                      "features": len(feature_names)},
                             status="previewed", created_by=user.id, notes=note)
    db.add(rnd); db.flush()
    if promote:
        run_dir = settings.data_dir / "runs" / "feature5" / run_name
        run_dir.mkdir(parents=True, exist_ok=True)
        mp = run_dir / "ridge_model.json"
        mp.write_text(json.dumps(weights, indent=2), encoding="utf-8")
        peers = {"per_estate": {e.name: p["peer"] for e, p in zip(estates, parts)}}
        if single:
            peers.update(parts[0]["peer"])
        (run_dir / "peer_curves.json").write_text(json.dumps(peers, indent=2), encoding="utf-8")
        (run_dir / "eval_summary.json").write_text(json.dumps({
            "split": "per estate: newest 20% of months held out", "holdout": fed_metrics,
            "fed_round": run_name, "estates": [e.name for e in estates], "max_abs_diff_vs_pooled": max_diff}, indent=2), encoding="utf-8")
        mv = ModelVersion(feature="feature2", name=f"feature2-yield-{run_name}", status="prototype", lifecycle="candidate",
                          checkpoint_sha256=hashlib.sha256(mp.read_bytes()).hexdigest(), run_dir=str(run_dir),
                          settings={"alpha": alpha, "fed_round": run_name, "estates": [e.name for e in estates]},
                          metrics={"source": f"FedRidge per-estate temporal holdout ({fed_metrics['n']} rows)",
                                   "test_mae": fed_metrics["mae"], "test_rmse": fed_metrics["rmse"], "test_r2": fed_metrics["r2"],
                                   "test_within_0_50": fed_metrics["within_0_50_t_ha"]},
                          notes=f"Module 5 FedRidge candidate ({note}). Never auto-activated.")
        db.add(mv); db.flush()
        db.add(TrainingJob(feature="feature2", status="done", stage="done", run_name=run_name,
                           local_dataset=f"fedridge:estates={','.join(str(e.id) for e in estates)}",
                           data_summary={"train_rows": fed["n"], "holdout_rows": fed_metrics["n"]},
                           recipe={"model": "fedridge", "alpha": alpha}, model_version_id=mv.id, created_by=user.id,
                           finished_at=datetime.now(timezone.utc)))
        rnd.status, rnd.model_version_id = "promoted", mv.id
    return round_out(rnd)


def round_out(r: FederatedSyncRound) -> dict:
    return {"id": r.id, "round_name": r.round_name, "schema_mode": r.schema_mode, "estate_ids": r.estate_ids,
            "total_samples": r.total_samples, "alpha": r.alpha, "weights_sha256": r.weights_sha256,
            "max_diff_vs_pooled": r.max_diff_vs_pooled, "metrics": r.metrics, "status": r.status,
            "model_version_id": r.model_version_id, "model_name": r.model_version.name if r.model_version else None,
            "model_lifecycle": r.model_version.lifecycle if r.model_version else None,
            "created_by": (r.creator.full_name or r.creator.username) if r.creator else None,
            "created_at": r.created_at.isoformat(), "notes": r.notes}


# ------------------------------------------------------------------ 3. edge packages, manifest, benchmark
def _active_f1(db, settings) -> tuple[ModelVersion | None, Path]:
    mv = db.scalar(select(ModelVersion).where(ModelVersion.feature == "feature1", ModelVersion.lifecycle == "active")
                   .order_by(ModelVersion.activated_at.desc().nulls_last(), ModelVersion.id.desc()))
    if mv and mv.run_dir and (Path(mv.run_dir) / "best.pt").exists():
        return mv, Path(mv.run_dir)
    return mv, settings.model_run


def _f2_dirs(db, settings) -> dict:
    mv, _, _ = f2.load_active_f2_model(db, settings)
    mdir = f2.resolve_run_dir(mv, "ridge_model.json", settings.data_dir / "runs" / "feature2" / "yield_baseline_v1")
    amv = f2.load_active_annual_mv(db)
    adir = f2.resolve_run_dir(amv, "ridge_annual_model.json", settings.data_dir / "runs" / "feature2" / "phc_annual_v1")
    return {"monthly": (mv, mdir / "ridge_model.json"), "annual": (amv, adir / "ridge_annual_model.json")}


def _ridge_pkg(kind: str, mv, path: Path) -> dict:
    facts = file_facts(path)
    out = {"key": f"feature2_{kind}", "feature": "feature2", "kind": kind, "available": facts is not None,
           "model_name": (mv.name if mv else ("feature2-yield-ridge (default run)" if kind == "monthly" else "feature2-phc-annual-ridge-v1")),
           "file": facts, "runtime": "NumPy (no deep-learning runtime)", "unit": "t/Ha/mo" if kind == "monthly" else "t/Ha/yr"}
    if facts:
        art = json.loads(path.read_text(encoding="utf-8"))
        d = len(art["weights"])
        out.update({"features": d, "parameters": d + 1, "stored_numbers": 3 * d + 1})
    out["tiers"] = {t: {"supported": s, "note": n} for t, (s, n) in TIER_SUPPORT["feature2"].items()}
    return out


def get_edge_packages(db, settings, detector=None) -> dict:
    from .inference import LIMITATIONS
    mv, run = _active_f1(db, settings)
    facts = file_facts(run / "best.pt")
    ev = f2._read_json(run / "eval_test.json") or {}
    cfg = f2._read_json(run / "config.json") or {}
    secs = [v for (v,) in db.execute(select(Observation.processing_seconds).where(
        Observation.status == "done", Observation.processing_seconds.is_not(None))).all()]
    m1 = {"key": "feature1_detector", "feature": "feature1", "available": facts is not None,
          "model_name": mv.name if mv else run.name, "file": facts,
          "architecture": cfg.get("model"), "runtime": f"PyTorch {cfg.get('torch', '?')} / torchvision {cfg.get('torchvision', '?')}",
          "trained_on": cfg.get("gpu"),
          "thresholds": (mv.settings if mv else {}) or {"image_score_threshold": ev.get("threshold_from_val")},
          "test_metrics": (mv.metrics if mv else {}) or {},
          "loaded_in_server": bool(detector is not None),
          "server_processing": ({"n": len(secs), "median_s": round(statistics.median(secs), 2),
                                 "note": "measured on this server per analysed capture (not an edge device)"} if secs else None),
          "limitations": LIMITATIONS,
          "tiers": {t: {"supported": s, "note": n} for t, (s, n) in TIER_SUPPORT["feature1"].items()}}
    d = _f2_dirs(db, settings)
    bench = db.get(AppSetting, BENCH_KEY)
    return {"packages": [m1, _ridge_pkg("monthly", *d["monthly"]), _ridge_pkg("annual", *d["annual"])],
            "last_benchmark": bench.value if bench else None,
            "notes": ["No on-device benchmark has been recorded for any tier. Latency and FPS shown on nodes are what "
                      "each device reported in its heartbeat.",
                      "The detector has no ONNX / TFLite export in this build (onnx / onnxruntime are not installed)."]}


def benchmark(db, user, settings, detector=None, repeats: int = 200) -> dict:
    """Time the Ridge packages with pure NumPy on THIS server's CPU. The detector is not run (metadata only)."""
    d = _f2_dirs(db, settings)
    results = []
    for kind, (_, path) in d.items():
        if not path.exists():
            results.append({"kind": kind, "available": False}); continue
        art = json.loads(path.read_text(encoding="utf-8"))
        mu, sd, w, b = (np.array(art["mean"]), np.array(art["std"]), np.array(art["weights"]), float(art["bias"]))
        x = mu.copy()  # input: the training means (latency does not depend on the values)
        for _ in range(20):
            ((x - mu) / sd) @ w + b
        ts = []
        for _ in range(repeats):
            t0 = time.perf_counter_ns(); ((x - mu) / sd) @ w + b; ts.append(time.perf_counter_ns() - t0)
        Xb = np.tile(mu, (1000, 1))
        t0 = time.perf_counter_ns(); ((Xb - mu) / sd) @ w + b; batch = time.perf_counter_ns() - t0
        ts.sort()
        results.append({"kind": kind, "available": True, "features": len(w), "repeats": repeats,
                        "single_median_us": round(ts[len(ts) // 2] / 1000, 2), "single_p95_us": round(ts[int(len(ts) * 0.95)] / 1000, 2),
                        "batch_1000_ms": round(batch / 1e6, 3)})
    out = {"measured_at": datetime.now(timezone.utc).isoformat(), "host": {
        "machine": platform.machine(), "processor": platform.processor() or "unknown", "system": f"{platform.system()} {platform.release()}",
        "python": platform.python_version(), "numpy": np.__version__},
        "scope": "this server's CPU, pure NumPy; not an edge device", "ridge": results,
        "detector": {"loaded_in_server": detector is not None,
                     "model": getattr(getattr(detector, "info", None), "name", None),
                     "note": "metadata check only; the detector is not run by this benchmark"},
        "by": user.full_name or user.username}
    row = db.get(AppSetting, BENCH_KEY)
    if row is None:
        row = AppSetting(key=BENCH_KEY); db.add(row)
    row.value, row.updated_by, row.updated_at = out, user.id, datetime.now(timezone.utc)
    return out


def package_for(db, settings, feature: str, kind: str | None = None) -> dict:
    pk = get_edge_packages(db, settings)["packages"]
    if feature == "feature1":
        return pk[0]
    if feature == "feature2":
        return pk[1] if (kind or "monthly") == "monthly" else pk[2]
    raise NetworkError(422, "feature must be feature1 or feature2")


def build_edge_manifest(db, feature: str, node: EdgeNode | None, settings, kind: str | None = None) -> dict:
    if node is not None and node.assigned_feature and kind is None and node.assigned_feature == "feature2":
        kind = "annual" if node.assigned_model_name and "annual" in node.assigned_model_name else "monthly"
    pkg = package_for(db, settings, feature, kind)
    if not pkg["available"]:
        raise NetworkError(409, "the model file for this package is missing on the server")
    body = {"manifest_version": 1, "generated_at": datetime.now(timezone.utc).isoformat(), "feature": feature,
            "model_name": pkg["model_name"], "artifact": {k: pkg["file"][k] for k in ("file", "size_bytes", "sha256")}}
    if feature == "feature1":
        body.update({"runtime": pkg["runtime"], "architecture": pkg["architecture"], "thresholds": pkg["thresholds"],
                     "input": {"image": "JPG / PNG, min side 64 px", "video": "MP4 / MOV, one tree per clip",
                               "video_stride_frames": settings.video_stride, "max_video_seconds": settings.max_video_seconds},
                     "limitations": pkg["limitations"], "tiers": pkg["tiers"]})
    else:
        art = json.loads(Path(pkg["file"]["path"]).read_text(encoding="utf-8"))
        body.update({"runtime": pkg["runtime"], "unit": pkg["unit"], "kind": pkg["kind"],
                     "coefficients": {k: art[k] for k in ("feature_names", "mean", "std", "weights", "bias") if k in art},
                     "formula": "forecast = max(0, sum(((x - mean) / std) * weights) + bias)",
                     "input_guard": "flag any input with |(x - mean) / std| > 4 as outside the training range",
                     "tiers": pkg["tiers"]})
    body["offline_sync"] = {
        "queue": "Keep captures and reports on the device while offline; send them in order when back online.",
        "auth": "Bearer session token from POST /api/auth/login",
        "endpoints": [
            {"what": "Module 1 capture (photo / video)", "method": "POST", "path": "/api/feature1/observations",
             "form": ["file", "estate_id", "block_id", "observed_on", "palm_tag", "notes"]},
            {"what": "Module 4 field report", "method": "POST", "path": "/api/feature4/reports",
             "form": ["estate_id", "block_id", "category", "severity", "observed_on", "description", "palm_tag", "photo"]},
            {"what": "Node heartbeat", "method": "POST", "path": "/api/feature5/nodes/{node_id}/heartbeat",
             "json": ["latency_ms", "fps", "offline_queue_count", "model_sha256"]},
        ],
        "rules": ["observed_on is the field date (never in the future); the server stamps the upload time.",
                  "Verify the artifact SHA-256 above before loading the model; report it in each heartbeat."],
    }
    if node is not None:
        body["node"] = {"id": node.id, "node_code": node.node_code, "estate": node.estate.name, "estate_id": node.estate_id,
                        "block": node.block.code if node.block else None, "device_tier": node.device_tier,
                        "tier_supported": pkg["tiers"][node.device_tier]["supported"],
                        "assigned_model_sha256": node.assigned_model_sha256}
    body["manifest_sha256"] = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
    return body


# ------------------------------------------------------------------ edge nodes
def effective_status(n: EdgeNode, at: datetime | None = None) -> str:
    if n.last_heartbeat_at is None:
        return "registered"
    at = at or datetime.now(timezone.utc)
    hb = n.last_heartbeat_at if n.last_heartbeat_at.tzinfo else n.last_heartbeat_at.replace(tzinfo=timezone.utc)
    age = at - hb
    if age <= timedelta(minutes=ONLINE_MINUTES):
        return "online"
    return "stale" if age <= timedelta(hours=STALE_HOURS) else "offline"


def node_out(n: EdgeNode) -> dict:
    hb = n.last_heartbeat_at
    return {"id": n.id, "estate_id": n.estate_id, "estate": n.estate.name, "data_class": n.estate.data_class,
            "block_id": n.block_id, "block": n.block.code if n.block else None, "node_code": n.node_code,
            "device_tier": n.device_tier, "status": effective_status(n),
            "assigned_feature": n.assigned_feature, "assigned_model_name": n.assigned_model_name,
            "assigned_model_sha256": n.assigned_model_sha256, "assigned_at": n.assigned_at.isoformat() if n.assigned_at else None,
            "assigned_by": (n.assigner.full_name or n.assigner.username) if n.assigner else None,
            "last_heartbeat_at": hb.isoformat() if hb else None,
            "heartbeat_label": None if hb else "No heartbeat recorded",
            "reported_latency_ms": n.reported_latency_ms, "reported_fps": n.reported_fps,
            "offline_queue_count": n.offline_queue_count,
            "model_mismatch": bool(n.reported_model_sha256 and n.assigned_model_sha256 and n.reported_model_sha256 != n.assigned_model_sha256),
            "reported_by": (n.reporter.full_name or n.reporter.username) if n.reporter else None,
            "notes": n.notes, "created_at": n.created_at.isoformat()}


def register_edge_node(db, user, estate_id: int, block_id: int | None, node_code: str, device_tier: str, notes: str) -> EdgeNode:
    e = db.get(Estate, estate_id)
    if e is None:
        raise NetworkError(404, "estate not found")
    if device_tier not in DEVICE_TIERS:
        raise NetworkError(422, f"device_tier must be one of {', '.join(DEVICE_TIERS)}")
    code = node_code.strip()
    if not code:
        raise NetworkError(422, "node code is required")
    if block_id is not None:
        b = db.get(Block, block_id)
        if b is None or b.estate_id != e.id:
            raise NetworkError(422, "block does not belong to the selected estate")
    if db.scalar(select(EdgeNode.id).where(EdgeNode.estate_id == e.id, EdgeNode.node_code == code)):
        raise NetworkError(409, f"node code {code} already exists in {e.name}")
    n = EdgeNode(estate_id=e.id, block_id=block_id, node_code=code, device_tier=device_tier, notes=notes.strip(), created_by=user.id)
    db.add(n); db.flush()
    return n


def assign_edge_model(db, user, n: EdgeNode, feature: str, model_sha256: str, settings, kind: str | None = None) -> EdgeNode:
    if feature not in ("feature1", "feature2"):
        raise NetworkError(422, "feature must be feature1 or feature2")
    if feature == "feature2":
        mode = "monthly" if _monthly_rows(db, n.estate_id) else "annual" if _annual_rows(db, n.estate_id) else None
        kind = kind or mode
        if kind is None:
            raise NetworkError(422, f"{n.estate.name} has no yield records, so no yield model fits it")
        if mode and kind != mode:
            raise NetworkError(422, f"{n.estate.name} uses the {mode} schema; a {kind} model cannot be assigned")
    pkg = package_for(db, settings, feature, kind)
    if not pkg["available"]:
        raise NetworkError(409, "the model file for this package is missing on the server")
    if (model_sha256 or "").lower() != pkg["file"]["sha256"]:
        raise NetworkError(422, "model checksum does not match the packaged artifact")
    ok, why = TIER_SUPPORT[feature][n.device_tier]
    if not ok:
        raise NetworkError(422, f"{n.device_tier}: {why}")
    n.assigned_feature, n.assigned_model_name, n.assigned_model_sha256 = feature, pkg["model_name"], pkg["file"]["sha256"]
    n.assigned_at, n.assigned_by = datetime.now(timezone.utc), user.id
    return n


def record_heartbeat(db, user, n: EdgeNode, latency_ms, fps, offline_queue_count, model_sha256) -> EdgeNode:
    for name, v in (("latency_ms", latency_ms), ("fps", fps)):
        if v is not None and (not isinstance(v, (int, float)) or v < 0 or v != v):
            raise NetworkError(422, f"{name} must be a number >= 0")
    if offline_queue_count is not None and offline_queue_count < 0:
        raise NetworkError(422, "offline_queue_count must be >= 0")
    n.last_heartbeat_at = datetime.now(timezone.utc)
    n.reported_latency_ms, n.reported_fps = latency_ms, fps
    if offline_queue_count is not None:
        n.offline_queue_count = offline_queue_count
    n.reported_model_sha256 = (model_sha256 or "").lower() or None
    n.heartbeat_by, n.status = user.id, "online"
    return n
