"""Feature 2 (Self-Learning Intelligence) service layer.

Handles:
- Loading & registering the evaluated Ridge yield baseline model (`feature="feature2"`)
- Idempotent import of audited T1 (42 blocks, 2012-2024) + W1 NASA POWER datasets
- Real-time block analytics, age-peer benchmarking, Beaufils DRIS scoring, and causal forecasting
- Self-learning retraining on estate yield + verified feedback -> CANDIDATE model version
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import statistics
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
from sqlalchemy import func, select

from .models import Block, Estate, ModelVersion, Observation, Palm, TrainingJob
from .models_census import InflorescenceTag
from .models_f2 import (
    BlockYieldRecord,
    CohortAnnualMetric,
    EstateWeatherMonthly,
    FieldFeedbackLog,
    LeafSampleRecord,
    SoilSampleRecord,
    TreatmentLog,
)

DEFAULT_PLANTATION_DIR = Path(r"C:\Users\iRaagul\OneDrive\Documents\Airei\Plantation")


def _ensure_ml_on_path(settings) -> None:
    """Make the repo root importable so `ml.feature2` resolves (ml_dir is <repo>/ml/feature1)."""
    root = str(Path(settings.ml_dir).resolve().parents[1])
    if root not in sys.path:
        sys.path.insert(0, root)


# Standard estate names (UI) -> legacy names used by earlier imports. Provenance stays in `region` and
# docs/DATASETS_AND_DEMO_GUIDE.md so the estate picker stays clean.
ESTATE_NAMES = {
    "t1": ("Estate 1", "Division A Historical Estate"),
    "yaligimba": ("Estate 2", "PHC Yaligimba Estate"),
    "lokutu": ("Estate 3", "PHC Lokutu Estate"),
}


def _find_or_create_estate(db, key: str, **defaults) -> Estate:
    """Idempotent: reuse the estate under its standard name, else rename a legacy-named one, else create it."""
    new, legacy = ESTATE_NAMES[key]
    estate = db.scalar(select(Estate).where(Estate.name == new))
    if estate is None:
        estate = db.scalar(select(Estate).where(Estate.name == legacy))
        if estate is not None:
            estate.name = new
        else:
            estate = Estate(name=new, data_class="real", **defaults)
            db.add(estate)
        db.flush()
    return estate


ANNUAL_MODEL_PREFIX = "feature2-annual-"
ANNUAL_FEATURES = [
    "age_t", "age_sq", "area_ha", "sph", "prev_yield_t_ha", "prev_abw_kg", "prev_bunch_no",
    "prev_fert_kg_palm", "prev_water_deficit_mm", "prev_fert_x_rain_ok",
]


def is_annual_model(mv: ModelVersion | None) -> bool:
    return bool(mv and mv.name.startswith(ANNUAL_MODEL_PREFIX))


def load_active_annual_mv(db) -> ModelVersion | None:
    """Active self-learned annual cohort model, if an admin has activated one."""
    return db.scalar(
        select(ModelVersion)
        .where(ModelVersion.feature == "feature2", ModelVersion.lifecycle == "active",
               ModelVersion.name.like(f"{ANNUAL_MODEL_PREFIX}%"))
        .order_by(ModelVersion.activated_at.desc().nulls_last(), ModelVersion.id.desc())
    )


def _read_json(path: Path) -> dict | None:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def _annual_feature_vector(prev: CohortAnnualMetric, area_ha: float | None, target_age: int) -> np.ndarray:
    """Causal annual features: target-year age + previous-year cohort outcomes/inputs (order = ANNUAL_FEATURES)."""
    wd = prev.water_deficit_mm or 0.0
    fert = prev.fert_kg_per_palm or 0.0
    rain_factor = 1.0 / (1.0 + abs(wd) / 300.0)
    return np.array([
        float(target_age), float(target_age ** 2) / 100.0,
        float(area_ha or prev.area_ha or 20.0), float(prev.sph or 143.0),
        float(prev.yield_t_ha), float(prev.abw_kg or 8.0), float(prev.bunch_no_per_palm or 10.0),
        float(fert), float(wd), float(fert) * rain_factor,
    ], dtype=np.float64)


def _residual_quantiles(y_true: np.ndarray, y_pred: np.ndarray, source: str) -> dict | None:
    """5th/95th percentiles of signed held-out residuals (actual - forecast); None if too few rows."""
    if len(y_true) < 10:
        return None
    res = np.asarray(y_true, dtype=np.float64) - np.asarray(y_pred, dtype=np.float64)
    return {
        "q05": round(float(np.quantile(res, 0.05)), 4),
        "q95": round(float(np.quantile(res, 0.95)), 4),
        "coverage": 0.9,
        "n": int(len(res)),
        "source": source,
    }


def forecast_interval(summary: dict | None) -> dict | None:
    """Prediction-interval offsets taken only from recorded held-out errors (never an invented margin).

    Priority: (1) stored residual quantiles written by self-learning retrains; (2) the empirical
    |error| coverage points (`within_0_30/0_50_t_ha`) of the selected Ridge on its validation /
    held-out split when they cover >= 80% of rows; (3) the recorded held-out (else LOO-CV) MAE,
    labelled as such with coverage unknown. Returns None when no evaluation summary exists.
    """
    if not summary:
        return None
    rq = summary.get("residual_quantiles")
    if rq and rq.get("q05") is not None and rq.get("q95") is not None:
        return {"low": float(rq["q05"]), "high": float(rq["q95"]), "coverage": rq.get("coverage"),
                "basis": f"{rq.get('source', 'held-out residuals')}: 5th-95th percentile of actual - forecast (n={rq.get('n')})"}
    models = summary.get("models") or {}
    ridge_key = next((k for k in models if k.startswith("ridge")), None)
    candidates = [
        ("validation split", (models.get(ridge_key) or {}).get("val") if ridge_key else None),
        ("held-out test", summary.get("holdout") or summary.get("ridge_test_2023")),
    ]
    for label, m in candidates:
        if not m:
            continue
        for thr, col in ((0.30, "within_0_30_t_ha"), (0.50, "within_0_50_t_ha")):
            cov = m.get(col)
            if cov is not None and cov >= 0.8:
                return {"low": -thr, "high": thr, "coverage": round(float(cov), 3),
                        "basis": f"{label} (n={m.get('n')}): {cov * 100:.1f}% of |errors| <= {thr:.2f} t/Ha"}
    for label, m in candidates[::-1]:
        if m and m.get("mae") is not None:
            mae = float(m["mae"])
            return {"low": -mae, "high": mae, "coverage": None,
                    "basis": f"+/- {label} MAE {mae:.2f} t/Ha (n={m.get('n')}); percentile coverage not recorded"}
    if summary.get("train_loocv_mae") is not None:
        mae = float(summary["train_loocv_mae"])
        return {"low": -mae, "high": mae, "coverage": None,
                "basis": f"+/- LOO-CV MAE {mae:.2f} t/Ha; percentile coverage not recorded"}
    return None


def _apply_interval(val: float | None, iv: dict | None) -> tuple[float | None, float | None]:
    """Range around a point forecast. If held-out residuals were one-sided (systematic bias) the range
    is extended to the forecast itself so it always contains it; it is never narrowed or invented."""
    if val is None or iv is None:
        return None, None
    return round(max(0.0, val + min(iv["low"], 0.0)), 3), round(max(0.0, val + max(iv["high"], 0.0)), 3)


def resolve_run_dir(mv: ModelVersion | None, expected_file: str, default_dir: Path) -> Path:
    """Resolve model run folder cleanly across hosts (handles Windows <-> Linux DB portability)."""
    if mv and mv.run_dir:
        cand = Path(mv.run_dir)
        if (cand / expected_file).exists():
            return cand
        leaf = mv.run_dir.replace("\\", "/").rstrip("/").split("/")[-1]
        if leaf:
            sibling = default_dir.parent / leaf
            if (sibling / expected_file).exists():
                return sibling
    return default_dir


def load_active_f2_model(db, settings) -> tuple[ModelVersion | None, dict | None, dict | None]:
    """Return (ModelVersion, ridge_artifact_dict, peer_curves_dict) for the active Feature 2 model."""
    mv = db.scalar(
        select(ModelVersion)
        .where(ModelVersion.feature == "feature2", ModelVersion.lifecycle == "active",
               ~ModelVersion.name.like(f"{ANNUAL_MODEL_PREFIX}%"))
        .order_by(ModelVersion.activated_at.desc().nulls_last(), ModelVersion.id.desc())
    )
    default_dir = settings.data_dir / "runs" / "feature2" / "yield_baseline_v1"
    run_dir = resolve_run_dir(mv, "ridge_model.json", default_dir)
    model_path = run_dir / "ridge_model.json"
    peer_path = run_dir / "peer_curves.json"
    if not model_path.exists():
        return mv, None, None
    model = json.loads(model_path.read_text(encoding="utf-8"))
    peers = json.loads(peer_path.read_text(encoding="utf-8")) if peer_path.exists() else {}
    return mv, model, peers


def ensure_f2_baseline_registered(db, settings) -> ModelVersion | None:
    """Register the offline evaluated baseline model (`yield_baseline_v1`) once if present on disk."""
    existing = db.scalar(select(ModelVersion).where(ModelVersion.feature == "feature2"))
    if existing is not None:
        return existing
    run_dir = settings.data_dir / "runs" / "feature2" / "yield_baseline_v1"
    model_path = run_dir / "ridge_model.json"
    summary_path = run_dir / "eval_summary.json"
    if not model_path.exists() or not summary_path.exists():
        return None
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    ridge_key = next((k for k in summary["models"] if k.startswith("ridge")), summary["selected_by_val_mae"])
    selected_metrics = summary["models"][ridge_key]
    baseline_r3 = summary["baselines"]["baseline_roll3m"]["test"]["mae"]
    sha = hashlib.sha256(model_path.read_bytes()).hexdigest()
    mv = ModelVersion(
        feature="feature2",
        name=f"feature2-yield-{ridge_key}",
        status="prototype",
        lifecycle="active",
        checkpoint_sha256=sha,
        run_dir=str(run_dir),
        settings={"split": "train<=2022, val=2023, test=2024", "baseline_roll3m_test_mae": baseline_r3},
        metrics={
            "source": "T1 + W1 temporal split (504 test block-months, 2024)",
            "val_mae": selected_metrics["val"]["mae"],
            "val_r2": selected_metrics["val"]["r2"],
            "test_mae": selected_metrics["test"]["mae"],
            "test_rmse": selected_metrics["test"]["rmse"],
            "test_r2": selected_metrics["test"]["r2"],
            "test_within_0_50": selected_metrics["test"]["within_0_50_t_ha"],
            "baseline_roll3m_test_mae": baseline_r3,
        },
        notes="Audited causal Ridge yield model (selected over baselines and MLP for stronger 2024 generalization).",
    )
    db.add(mv)
    db.commit()
    db.refresh(mv)
    return mv


def _ym_shift(year: int, month: int, delta: int) -> tuple[int, int]:
    idx = (year * 12 + (month - 1)) + delta
    return idx // 12, (idx % 12) + 1


def _build_feature_vector(
    *,
    year: int,
    month: int,
    age: int,
    area_ha: float,
    palms_per_ha: float,
    seed_type: str,
    yield_map: dict[tuple[int, int], float],
    weather_map: dict[tuple[int, int], dict],
    leaf_samples: list[LeafSampleRecord],
    age_median: dict[int, float],
    age_month_median: dict[tuple[int, int], float],
    global_med: float,
    seed_types: list[str],
    feature_names: list[str],
) -> tuple[np.ndarray | None, dict]:
    """Assemble causal feature vector for (year, month) from strictly prior months <= t-1."""
    hist = [yield_map.get(_ym_shift(year, month, -k)) for k in range(1, 13)]
    if any(v is None for v in hist):
        return None, {}

    w1 = weather_map.get(_ym_shift(year, month, -1))
    w2 = weather_map.get(_ym_shift(year, month, -2))
    w3 = weather_map.get(_ym_shift(year, month, -3))
    w6 = weather_map.get(_ym_shift(year, month, -6))
    w12 = weather_map.get(_ym_shift(year, month, -12))
    if None in (w1, w2, w3, w6, w12):
        # Fallback cleanly if multi-year weather archive only covers partial lags
        rain1 = w1["rain"] if w1 else 200.0
        rain3 = sum(x["rain"] for x in (w1, w2, w3) if x) or (rain1 * 3.0)
        rain6 = w6["rain"] if w6 else rain1
        rain12 = w12["rain"] if w12 else rain1
        temp1 = w1["temp"] if w1 else 26.5
        solar1 = w1["solar"] if w1 else 18.0
    else:
        rain1 = w1["rain"]
        rain3 = w1["rain"] + w2["rain"] + w3["rain"]
        rain6 = w6["rain"]
        rain12 = w12["rain"]
        temp1 = w1["temp"]
        solar1 = w1["solar"]

    roll3 = sum(hist[:3]) / 3.0
    roll6 = sum(hist[:6]) / 6.0
    roll12 = sum(hist) / 12.0
    roll12_std = statistics.pstdev(hist)
    peer_ref = age_median.get(age, age_median.get(str(age), global_med))

    prior_leaves = [ls for ls in leaf_samples if ls.sampling_year <= year - 1]
    if prior_leaves:
        le = max(prior_leaves, key=lambda s: (s.sampling_year, s.sampled_on))
        has_leaf = 1.0
        years_since_leaf = float(year - le.sampling_year)
        n_pct, p_pct, k_pct, mg_pct = le.n_pct, le.p_pct, le.k_pct, le.mg_pct
        dris_nbi = le.dris_nbi
        dris_k = float((le.dris_indices or {}).get("K", 0.0))
    else:
        has_leaf = 0.0
        years_since_leaf = 0.0
        n_pct = p_pct = k_pct = mg_pct = dris_nbi = dris_k = 0.0

    angle = 2.0 * math.pi * (month - 1) / 12.0
    feat = {
        "sin_m": math.sin(angle),
        "cos_m": math.cos(angle),
        "age": float(age),
        "age_sq": float(age ** 2) / 100.0,
        "area_ha": float(area_ha),
        "palms_per_ha": float(palms_per_ha),
        "lag_1m": float(hist[0]),
        "lag_2m": float(hist[1]),
        "lag_3m": float(hist[2]),
        "lag_12m": float(hist[11]),
        "roll_3m": roll3,
        "roll_6m": roll6,
        "roll_12m": roll12,
        "roll_12m_std": roll12_std,
        "block_rel_peer": roll12 / max(float(peer_ref), 0.1),
        "peer_age_month": float(age_month_median.get((age, month), age_month_median.get(f"{age}:{month}", peer_ref))),
        "rain_lag1": rain1,
        "rain_3m_sum": rain3,
        "rain_lag6": rain6,
        "rain_lag12": rain12,
        "temp_lag1": temp1,
        "solar_lag1": solar1,
        "has_leaf": has_leaf,
        "years_since_leaf": years_since_leaf,
        "leaf_n": n_pct,
        "leaf_p": p_pct,
        "leaf_k": k_pct,
        "leaf_mg": mg_pct,
        "dris_nbi": dris_nbi,
        "dris_k": dris_k,
    }
    for st in seed_types:
        feat[f"seed_{st}"] = 1.0 if seed_type == st else 0.0

    vec = np.array([feat.get(c, 0.0) for c in feature_names], dtype=np.float64)
    return vec, feat


def import_t1_estate(db, user, settings, estate_id: int | None = None,
                     t1_zip: Path | None = None, weather_csv: Path | None = None) -> dict:
    """Import audited T1 42-block oil palm productivity + leaf + soil + W1 weather records."""
    _ensure_ml_on_path(settings)
    from ml.feature2.dris import score_leaf_sample
    from ml.feature2.prepare import DEFAULT_T1_ZIP, DEFAULT_WEATHER_CSV, _to_float, load_raw_sources

    t1_path = t1_zip or DEFAULT_T1_ZIP
    w1_path = weather_csv or DEFAULT_WEATHER_CSV
    raw = load_raw_sources(t1_path, w1_path)

    if estate_id is not None:
        estate = db.get(Estate, estate_id)
        if estate is None:
            raise ValueError("estate not found")
    else:
        estate = _find_or_create_estate(db, "t1", region="Central Kalimantan", country="Indonesia",
                                        latitude=-2.207, longitude=113.913)

    existing_blocks = {b.code: b for b in db.scalars(select(Block).where(Block.estate_id == estate.id))}
    blk_created = 0
    for r in raw["blocks"]:
        code = r["Block_ID"]
        if code not in existing_blocks:
            b = Block(
                estate_id=estate.id,
                code=code,
                planting_year=int(r["Observed_Planting_Years"]) if r["Observed_Planting_Years"].isdigit() else None,
                area_ha=_to_float(r["Observed_Area_Ha"]),
            )
            db.add(b)
            existing_blocks[code] = b
            blk_created += 1
    db.flush()

    # Weather monthly
    existing_w = {(w.year, w.month) for w in db.scalars(select(EstateWeatherMonthly).where(EstateWeatherMonthly.estate_id == estate.id))}
    w_rows = []
    for r in raw["weather"]:
        yr, mo = int(r["Year"]), int(r["Month_Number"])
        if (yr, mo) in existing_w:
            continue
        w_rows.append(EstateWeatherMonthly(
            estate_id=estate.id,
            year=yr,
            month=mo,
            rain_mm_month=float(r["Rainfall_mm_day"]),
            solar_mj_m2_day=float(r["Solar_Radiation_MJ_m2_day"]),
            rh_pct=float(r["Relative_Humidity_pct"]),
            temp_c=float(r["Temperature_C"]),
            wind_ms=float(r["Wind_Speed_m_s"]),
            source="nasa-power",
        ))
    db.add_all(w_rows)

    # Yield rows (deduplicated on block_id, year, month)
    existing_y = {
        (y.block_id, y.year, y.month)
        for y in db.scalars(select(BlockYieldRecord).where(BlockYieldRecord.estate_id == estate.id))
    }
    y_rows = []
    for r in raw["productivity"]:
        b = existing_blocks.get(r["Block_ID"])
        if not b:
            continue
        yr, mo = int(r["Year"]), int(r["Month_Number"])
        if (b.id, yr, mo) in existing_y:
            continue
        y_rows.append(BlockYieldRecord(
            estate_id=estate.id,
            block_id=b.id,
            year=yr,
            month=mo,
            plant_age_years=int(r["Plant_Age_Years"]),
            plant_status=r["Plant_Status"],
            area_ha=_to_float(r["Area_Ha"]),
            palms_per_ha=_to_float(r["Palms_per_Ha"]),
            seed_type=r["Seed_Type"],
            yield_t_ha=float(r["Productivity_t_Ha"]),
            ffb_t=_to_float(r["FFB_Production_t"]),
            data_source="t1_historical",
        ))
    db.add_all(y_rows)

    # Leaf lab events mapped onto blocks
    existing_leaf = {
        (ls.block_id, ls.event_code)
        for ls in db.scalars(select(LeafSampleRecord).where(LeafSampleRecord.estate_id == estate.id))
        if ls.event_code
    }
    by_ev = {r["KCD_Event_ID"]: r for r in raw["leaf_events"]}
    leaf_rows = []
    for m in raw["kcd_membership"]:
        b = existing_blocks.get(m["Block_ID"])
        ev = by_ev.get(m["KCD_Event_ID"])
        if not b or not ev or (b.id, m["KCD_Event_ID"]) in existing_leaf:
            continue
        n, p, k = _to_float(ev["N_pct"]), _to_float(ev["P_pct"]), _to_float(ev["K_pct"])
        ca, mg = _to_float(ev["Ca_pct"]), _to_float(ev["Mg_pct"])
        b_ppm = _to_float(ev.get("B_ppm"))
        if None in (n, p, k, ca, mg):
            continue
        dris = score_leaf_sample(n, p, k, ca, mg, b_ppm)
        yr = int(ev["Sampling_Year"])
        leaf_rows.append(LeafSampleRecord(
            estate_id=estate.id,
            block_id=b.id,
            sampled_on=date(yr, 6, 15),
            sampling_year=yr,
            event_code=m["KCD_Event_ID"],
            n_pct=n, p_pct=p, k_pct=k, ca_pct=ca, mg_pct=mg, b_ppm=b_ppm,
            dris_nbi=dris["nbi"],
            most_limiting=dris["most_limiting"],
            dris_indices=dris["indices"],
            notes=f"{m['Sampling_Type']} (KCD members: {m['Member_Count']})",
            recorded_by=user.id,
        ))
    db.add_all(leaf_rows)

    # Soil events (only mapped blocks via soil_block_membership)
    existing_soil = {
        (ss.block_id, ss.event_code)
        for ss in db.scalars(select(SoilSampleRecord).where(SoilSampleRecord.estate_id == estate.id))
        if ss.event_code
    }
    soil_by_ev = {r["Soil_Event_ID"]: r for r in raw["soil_events"]}
    soil_rows = []
    for m in raw["soil_membership"]:
        b = existing_blocks.get(m["Block_ID"])
        ev = soil_by_ev.get(m["Soil_Event_ID"])
        if not b or not ev or (b.id, m["Soil_Event_ID"]) in existing_soil:
            continue
        bs = _to_float(ev.get("Base_Saturation_pct"))
        anomalies = ["base_saturation_gt_100"] if (bs is not None and bs > 100.0) else []
        yr = int(ev["Sampling_Year"])
        soil_rows.append(SoilSampleRecord(
            estate_id=estate.id,
            block_id=b.id,
            sampled_on=date(yr, 6, 15),
            sampling_year=yr,
            event_code=m["Soil_Event_ID"],
            ph_h2o=_to_float(ev.get("pH_H2O")),
            c_org_pct=_to_float(ev.get("C_Organic_pct")),
            n_total_pct=_to_float(ev.get("N_Total_pct")),
            p_avail_ppm=_to_float(ev.get("P_Available_ppm")),
            k_exch=_to_float(ev.get("K_exch_me_100g")),
            ca_exch=_to_float(ev.get("Ca_exch_me_100g")),
            mg_exch=_to_float(ev.get("Mg_exch_me_100g")),
            cec=_to_float(ev.get("CEC_KTK_me_100g")),
            base_sat_pct=bs,
            anomalies=anomalies,
            notes=f"{m['Sampling_Type']} (members: {m['Member_Count']})",
        ))
    db.add_all(soil_rows)
    db.commit()

    return {
        "estate_id": estate.id,
        "estate_name": estate.name,
        "blocks_created": blk_created,
        "yield_rows_added": len(y_rows),
        "leaf_records_added": len(leaf_rows),
        "soil_records_added": len(soil_rows),
        "weather_months_added": len(w_rows),
    }


def _to_float_clean(val) -> float | None:
    if val is None:
        return None
    s = str(val).replace(",", "").strip()
    if s in ("", "NA", "nan", "NaN", "None", "null"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _excel_serial_date(val) -> date | None:
    n = _to_float_clean(val)
    if n is None or n < 20000:
        return None
    return date(1899, 12, 30) + timedelta(days=int(round(n)))


_FERT_FOCUS = {
    "KISERITE": "Mg",
    "BORATE": "B",
    "MOP": "K",
    "DAP": "N/P",
    "UREE": "N",
    "TSP": "P",
}


def import_phc_yaligimba(db, user, settings, xlsx_path: Path | None = None) -> dict:
    """Import real PHC Yaligimba cohorts (2021-2023 actuals with Yield, ABW, Bunch No, Fert & Water Deficit)."""
    _ensure_ml_on_path(settings)
    from ml.feature2.train_phc import DEFAULT_YALIGIMBA_XLSX, load_yaligimba_cohorts

    src = xlsx_path or DEFAULT_YALIGIMBA_XLSX
    cohorts = load_yaligimba_cohorts(src)

    estate = _find_or_create_estate(db, "yaligimba", region="Tshopo (Yaligimba)", country="DR Congo",
                                    latitude=2.28, longitude=22.77)

    existing_blks = {b.code: b for b in db.scalars(select(Block).where(Block.estate_id == estate.id))}
    blk_created = 0
    seen_codes: set[str] = set()
    for c in cohorts:
        code = c["code"]
        if code in seen_codes:
            code = f"{code}-{len(seen_codes)}"
        seen_codes.add(code)
        c["resolved_code"] = code
        if code not in existing_blks:
            b = Block(estate_id=estate.id, code=code, planting_year=c["planting_year"], area_ha=c["area_ha"])
            db.add(b)
            existing_blks[code] = b
            blk_created += 1
    db.flush()

    existing_ann = {
        (m.block_id, m.year)
        for m in db.scalars(select(CohortAnnualMetric).where(CohortAnnualMetric.estate_id == estate.id))
    }
    existing_tr = {
        (t.block_id, t.applied_on, t.product_name)
        for t in db.scalars(select(TreatmentLog).where(TreatmentLog.estate_id == estate.id))
    }

    ann_rows, tr_rows = [], []
    for c in cohorts:
        b = existing_blks[c["resolved_code"]]
        for yr, d in c["years"].items():
            if (b.id, yr) not in existing_ann:
                ann_rows.append(CohortAnnualMetric(
                    estate_id=estate.id, block_id=b.id, year=yr, plant_age_years=d["age"],
                    area_ha=c["area_ha"], sph=c["sph"], abw_kg=d["abw_kg"],
                    bunch_no_per_palm=d["bunch_no"], yield_t_ha=d["yield_t_ha"],
                    production_t=d["prod_t"], fert_kg_per_palm=d["fert_kg_palm"],
                    water_deficit_mm=d["water_deficit_mm"], is_budget=False, data_source="phc_yaligimba",
                ))
            dt = date(yr, 6, 15)
            if d["fert_kg_palm"] > 0 and (b.id, dt, "Estate Inorganic Mix") not in existing_tr:
                tr_rows.append(TreatmentLog(
                    estate_id=estate.id, block_id=b.id, applied_on=dt, category="fertiliser",
                    product_name="Estate Inorganic Mix", nutrient_focus="NPK+Mg",
                    dose_kg_per_palm=round(d["fert_kg_palm"], 3), area_treated_ha=c["area_ha"],
                    notes=f"Annual cohort average ({c['estate']} / {c['division']})", recorded_by=user.id,
                ))
    db.add_all(ann_rows)
    db.add_all(tr_rows)
    db.commit()
    return {
        "estate_id": estate.id, "estate_name": estate.name,
        "blocks_created": blk_created, "annual_records_added": len(ann_rows),
        "treatments_added": len(tr_rows),
    }


def import_phc_lokutu(db, user, settings, plantation_dir: Path | None = None) -> dict:
    """Import real PHC Lokutu OMP exports: Fertilizer applications, IITA Leaf DRIS & IITA Soil labs."""
    _ensure_ml_on_path(settings)
    from ml.feature2.dris import score_leaf_sample
    from ml.feature2.train_phc import read_xlsx_sheet

    pdir = plantation_dir or DEFAULT_PLANTATION_DIR
    fert_rows_raw = read_xlsx_sheet(pdir / "Fertilizer Application by Block - LOKUTU.xlsx", 0)
    leaf_rows_raw = read_xlsx_sheet(pdir / "LeafAnalysis - LOKUTU.xlsx", 0)
    soil_rows_raw = read_xlsx_sheet(pdir / "SoilAnalysis - LOKUTU.xlsx", 0)

    estate = _find_or_create_estate(db, "lokutu", region="Tshopo (Lokutu)", country="DR Congo",
                                    latitude=1.15, longitude=23.56)

    def norm_code(div: str, fld: str, blk: str) -> str:
        return f"{div.strip()[:3].upper()}-{fld.strip()[:4].upper()}-{blk.strip()}"

    existing_blks = {b.code: b for b in db.scalars(select(Block).where(Block.estate_id == estate.id))}
    blk_created = 0

    def ensure_blk(div: str, fld: str, blk: str) -> Block:
        nonlocal blk_created
        code = norm_code(div, fld, blk)
        if code not in existing_blks:
            b = Block(estate_id=estate.id, code=code)
            db.add(b)
            existing_blks[code] = b
            blk_created += 1
        return existing_blks[code]

    for tbl in (fert_rows_raw[1:], leaf_rows_raw[1:], soil_rows_raw[1:]):
        for r in tbl:
            if len(r) > 3 and r[0] == "LOKUTU":
                ensure_blk(r[1], r[2], r[3])
    db.flush()

    # Treatments (each non-zero monthly application in fertActInorg1..12)
    existing_tr = {
        (t.block_id, t.applied_on, t.product_name)
        for t in db.scalars(select(TreatmentLog).where(TreatmentLog.estate_id == estate.id))
    }
    tr_rows = []
    for r in fert_rows_raw[1:]:
        if len(r) < 7 or r[0] != "LOKUTU":
            continue
        yr = int(_to_float_clean(r[4]) or 0)
        prod = r[5].strip()
        if not yr or not prod:
            continue
        b = existing_blks[norm_code(r[1], r[2], r[3])]
        meth = r[6].strip() if len(r) > 6 else ""
        focus = _FERT_FOCUS.get(prod.upper(), "NPK")
        added_monthly = False
        for mo in range(1, 13):
            kg = _to_float_clean(r[6 + mo]) if len(r) > 6 + mo else None
            if kg and kg > 0:
                dt = date(yr, mo, 15)
                if (b.id, dt, prod) not in existing_tr:
                    existing_tr.add((b.id, dt, prod))
                    tr_rows.append(TreatmentLog(
                        estate_id=estate.id, block_id=b.id, applied_on=dt, category="fertiliser",
                        product_name=prod, nutrient_focus=focus,
                        notes=f"Applied {round(kg, 1)} kg ({meth or 'Manual'}, {r[1]}/{r[2]})",
                        recorded_by=user.id,
                    ))
                added_monthly = True
        if not added_monthly:
            tot = _to_float_clean(r[19]) if len(r) > 19 else None
            if tot and tot > 0:
                dt = date(yr, 6, 15)
                if (b.id, dt, prod) not in existing_tr:
                    existing_tr.add((b.id, dt, prod))
                    tr_rows.append(TreatmentLog(
                        estate_id=estate.id, block_id=b.id, applied_on=dt, category="fertiliser",
                        product_name=prod, nutrient_focus=focus,
                        notes=f"Annual total {round(tot, 1)} kg ({meth or 'Manual'}, {r[1]}/{r[2]})",
                        recorded_by=user.id,
                    ))

    # Leaf lab samples (IITA Lab)
    lhdr = leaf_rows_raw[0]
    lidx = {c: i for i, c in enumerate(lhdr)}
    existing_leaf = {
        (ls.block_id, ls.event_code)
        for ls in db.scalars(select(LeafSampleRecord).where(LeafSampleRecord.estate_id == estate.id))
        if ls.event_code
    }
    leaf_rows = []
    for r in leaf_rows_raw[1:]:
        if len(r) <= lidx["leafMg_pcDM"] or r[0] != "LOKUTU":
            continue
        b = existing_blks[norm_code(r[1], r[2], r[3])]
        ev = r[lidx["leafSampleID"]].strip() or f"LOK_{b.code}_{r[lidx['Yr']]}"
        if (b.id, ev) in existing_leaf:
            continue
        n = _to_float_clean(r[lidx["leafN_pcDM"]])
        p = _to_float_clean(r[lidx["leafP_pcDM"]])
        k = _to_float_clean(r[lidx["leafK_pcDM"]])
        mg = _to_float_clean(r[lidx["leafMg_pcDM"]])
        ca = _to_float_clean(r[lidx["leafCa_pcDM"]]) if len(r) > lidx["leafCa_pcDM"] else None
        b_ppm = _to_float_clean(r[lidx["leafB_mg_kg"]]) if len(r) > lidx["leafB_mg_kg"] else None
        if None in (n, p, k, ca, mg):
            continue
        yr = int(_to_float_clean(r[lidx["Yr"]]) or 2023)
        dt = _excel_serial_date(r[lidx["leafSampleDt"]]) or date(yr, 6, 15)
        dris = score_leaf_sample(n, p, k, ca, mg, b_ppm)
        leaf_rows.append(LeafSampleRecord(
            estate_id=estate.id, block_id=b.id, sampled_on=dt, sampling_year=yr, event_code=ev,
            n_pct=n, p_pct=p, k_pct=k, ca_pct=ca, mg_pct=mg, b_ppm=b_ppm,
            dris_nbi=dris["nbi"], most_limiting=dris["most_limiting"], dris_indices=dris["indices"],
            notes=f"{r[lidx['leafAnalysisLab']].strip()} (Frond {r[lidx['leafSampleFrond']]})",
            recorded_by=user.id,
        ))

    # Soil lab samples (IITA Lab)
    shdr = soil_rows_raw[0]
    sidx = {c: i for i, c in enumerate(shdr)}
    existing_soil = {
        (ss.block_id, ss.event_code)
        for ss in db.scalars(select(SoilSampleRecord).where(SoilSampleRecord.estate_id == estate.id))
        if ss.event_code
    }
    soil_rows = []
    for r in soil_rows_raw[1:]:
        if len(r) <= sidx["soilPHH2O"] or r[0] != "LOKUTU":
            continue
        b = existing_blks[norm_code(r[1], r[2], r[3])]
        ev = r[sidx["soilSampleID"]].strip() or f"SOIL_{b.code}"
        if (b.id, ev) in existing_soil:
            continue
        dt = _excel_serial_date(r[sidx["soilSampleDt"]]) or date(2021, 11, 1)
        get_s = lambda col: _to_float_clean(r[sidx[col]]) if (col in sidx and len(r) > sidx[col]) else None
        soil_rows.append(SoilSampleRecord(
            estate_id=estate.id, block_id=b.id, sampled_on=dt, sampling_year=dt.year, event_code=ev,
            ph_h2o=get_s("soilPHH2O"), c_org_pct=get_s("soilOrgC_pc"), n_total_pct=get_s("soilTotN_pc"),
            p_avail_ppm=get_s("soilAvailP_mg_kg"), k_exch=get_s("soilExchK_cmol_kg"),
            ca_exch=get_s("soilExchCa_cmol_kg"), mg_exch=get_s("soilExchMg_cmol_kg"),
            cec=get_s("soilCEC_cmol_kg"),
            notes=f"{r[sidx['soilAnalysisLab']].strip()} {r[sidx['soilSampleDepth']].strip()}",
        ))

    db.add_all(tr_rows)
    db.add_all(leaf_rows)
    db.add_all(soil_rows)
    db.commit()
    return {
        "estate_id": estate.id, "estate_name": estate.name,
        "blocks_created": blk_created, "treatments_added": len(tr_rows),
        "leaf_records_added": len(leaf_rows), "soil_records_added": len(soil_rows),
    }


def _csv_int(r: dict, col: str) -> int:
    v = (r.get(col) or "").strip()
    try:
        return int(float(v))
    except ValueError:
        raise ValueError(f"'{col}' must be a whole number (got '{v}')") from None


def _csv_date(r: dict, col: str) -> date:
    v = (r.get(col) or "").strip()
    try:
        return date.fromisoformat(v[:10])
    except ValueError:
        raise ValueError(f"'{col}' must be a date as YYYY-MM-DD (got '{v}')") from None


def upload_estate_csv(db, user, estate_id: int, kind: str, csv_bytes: bytes, settings) -> dict:
    """Import custom CSV data (yields, leaf_samples, or treatments) into an existing estate."""
    _ensure_ml_on_path(settings)
    from ml.feature2.dris import score_leaf_sample

    estate = db.get(Estate, estate_id)
    if estate is None:
        raise ValueError("estate not found")
    if kind not in ("yields", "leaf_samples", "treatments"):
        raise ValueError("kind must be yields, leaf_samples, or treatments")
    try:
        text = csv_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError("CSV must be UTF-8 text (re-save it as 'CSV UTF-8' from Excel)") from None
    try:
        reader = csv.DictReader(io.StringIO(text))
        rows = [{(k or "").strip(): v for k, v in r.items()} for r in reader]
    except csv.Error as exc:
        raise ValueError(f"could not parse CSV: {exc}") from None
    if not rows:
        raise ValueError("CSV file has no data rows (header only or empty)")
    cols = {c for c in rows[0].keys() if c}
    need = {
        "yields": {"block_code", "year", "month", "yield_t_ha"},
        "leaf_samples": {"block_code", "sampled_on", "n_pct", "p_pct", "k_pct", "ca_pct", "mg_pct"},
        "treatments": {"block_code", "applied_on", "category", "product_name"},
    }[kind]
    missing = need - cols
    if missing:
        raise ValueError(
            f"{kind} CSV is missing required column(s): {', '.join(sorted(missing))} "
            f"(required: {', '.join(sorted(need))}; download the template for the exact header)"
        )

    blocks = {b.code: b for b in db.scalars(select(Block).where(Block.estate_id == estate.id))}
    blk_created = 0

    def get_or_create_block(code: str) -> Block:
        nonlocal blk_created
        c = (code or "").strip()
        if not c:
            raise ValueError("'block_code' is empty")
        if c not in blocks:
            b = Block(estate_id=estate.id, code=c)
            db.add(b)
            db.flush()
            blocks[c] = b
            blk_created += 1
        return blocks[c]

    added = skipped = 0
    line_no = 1

    def _ingest_rows() -> None:
        nonlocal added, skipped, line_no
        if kind == "yields":
            existing_y = {
                (y.block_id, y.year, y.month): y
                for y in db.scalars(select(BlockYieldRecord).where(BlockYieldRecord.estate_id == estate.id))
            }
            for line_no, r in enumerate(rows, start=2):
                b = get_or_create_block(r["block_code"])
                yr, mo = _csv_int(r, "year"), _csv_int(r, "month")
                val = _to_float_clean(r["yield_t_ha"])
                if val is None or not (1 <= mo <= 12):
                    skipped += 1
                    continue
                status = (r.get("plant_status") or "TM-Utama").strip()
                age = (yr - b.planting_year) if b.planting_year else _to_float_clean(r.get("plant_age_years"))
                if (b.id, yr, mo) in existing_y:
                    existing_y[(b.id, yr, mo)].yield_t_ha = val
                else:
                    db.add(BlockYieldRecord(
                        estate_id=estate.id, block_id=b.id, year=yr, month=mo,
                        plant_age_years=int(age) if age is not None else None,
                        plant_status=status, area_ha=b.area_ha, yield_t_ha=val, data_source="csv_upload",
                    ))
                added += 1
        elif kind == "leaf_samples":
            for line_no, r in enumerate(rows, start=2):
                b = get_or_create_block(r["block_code"])
                n = _to_float_clean(r["n_pct"]); p = _to_float_clean(r["p_pct"]); k = _to_float_clean(r["k_pct"])
                ca = _to_float_clean(r["ca_pct"]); mg = _to_float_clean(r["mg_pct"]); bp = _to_float_clean(r.get("b_ppm"))
                if None in (n, p, k, ca, mg):
                    skipped += 1
                    continue
                dt = _csv_date(r, "sampled_on")
                dris = score_leaf_sample(n, p, k, ca, mg, bp)
                db.add(LeafSampleRecord(
                    estate_id=estate.id, block_id=b.id, sampled_on=dt, sampling_year=dt.year,
                    event_code=f"CSV_{b.code}_{dt.isoformat()}",
                    n_pct=n, p_pct=p, k_pct=k, ca_pct=ca, mg_pct=mg, b_ppm=bp,
                    dris_nbi=dris["nbi"], most_limiting=dris["most_limiting"], dris_indices=dris["indices"],
                    notes=(r.get("notes") or "CSV upload").strip(), recorded_by=user.id,
                ))
                added += 1
        elif kind == "treatments":
            for line_no, r in enumerate(rows, start=2):
                b = get_or_create_block(r["block_code"])
                dt = _csv_date(r, "applied_on")
                db.add(TreatmentLog(
                    estate_id=estate.id, block_id=b.id, applied_on=dt,
                    category=r["category"].strip().lower() or "fertiliser",
                    product_name=r["product_name"].strip(),
                    nutrient_focus=(r.get("nutrient_focus") or "NPK").strip(),
                    dose_kg_per_palm=_to_float_clean(r.get("dose_kg_per_palm")),
                    area_treated_ha=_to_float_clean(r.get("area_treated_ha")) or b.area_ha,
                    notes=(r.get("notes") or "CSV upload").strip(), recorded_by=user.id,
                ))
                added += 1

    try:
        _ingest_rows()
    except (ValueError, KeyError) as exc:
        db.rollback()
        raise ValueError(f"{kind} CSV line {line_no}: {exc}") from None
    db.commit()
    return {"estate_id": estate.id, "kind": kind, "blocks_created": blk_created,
            "rows_processed": added, "rows_skipped": skipped}


def _f1_context_by_block(db, estate_id: int) -> dict[int, dict]:
    """Pull Feature 1 pollination signal per block (observations + census tags/sex ratio/fruit set)."""
    from .routers.feature1 import sex_ratio_female_pct

    ctx: dict[int, dict] = defaultdict(lambda: {
        "captures": 0, "flowers": 0, "male_tags": 0, "female_tags": 0, "weevil_ratios": [], "fruit_sets": [],
        "ai_female": 0, "ai_male": 0, "ai_sexed_captures": 0, "last_capture": None
    })
    for o in db.scalars(select(Observation).where(Observation.estate_id == estate_id, Observation.status == "done")):
        c = ctx[o.block_id]
        c["captures"] += 1
        c["flowers"] += (o.flower_count or 0)
        c["last_capture"] = max(filter(None, (c["last_capture"], o.observed_on)))
        if o.female_count is not None:  # Stage-2 AI counts persisted by the worker
            c["ai_sexed_captures"] += 1
            c["ai_female"] += o.female_count
            c["ai_male"] += (o.male_count or 0) + (o.male_dead_count or 0)

    tags = db.scalars(
        select(InflorescenceTag)
        .join(Palm, InflorescenceTag.palm_id == Palm.id)
        .join(Block, Palm.block_id == Block.id)
        .where(Block.estate_id == estate_id)
    ).all()
    for t in tags:
        bid = t.palm.block_id
        if t.sex == "male":
            ctx[bid]["male_tags"] += 1
        elif t.sex == "female":
            ctx[bid]["female_tags"] += 1
        for v in t.visits:
            if t.sex == "male" and v.weevils_per_spikelet is not None:
                ctx[bid]["weevil_ratios"].append(v.weevils_per_spikelet)
        if t.bunch and t.bunch.fruit_set_pct is not None:
            ctx[bid]["fruit_sets"].append(t.bunch.fruit_set_pct)

    out = {}
    for bid, d in ctx.items():
        out[bid] = {
            "f1_captures": d["captures"],
            "f1_flowers_per_capture": round(d["flowers"] / d["captures"], 2) if d["captures"] else None,
            "male_tags": d["male_tags"],
            "female_tags": d["female_tags"],
            "sex_ratio_female_pct": sex_ratio_female_pct(d["male_tags"], d["female_tags"]),
            "weevils_per_spikelet": round(sum(d["weevil_ratios"]) / len(d["weevil_ratios"]), 2) if d["weevil_ratios"] else None,
            "fruit_set_pct": round(sum(d["fruit_sets"]) / len(d["fruit_sets"]), 1) if d["fruit_sets"] else None,
            "ai_female": d["ai_female"], "ai_male": d["ai_male"], "ai_sexed_captures": d["ai_sexed_captures"],
            "ai_sex_ratio_female_pct": sex_ratio_female_pct(d["ai_male"], d["ai_female"]),
            "last_capture": d["last_capture"].isoformat() if d["last_capture"] else None,
        }
    return out


def compute_estate_analytics(db, estate_id: int, settings) -> dict:
    """Compute block-level yield performance, peer comparisons, DRIS scores, forecasts & gaps."""
    _ensure_ml_on_path(settings)
    from ml.feature2.dris import score_leaf_sample

    estate = db.get(Estate, estate_id)
    if estate is None:
        raise ValueError("estate not found")

    ensure_f2_baseline_registered(db, settings)
    active_mv, model_art, peer_curves = load_active_f2_model(db, settings)

    blocks = db.scalars(select(Block).where(Block.estate_id == estate_id).order_by(Block.code)).all()
    yields = db.scalars(
        select(BlockYieldRecord)
        .where(BlockYieldRecord.estate_id == estate_id)
        .order_by(BlockYieldRecord.year, BlockYieldRecord.month)
    ).all()
    annual_rows = db.scalars(
        select(CohortAnnualMetric)
        .where(CohortAnnualMetric.estate_id == estate_id, CohortAnnualMetric.is_budget == False)  # noqa: E712
        .order_by(CohortAnnualMetric.year)
    ).all()
    is_annual = (len(yields) == 0 and len(annual_rows) > 0)
    annual_art, annual_eval, annual_mv = None, None, None
    if is_annual:
        annual_mv = load_active_annual_mv(db)
        ann_dir = resolve_run_dir(annual_mv, "ridge_annual_model.json", settings.data_dir / "runs" / "feature2" / "phc_annual_v1")
        annual_art = _read_json(ann_dir / "ridge_annual_model.json")
        annual_eval = _read_json(ann_dir / "phc_eval_summary.json")
        interval = forecast_interval(annual_eval)
    else:
        mon_dir = resolve_run_dir(active_mv, "eval_summary.json", settings.data_dir / "runs" / "feature2" / "yield_baseline_v1")
        interval = forecast_interval(_read_json(mon_dir / "eval_summary.json"))

    leaves = db.scalars(
        select(LeafSampleRecord)
        .where(LeafSampleRecord.estate_id == estate_id)
        .order_by(LeafSampleRecord.sampling_year.desc(), LeafSampleRecord.sampled_on.desc())
    ).all()
    soils = db.scalars(select(SoilSampleRecord).where(SoilSampleRecord.estate_id == estate_id)).all()
    treatments = db.scalars(
        select(TreatmentLog).where(TreatmentLog.estate_id == estate_id).order_by(TreatmentLog.applied_on.desc())
    ).all()
    feedbacks = db.scalars(
        select(FieldFeedbackLog).where(FieldFeedbackLog.estate_id == estate_id).order_by(FieldFeedbackLog.observed_on.desc())
    ).all()
    weather_rows = db.scalars(
        select(EstateWeatherMonthly).where(EstateWeatherMonthly.estate_id == estate_id)
    ).all()
    f1_ctx = _f1_context_by_block(db, estate_id)

    weather_map = {
        (w.year, w.month): {"rain": w.rain_mm_month, "temp": w.temp_c, "solar": w.solar_mj_m2_day}
        for w in weather_rows
    }

    y_by_blk: dict[int, list[BlockYieldRecord]] = defaultdict(list)
    ann_by_blk: dict[int, list[CohortAnnualMetric]] = defaultdict(list)
    ym_agg: dict[tuple[int, int], list[float]] = defaultdict(list)
    age_agg: dict[int, list[float]] = defaultdict(list)
    if is_annual:
        for ar in annual_rows:
            ann_by_blk[ar.block_id].append(ar)
            ym_agg[(ar.year, 1)].append(ar.yield_t_ha)
            if ar.plant_age_years is not None:
                age_agg[ar.plant_age_years].append(ar.yield_t_ha)
    else:
        for y in yields:
            y_by_blk[y.block_id].append(y)
            if y.plant_status != "TBM":
                ym_agg[(y.year, y.month)].append(y.yield_t_ha)
                if y.plant_age_years is not None:
                    age_agg[y.plant_age_years].append(y.yield_t_ha)

    # Combine trained T1 peer curve fallback (only for monthly mode) with current estate age medians
    trained_age_med = {} if is_annual else {int(k): float(v) for k, v in (peer_curves or {}).get("age_median_train", {}).items()}
    trained_am_med = {} if is_annual else (peer_curves or {}).get("age_month_median_train", {})
    estate_age_med = {a: statistics.median(v) for a, v in age_agg.items()}
    global_med = (
        statistics.median(v for vals in age_agg.values() for v in vals)
        if age_agg else float((peer_curves or {}).get("global_train_median", 1.35))
    )

    leaf_by_blk: dict[int, list[LeafSampleRecord]] = defaultdict(list)
    for ls in leaves:
        leaf_by_blk[ls.block_id].append(ls)
    soil_by_blk: dict[int, list[SoilSampleRecord]] = defaultdict(list)
    for ss in soils:
        soil_by_blk[ss.block_id].append(ss)
    treat_by_blk: dict[int, list[TreatmentLog]] = defaultdict(list)
    for tr in treatments:
        treat_by_blk[tr.block_id].append(tr)
    fb_by_blk: dict[int, list[FieldFeedbackLog]] = defaultdict(list)
    for fb in feedbacks:
        fb_by_blk[fb.block_id].append(fb)

    block_rows = []
    forecast_ready_count = 0
    below_peer_count = 0
    nutrient_risk_count = 0

    for b in blocks:
        by = y_by_blk.get(b.id, [])
        ba = ann_by_blk.get(b.id, [])
        if is_annual:
            latest_a = ba[-1] if ba else None
            prev_a = ba[-2] if len(ba) >= 2 else None
            avg12 = round(latest_a.yield_t_ha, 3) if latest_a else None
            yoy_pct = (
                round((latest_a.yield_t_ha - prev_a.yield_t_ha) / prev_a.yield_t_ha * 100.0, 1)
                if (latest_a and prev_a and prev_a.yield_t_ha) else None
            )
            age = latest_a.plant_age_years if latest_a else ((datetime.now().year - b.planting_year) if b.planting_year else None)
            peer_med = estate_age_med.get(age) if age is not None else None
            vs_peer_pct = round((avg12 - peer_med) / peer_med * 100.0, 1) if (avg12 is not None and peer_med) else None
            if vs_peer_pct is not None and vs_peer_pct < -10.0:
                below_peer_count += 1

            forecast_val = None
            forecast_target = f"{latest_a.year + 1}" if latest_a else None
            forecast_note = None
            if annual_art and latest_a:
                f_age = (age + 1) if age is not None else 10
                vec = _annual_feature_vector(latest_a, b.area_ha, f_age)
                mu = np.array(annual_art["mean"], dtype=np.float64)
                sd = np.array(annual_art["std"], dtype=np.float64)
                w = np.array(annual_art["weights"], dtype=np.float64)
                forecast_val = round(float(np.clip(((vec - mu) / sd) @ w + annual_art["bias"], 0.0, None)), 3)
                forecast_ready_count += 1
            elif not ba:
                forecast_note = "No annual history"
            else:
                forecast_note = "Annual model not loaded"
            latest_ym = str(latest_a.year) if latest_a else None
            latest_y_val = round(latest_a.yield_t_ha, 3) if latest_a else None
            latest_status = "Annual Cohort" if latest_a else None
            yield_cnt = len(ba)
            cohort_extra = {
                "abw_kg": round(latest_a.abw_kg, 2) if (latest_a and latest_a.abw_kg is not None) else None,
                "bunch_no": round(latest_a.bunch_no_per_palm, 1) if (latest_a and latest_a.bunch_no_per_palm is not None) else None,
                "fert_kg_palm": round(latest_a.fert_kg_per_palm, 2) if (latest_a and latest_a.fert_kg_per_palm is not None) else None,
                "water_deficit_mm": round(latest_a.water_deficit_mm, 1) if (latest_a and latest_a.water_deficit_mm is not None) else None,
            }
        else:
            mature = [r for r in by if r.plant_status != "TBM"]
            latest = by[-1] if by else None
            latest_mature = mature[-1] if mature else None
            last12 = mature[-12:]
            prev12 = mature[-24:-12]

            avg12 = round(sum(r.yield_t_ha for r in last12) / len(last12), 3) if last12 else None
            prev12_avg = (sum(r.yield_t_ha for r in prev12) / len(prev12)) if prev12 else None
            yoy_pct = round((avg12 - prev12_avg) / prev12_avg * 100.0, 1) if (avg12 is not None and prev12_avg) else None

            age = (latest.plant_age_years if (latest and latest.plant_age_years is not None)
                   else ((datetime.now().year - b.planting_year) if b.planting_year else None))
            peer_med = (
                estate_age_med.get(age) if (age is not None and age in estate_age_med)
                else (trained_age_med.get(age) if age is not None else None)
            )
            vs_peer_pct = round((avg12 - peer_med) / peer_med * 100.0, 1) if (avg12 is not None and peer_med) else None
            if vs_peer_pct is not None and vs_peer_pct < -10.0:
                below_peer_count += 1

            # Next-month causal forecast using active Ridge model
            forecast_val = None
            forecast_target = None
            forecast_note = None
            if model_art and latest_mature:
                ny, nm = _ym_shift(latest_mature.year, latest_mature.month, 1)
                forecast_target = f"{ny}-{nm:02d}"
                ymap = {(r.year, r.month): r.yield_t_ha for r in by}
                next_age = (age + (1 if nm == 1 else 0)) if age is not None else 12
                vec, _ = _build_feature_vector(
                    year=ny,
                    month=nm,
                    age=next_age,
                    area_ha=b.area_ha or (latest_mature.area_ha or 20.0),
                    palms_per_ha=latest_mature.palms_per_ha or 136.0,
                    seed_type=latest_mature.seed_type,
                    yield_map=ymap,
                    weather_map=weather_map,
                    leaf_samples=leaf_by_blk.get(b.id, []),
                    age_median={**trained_age_med, **estate_age_med},
                    age_month_median=trained_am_med,
                    global_med=global_med,
                    seed_types=model_art.get("seed_types", []),
                    feature_names=model_art["feature_names"],
                )
                if vec is not None:
                    mu = np.array(model_art["mean"], dtype=np.float64)
                    sd = np.array(model_art["std"], dtype=np.float64)
                    w = np.array(model_art["weights"], dtype=np.float64)
                    forecast_val = round(float(np.clip(((vec - mu) / sd) @ w + model_art["bias"], 0.0, None)), 3)
                    forecast_ready_count += 1
                else:
                    forecast_note = "Needs 12 months history"
            elif not by:
                forecast_note = "No yield history"
            elif latest and latest.plant_status == "TBM":
                forecast_note = "Immature (TBM)"
            else:
                forecast_note = "Model not loaded"
            latest_ym = f"{latest.year}-{latest.month:02d}" if latest else None
            latest_y_val = round(latest.yield_t_ha, 3) if latest else None
            latest_status = latest.plant_status if latest else None
            yield_cnt = len(by)
            cohort_extra = None

        # Leaf + DRIS
        b_leaves = leaf_by_blk.get(b.id, [])
        latest_leaf = b_leaves[0] if b_leaves else None
        leaf_diag = None
        if latest_leaf:
            leaf_score = score_leaf_sample(
                latest_leaf.n_pct, latest_leaf.p_pct, latest_leaf.k_pct,
                latest_leaf.ca_pct, latest_leaf.mg_pct, latest_leaf.b_ppm
            )
            leaf_diag = {
                "sampling_year": latest_leaf.sampling_year,
                "sampled_on": latest_leaf.sampled_on.isoformat(),
                "n_pct": round(latest_leaf.n_pct, 3),
                "p_pct": round(latest_leaf.p_pct, 3),
                "k_pct": round(latest_leaf.k_pct, 3),
                "ca_pct": round(latest_leaf.ca_pct, 3),
                "mg_pct": round(latest_leaf.mg_pct, 3),
                "b_ppm": round(latest_leaf.b_ppm, 1) if latest_leaf.b_ppm is not None else None,
                "dris_nbi": leaf_score["nbi"],
                "most_limiting": leaf_score["most_limiting"],
                "indices": leaf_score["indices"],
                "statuses": leaf_score["statuses"],
            }
            if any(st == "low" for st in leaf_score["statuses"].values()) or leaf_score["nbi"] >= 60.0:
                nutrient_risk_count += 1

        f1 = f1_ctx.get(b.id, {
            "f1_captures": 0, "f1_flowers_per_capture": None, "male_tags": 0, "female_tags": 0,
            "sex_ratio_female_pct": None, "weevils_per_spikelet": None, "fruit_set_pct": None,
            "ai_female": 0, "ai_male": 0, "ai_sexed_captures": 0, "ai_sex_ratio_female_pct": None, "last_capture": None
        })
        b_treats = treat_by_blk.get(b.id, [])
        b_fbs = fb_by_blk.get(b.id, [])
        verified_fbs = [fb for fb in b_fbs if fb.outcome_status != "pending"]

        # Transparent, strictly evidence-grounded primary signal
        signals = []
        if leaf_diag and any(v == "low" for v in leaf_diag["statuses"].values()):
            signals.append(f"Low leaf {leaf_diag['most_limiting']} (DRIS {leaf_diag['indices'][leaf_diag['most_limiting']]})")
        if f1["fruit_set_pct"] is not None and f1["fruit_set_pct"] < 65.0:
            signals.append(f"Low fruit set ({f1['fruit_set_pct']}%)")
        if vs_peer_pct is not None and vs_peer_pct < -10.0:
            signals.append(f"Below age peer ({vs_peer_pct}%)")

        if signals:
            signal_status = "attention"
            signal_label = " · ".join(signals)
        elif avg12 is not None or leaf_diag or f1["f1_captures"]:
            signal_status = "balanced"
            signal_label = "On track"
        else:
            # Treatments or soil alone are inputs, not evidence of block performance: never call them "On track".
            signal_status = "no_data"
            has_soil = bool(soil_by_blk.get(b.id))
            signal_label = ("Treatments / soil logged; no yield or leaf data" if (b_treats and has_soil)
                            else "Treatments logged; no yield or lab data" if b_treats
                            else "Soil lab only; no yield or leaf data" if has_soil
                            else "No yield or lab records yet")

        b_soils = soil_by_blk.get(b.id, [])
        soil_latest = (
            {"sampling_year": b_soils[0].sampling_year, "ph_h2o": b_soils[0].ph_h2o,
             "p_avail_ppm": b_soils[0].p_avail_ppm, "cec": b_soils[0].cec}
            if b_soils else None
        )

        f_lo, f_hi = _apply_interval(forecast_val, interval)
        block_rows.append({
            "block_id": b.id,
            "code": b.code,
            "planting_year": b.planting_year,
            "plant_age_years": age,
            "area_ha": b.area_ha,
            "plant_status": latest_status,
            "yield_months": yield_cnt,
            "latest_year_month": latest_ym,
            "latest_yield_t_ha": latest_y_val,
            "avg_12m_t_ha": avg12,
            "yoy_change_pct": yoy_pct,
            "peer_median_t_ha": round(peer_med, 3) if peer_med is not None else None,
            "vs_peer_pct": vs_peer_pct,
            "forecast_target": forecast_target,
            "forecast_next_t_ha": forecast_val,
            "forecast_low": f_lo,
            "forecast_high": f_hi,
            "forecast_note": forecast_note,
            "cohort_extra": cohort_extra,
            "leaf": leaf_diag,
            "soil_count": len(b_soils),
            "soil_latest": soil_latest,
            "treatments_count": len(b_treats),
            "last_treatment": {
                "applied_on": b_treats[0].applied_on.isoformat(),
                "product": b_treats[0].product_name,
                "nutrient_focus": b_treats[0].nutrient_focus,
            } if b_treats else None,
            "feedback_count": len(b_fbs),
            "verified_feedback_count": len(verified_fbs),
            "f1_pollination": f1,
            "signal_status": signal_status,
            "signal_label": signal_label,
        })

    # Monthly estate yield series (latest 36 months)
    monthly_series = [
        {
            "ym": f"{yr}" if is_annual else f"{yr}-{mo:02d}",
            "mean_t_ha": round(sum(vals) / len(vals), 3),
            "blocks_reporting": len(vals),
            "rain_mm": round(weather_map[(yr, mo)]["rain"], 1) if (yr, mo) in weather_map else None,
        }
        for (yr, mo), vals in sorted(ym_agg.items())[-36:]
    ]

    # Age-peer comparison curve (estate vs trained historical curve)
    all_ages = sorted(set(trained_age_med) | set(estate_age_med))
    age_curve = [
        {
            "age": a,
            "estate_median_t_ha": round(estate_age_med[a], 3) if a in estate_age_med else None,
            "reference_median_t_ha": round(trained_age_med[a], 3) if a in trained_age_med else None,
        }
        for a in all_ages
    ]

    avg_estate_yield = (
        round(sum(r["avg_12m_t_ha"] for r in block_rows if r["avg_12m_t_ha"] is not None) /
              max(sum(1 for r in block_rows if r["avg_12m_t_ha"] is not None), 1), 3)
        if any(r["avg_12m_t_ha"] is not None for r in block_rows) else None
    )

    return {
        "estate": {"id": estate.id, "name": estate.name, "data_class": estate.data_class},
        "yield_mode": "annual" if is_annual else "monthly",
        "yield_unit": "t/Ha/yr" if is_annual else "t/Ha/mo",
        "kpis": {
            "blocks_total": len(blocks),
            "yield_records": len(annual_rows) if is_annual else len(yields),
            "avg_12m_yield_t_ha": avg_estate_yield,
            "forecast_ready_blocks": forecast_ready_count,
            "below_peer_blocks": below_peer_count,
            "nutrient_risk_blocks": nutrient_risk_count,
            "leaf_samples": len(leaves),
            "soil_samples": len(soils),
            "treatments_logged": len(treatments),
            "feedback_total": len(feedbacks),
            "feedback_verified": sum(1 for fb in feedbacks if fb.outcome_status != "pending"),
        },
        "forecast_interval": (
            {"coverage": interval["coverage"], "basis": interval["basis"]} if interval else None
        ),
        "model": (
            {
                "id": annual_mv.id, "name": annual_mv.name, "status": annual_mv.status, "metrics": annual_mv.metrics,
            }
            if (is_annual and annual_mv)
            else {
                "id": None,
                "name": "feature2-phc-annual-ridge-v1",
                "status": "prototype",
                "metrics": {
                    "source": annual_eval.get("split"),
                    "test_mae": (annual_eval.get("holdout") or annual_eval.get("ridge_test_2023") or {}).get("mae"),
                    "test_rmse": (annual_eval.get("holdout") or annual_eval.get("ridge_test_2023") or {}).get("rmse"),
                    "test_r2": (annual_eval.get("holdout") or annual_eval.get("ridge_test_2023") or {}).get("r2"),
                },
            }
            if (is_annual and annual_eval)
            else {
                "id": active_mv.id if active_mv else None,
                "name": active_mv.name if active_mv else "not-loaded",
                "status": active_mv.status if active_mv else "none",
                "metrics": active_mv.metrics if active_mv else {},
            }
        ),
        "monthly_series": monthly_series,
        "age_curve": age_curve,
        "blocks": block_rows,
        "recent_treatments": [
            {
                "id": tr.id, "block": tr.block.code, "block_id": tr.block_id,
                "applied_on": tr.applied_on.isoformat(), "category": tr.category,
                "product_name": tr.product_name, "nutrient_focus": tr.nutrient_focus,
                "dose_kg_per_palm": tr.dose_kg_per_palm, "area_treated_ha": tr.area_treated_ha,
                "notes": tr.notes,
            }
            for tr in treatments[:20]
        ],
        "recent_feedback": [
            {
                "id": fb.id, "block": fb.block.code, "block_id": fb.block_id,
                "observed_on": fb.observed_on.isoformat(), "issue_category": fb.issue_category,
                "action_taken": fb.action_taken, "outcome_status": fb.outcome_status,
                "verified_yield_t_ha": fb.verified_yield_t_ha,
                "recommendation_helpful": fb.recommendation_helpful, "notes": fb.notes,
            }
            for fb in feedbacks[:20]
        ],
    }


def run_self_learning_retrain(db, admin, estate_id: int | None, settings) -> dict:
    """Retrain a candidate Feature 2 Ridge yield model on real DB block yield + feedback records.

    Holds out the most recent 20% of observed months per estate strictly for temporal evaluation,
    fits Ridge on the earlier 80%, saves a candidate ModelVersion(feature='feature2'), and never
    auto-activates it. When no mature monthly rows exist but annual cohort rows (`m2_cohort_annual`)
    do, it trains the annual cohort model instead (see `_retrain_annual_cohort`).
    """
    _ensure_ml_on_path(settings)
    from ml.feature2.train_eval import eval_predictions, fit_ridge, predict_ridge

    q = select(BlockYieldRecord).join(Estate, BlockYieldRecord.estate_id == Estate.id).where(
        BlockYieldRecord.plant_status != "TBM",
        Estate.data_class.in_(settings.retrain_data_classes),
    )
    if estate_id is not None:
        q = q.where(BlockYieldRecord.estate_id == estate_id)
    records = db.scalars(q.order_by(BlockYieldRecord.year, BlockYieldRecord.month)).all()
    if not records:
        return _retrain_annual_cohort(db, admin, estate_id, settings)
    if len(records) < 120:
        raise ValueError(f"need at least 120 mature block-month records to retrain (found {len(records)})")

    _, active_art, _ = load_active_f2_model(db, settings)
    feature_names = active_art["feature_names"] if active_art else [
        "sin_m", "cos_m", "age", "age_sq", "area_ha", "palms_per_ha",
        "lag_1m", "lag_2m", "lag_3m", "lag_12m", "roll_3m", "roll_6m", "roll_12m", "roll_12m_std",
        "block_rel_peer", "peer_age_month", "rain_lag1", "rain_3m_sum", "rain_lag6", "rain_lag12",
        "temp_lag1", "solar_lag1", "has_leaf", "years_since_leaf", "leaf_n", "leaf_p", "leaf_k",
        "leaf_mg", "dris_nbi", "dris_k",
    ]
    seed_types = active_art.get("seed_types", []) if active_art else sorted({r.seed_type for r in records})

    by_blk: dict[int, list[BlockYieldRecord]] = defaultdict(list)
    all_yms = sorted({(r.year, r.month) for r in records})
    cutoff_idx = max(1, int(len(all_yms) * 0.8))
    cutoff_ym = all_yms[cutoff_idx]

    age_tr = defaultdict(list)
    am_tr = defaultdict(list)
    for r in records:
        by_blk[r.block_id].append(r)
        if (r.year, r.month) < cutoff_ym and r.plant_age_years is not None:
            age_tr[r.plant_age_years].append(r.yield_t_ha)
            am_tr[(r.plant_age_years, r.month)].append(r.yield_t_ha)

    global_med = statistics.median([v for vals in age_tr.values() for v in vals]) if age_tr else 1.35
    age_median = {a: statistics.median(v) for a, v in age_tr.items()}
    am_median = {k: statistics.median(v) for k, v in am_tr.items()}

    # Weather and leaves per estate
    est_ids = {r.estate_id for r in records}
    w_by_est: dict[int, dict] = defaultdict(dict)
    for w in db.scalars(select(EstateWeatherMonthly).where(EstateWeatherMonthly.estate_id.in_(est_ids))):
        w_by_est[w.estate_id][(w.year, w.month)] = {"rain": w.rain_mm_month, "temp": w.temp_c, "solar": w.solar_mj_m2_day}

    l_by_blk: dict[int, list[LeafSampleRecord]] = defaultdict(list)
    for ls in db.scalars(select(LeafSampleRecord).where(LeafSampleRecord.estate_id.in_(est_ids))):
        l_by_blk[ls.block_id].append(ls)

    verified_fb_count = db.scalar(
        select(func.count(FieldFeedbackLog.id)).where(
            FieldFeedbackLog.estate_id.in_(est_ids),
            FieldFeedbackLog.outcome_status != "pending",
        )
    ) or 0

    X_tr, y_tr, X_val, y_val = [], [], [], []
    for bid, rows in by_blk.items():
        ymap = {(r.year, r.month): r.yield_t_ha for r in rows}
        for r in rows:
            vec, _ = _build_feature_vector(
                year=r.year, month=r.month,
                age=r.plant_age_years or 12,
                area_ha=r.area_ha or 20.0,
                palms_per_ha=r.palms_per_ha or 136.0,
                seed_type=r.seed_type,
                yield_map=ymap,
                weather_map=w_by_est.get(r.estate_id, {}),
                leaf_samples=l_by_blk.get(bid, []),
                age_median=age_median,
                age_month_median=am_median,
                global_med=global_med,
                seed_types=seed_types,
                feature_names=feature_names,
            )
            if vec is None:
                continue
            if (r.year, r.month) < cutoff_ym:
                X_tr.append(vec); y_tr.append(r.yield_t_ha)
            else:
                X_val.append(vec); y_val.append(r.yield_t_ha)

    if len(X_tr) < 60 or len(X_val) < 12:
        raise ValueError(f"not enough causal feature rows after 12m history filter (train={len(X_tr)}, holdout={len(X_val)})")

    Xtr_a, ytr_a = np.array(X_tr), np.array(y_tr)
    Xva_a, yva_a = np.array(X_val), np.array(y_val)

    best_alpha, best_params, best_mae = 10.0, None, float("inf")
    for alpha in (5.0, 10.0, 25.0, 50.0, 100.0):
        w, b, mu, sd = fit_ridge(Xtr_a, ytr_a, alpha)
        vp = predict_ridge(Xva_a, w, b, mu, sd)
        mae = float(np.mean(np.abs(vp - yva_a)))
        if mae < best_mae:
            best_mae = mae; best_alpha = alpha; best_params = (w, b, mu, sd)

    w, b, mu, sd = best_params
    va_pred = predict_ridge(Xva_a, w, b, mu, sd)
    holdout_metrics = eval_predictions(yva_a, va_pred)
    cutoff_label = f"{cutoff_ym[0]}-{cutoff_ym[1]:02d}"

    run_name = datetime.now(timezone.utc).strftime("f2_retrain_%Y%m%d_%H%M%S")
    run_dir = settings.data_dir / "runs" / "feature2" / run_name
    run_dir.mkdir(parents=True, exist_ok=True)
    model_json = {
        "feature_names": feature_names,
        "mean": mu.tolist(), "std": sd.tolist(), "weights": w.tolist(),
        "bias": float(b), "alpha": float(best_alpha), "seed_types": seed_types,
    }
    model_path = run_dir / "ridge_model.json"
    model_path.write_text(json.dumps(model_json, indent=2), encoding="utf-8")
    (run_dir / "peer_curves.json").write_text(json.dumps({
        "age_median_train": age_median,
        "age_month_median_train": {f"{k[0]}:{k[1]}": v for k, v in am_median.items()},
        "global_train_median": global_med,
    }, indent=2), encoding="utf-8")
    (run_dir / "eval_summary.json").write_text(json.dumps({
        "split": f"train < {cutoff_label}, holdout >= {cutoff_label}",
        "holdout": holdout_metrics,
        "residual_quantiles": _residual_quantiles(yva_a, va_pred, f"temporal holdout >= {cutoff_label}"),
    }, indent=2), encoding="utf-8")

    sha = hashlib.sha256(model_path.read_bytes()).hexdigest()
    mv = ModelVersion(
        feature="feature2",
        name=f"feature2-yield-{run_name}",
        status="prototype",
        lifecycle="candidate",
        checkpoint_sha256=sha,
        run_dir=str(run_dir),
        settings={"alpha": best_alpha, "cutoff_ym": f"{cutoff_ym[0]}-{cutoff_ym[1]:02d}", "train_rows": len(Xtr_a)},
        metrics={
            "source": f"estate temporal holdout >= {cutoff_ym[0]}-{cutoff_ym[1]:02d} ({len(Xva_a)} rows)",
            "test_mae": holdout_metrics["mae"],
            "test_rmse": holdout_metrics["rmse"],
            "test_r2": holdout_metrics["r2"],
            "test_within_0_50": holdout_metrics["within_0_50_t_ha"],
            "verified_feedback_records": verified_fb_count,
        },
        notes=f"Self-learning candidate trained on {len(Xtr_a)} block-months ({verified_fb_count} verified field feedback logs).",
    )
    db.add(mv)
    db.flush()
    job = TrainingJob(
        feature="feature2",
        status="done",
        stage="done",
        run_name=run_name,
        local_dataset=f"db:estate_id={estate_id or 'all'}",
        data_summary={"train_rows": len(Xtr_a), "holdout_rows": len(Xva_a), "verified_feedback": verified_fb_count},
        recipe={"model": "ridge", "alpha": best_alpha},
        model_version_id=mv.id,
        created_by=admin.id,
        finished_at=datetime.now(timezone.utc),
    )
    db.add(job)
    db.commit()
    return {"model_version_id": mv.id, "name": mv.name, "lifecycle": mv.lifecycle, "mode": "monthly", "metrics": mv.metrics}


def _retrain_annual_cohort(db, admin, estate_id: int | None, settings) -> dict:
    """Self-learning retrain for annual cohort estates (`m2_cohort_annual`, actuals only).

    Builds causal year-pairs (previous-year cohort metrics -> next-year t/Ha), holds out the latest
    target year, picks Ridge alpha by leave-one-out CV on the training years only, and saves a
    never-auto-activated candidate `feature2-annual-*` ModelVersion with held-out residual quantiles.
    """
    from ml.feature2.train_eval import eval_predictions, fit_ridge, predict_ridge

    q = select(CohortAnnualMetric).join(Estate, CohortAnnualMetric.estate_id == Estate.id).where(
        CohortAnnualMetric.is_budget == False,  # noqa: E712
        Estate.data_class.in_(settings.retrain_data_classes),
    )
    if estate_id is not None:
        q = q.where(CohortAnnualMetric.estate_id == estate_id)
    rows = db.scalars(q.order_by(CohortAnnualMetric.block_id, CohortAnnualMetric.year)).all()
    if not rows:
        raise ValueError(
            "no yield history to retrain on: 0 mature monthly block-yield rows and 0 annual cohort rows "
            f"for {'estate ' + str(estate_id) if estate_id is not None else 'any estate'} "
            f"(retrain data classes: {', '.join(settings.retrain_data_classes)})"
        )

    area_by_blk = {b.id: b.area_ha for b in db.scalars(select(Block).where(Block.id.in_({r.block_id for r in rows})))}
    by_blk: dict[int, list[CohortAnnualMetric]] = defaultdict(list)
    for r in rows:
        by_blk[r.block_id].append(r)
    pairs: list[tuple[int, np.ndarray, float]] = []
    for bid, seq in by_blk.items():
        for prev, cur in zip(seq, seq[1:]):
            if cur.year != prev.year + 1:
                continue
            t_age = (cur.plant_age_years if cur.plant_age_years is not None
                     else (prev.plant_age_years + 1 if prev.plant_age_years is not None else 10))
            pairs.append((cur.year, _annual_feature_vector(prev, area_by_blk.get(bid), t_age), float(cur.yield_t_ha)))

    target_years = sorted({p[0] for p in pairs})
    if len(target_years) < 2:
        raise ValueError(
            f"annual cohort retrain needs consecutive-year pairs for at least 2 target years so the latest can be "
            f"held out (found {len(pairs)} pairs across target years {target_years or 'none'} from {len(rows)} cohort rows)"
        )
    hold_year = target_years[-1]
    tr = [p for p in pairs if p[0] < hold_year]
    va = [p for p in pairs if p[0] == hold_year]
    if len(tr) < 8 or len(va) < 3:
        raise ValueError(f"not enough annual cohort pairs (train={len(tr)} need >=8, holdout {hold_year}={len(va)} need >=3)")

    Xtr, ytr = np.array([p[1] for p in tr]), np.array([p[2] for p in tr])
    Xva, yva = np.array([p[1] for p in va]), np.array([p[2] for p in va])
    n = len(ytr)
    best_alpha, best_loo = 5.0, float("inf")
    for alpha in (1.0, 2.0, 5.0, 10.0, 25.0, 50.0):
        errs = []
        for i in range(n):
            m = np.ones(n, dtype=bool)
            m[i] = False
            w, b, mu, sd = fit_ridge(Xtr[m], ytr[m], alpha)
            errs.append(abs(float(predict_ridge(Xtr[i:i + 1], w, b, mu, sd)[0]) - ytr[i]))
        loo = float(np.mean(errs))
        if loo < best_loo:
            best_loo, best_alpha = loo, alpha
    w, b, mu, sd = fit_ridge(Xtr, ytr, best_alpha)
    va_pred = predict_ridge(Xva, w, b, mu, sd)
    holdout = eval_predictions(yva, va_pred)
    split = f"train target years {target_years[0]}-{hold_year - 1} ({len(tr)} pairs, LOO-CV alpha), holdout {hold_year} ({len(va)} pairs)"

    run_name = datetime.now(timezone.utc).strftime("f2_annual_retrain_%Y%m%d_%H%M%S")
    run_dir = settings.data_dir / "runs" / "feature2" / run_name
    run_dir.mkdir(parents=True, exist_ok=True)
    model_path = run_dir / "ridge_annual_model.json"
    model_path.write_text(json.dumps({
        "feature_names": ANNUAL_FEATURES, "mean": mu.tolist(), "std": sd.tolist(), "weights": w.tolist(),
        "bias": float(b), "alpha": float(best_alpha),
    }, indent=2), encoding="utf-8")
    (run_dir / "phc_eval_summary.json").write_text(json.dumps({
        "split": split, "selected_alpha": best_alpha, "train_loocv_mae": round(best_loo, 4), "holdout": holdout,
        "residual_quantiles": _residual_quantiles(yva, va_pred, f"held-out year {hold_year}"),
    }, indent=2), encoding="utf-8")

    est_ids = {r.estate_id for r in rows}
    verified_fb_count = db.scalar(
        select(func.count(FieldFeedbackLog.id)).where(
            FieldFeedbackLog.estate_id.in_(est_ids), FieldFeedbackLog.outcome_status != "pending",
        )
    ) or 0
    mv = ModelVersion(
        feature="feature2",
        name=f"{ANNUAL_MODEL_PREFIX}{run_name}",
        status="prototype",
        lifecycle="candidate",
        checkpoint_sha256=hashlib.sha256(model_path.read_bytes()).hexdigest(),
        run_dir=str(run_dir),
        settings={"mode": "annual", "alpha": best_alpha, "holdout_year": hold_year, "train_rows": len(tr)},
        metrics={
            "source": split,
            "test_mae": holdout["mae"], "test_rmse": holdout["rmse"], "test_r2": holdout["r2"],
            "train_loocv_mae": round(best_loo, 4),
            "verified_feedback_records": verified_fb_count,
        },
        notes=f"Annual cohort self-learning candidate trained on {len(tr)} cohort year-pairs.",
    )
    db.add(mv)
    db.flush()
    db.add(TrainingJob(
        feature="feature2", status="done", stage="done", run_name=run_name,
        local_dataset=f"db:m2_cohort_annual:estate_id={estate_id or 'all'}",
        data_summary={"train_rows": len(tr), "holdout_rows": len(va), "verified_feedback": verified_fb_count},
        recipe={"model": "ridge_annual", "alpha": best_alpha},
        model_version_id=mv.id, created_by=admin.id, finished_at=datetime.now(timezone.utc),
    ))
    db.commit()
    return {"model_version_id": mv.id, "name": mv.name, "lifecycle": mv.lifecycle, "mode": "annual", "metrics": mv.metrics}
