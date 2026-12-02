"""Leak-free dataset loader and causal feature builder for Module 2 yield analytics.

Reads normalized raw tables from the T1 archive + NASA POWER clean monthly weather CSV:
- Keeps only mature block-months (`Plant_Status != 'TBM'`; all TBM rows are 0.0 t/Ha)
- Enforces strictly causal features at prediction month `t`:
  * Autoregressive block yields strictly from `<= t - 1` (requires >= 12 months mature history or uses prior available lags cleanly via explicit mask/fallback)
  * Weather strictly from `<= t - 1` (monthly rain totals in mm/month, temp C, solar MJ/m2/day)
  * Leaf nutrition & DRIS NBI strictly from prior sampling years (`Sampling_Year <= year - 1`) with explicit `years_since_leaf`
  * No synthetic soil imputation (soil sampled only on 7/42 blocks in 2017 & 2020)
"""
from __future__ import annotations

import csv
import io
import math
import statistics
import zipfile
from collections import defaultdict
from pathlib import Path

from .dris import score_leaf_sample

DEFAULT_T1_ZIP = Path(r"C:\Users\iRaagul\Downloads\Long-Term Block-Level Oil Palm Productivity Datase.zip")
DEFAULT_WEATHER_CSV = Path(r"C:\Users\iRaagul\OneDrive\Documents\Airei\Palm_AI\data\NASA_POWER_Monthly_Weather_Clean.csv")

BASE_IN_ZIP = "Long-Term Block-Level Oil Palm Productivity Datase/"


def _to_float(val) -> float | None:
    if val is None:
        return None
    s = str(val).strip()
    if s in ("", "NA", "nan", "NaN", "None", "null"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def load_raw_sources(t1_zip: Path = DEFAULT_T1_ZIP, weather_csv: Path = DEFAULT_WEATHER_CSV) -> dict:
    """Read raw T1 tables and W1 monthly weather without mutating source files."""
    with zipfile.ZipFile(t1_zip) as z:
        def rd(name: str) -> list[dict]:
            return list(csv.DictReader(io.StringIO(z.read(BASE_IN_ZIP + name).decode("utf-8-sig"))))

        blocks = rd("block_characteristics.csv")
        prod = rd("productivity_monthly.csv")
        leaf_events = rd("leaf_sampling_event.csv")
        kcd_mem = rd("kcd_block_membership.csv")
        soil_events = rd("soil_sampling_event.csv")
        soil_mem = rd("soil_block_membership.csv")

    with open(weather_csv, encoding="utf-8-sig") as f:
        weather = list(csv.DictReader(f))

    return {
        "blocks": blocks,
        "productivity": prod,
        "leaf_events": leaf_events,
        "kcd_membership": kcd_mem,
        "soil_events": soil_events,
        "soil_membership": soil_mem,
        "weather": weather,
    }


def _map_leaf_by_block_year(leaf_events: list[dict], kcd_mem: list[dict]) -> dict[str, dict[int, dict]]:
    """Expand KCD composite memberships onto blocks per sampling year (never broadcasting across years)."""
    by_event = {r["KCD_Event_ID"]: r for r in leaf_events}
    out: dict[str, dict[int, dict]] = defaultdict(dict)
    for m in kcd_mem:
        ev = by_event.get(m["KCD_Event_ID"])
        if not ev:
            continue
        yr = int(m["Sampling_Year"])
        n = _to_float(ev["N_pct"])
        p = _to_float(ev["P_pct"])
        k = _to_float(ev["K_pct"])
        ca = _to_float(ev["Ca_pct"])
        mg = _to_float(ev["Mg_pct"])
        b = _to_float(ev.get("B_ppm"))
        if None in (n, p, k, ca, mg):
            continue
        dris = score_leaf_sample(n, p, k, ca, mg, b)
        out[m["Block_ID"]][yr] = {
            "year": yr,
            "kcd_event_id": m["KCD_Event_ID"],
            "sampling_type": m["Sampling_Type"],
            "n_pct": n, "p_pct": p, "k_pct": k, "ca_pct": ca, "mg_pct": mg, "b_ppm": b,
            "dris": dris,
        }
    return out


def _index_weather(weather_rows: list[dict]) -> dict[tuple[int, int], dict]:
    out = {}
    for r in weather_rows:
        yr, mo = int(r["Year"]), int(r["Month_Number"])
        # Note: NASA POWER PRECTOTCORR_SUM is exported in Clean CSV under header Rainfall_mm_day
        # despite storing monthly totals (mm/month).
        out[(yr, mo)] = {
            "rain_mm_month": float(r["Rainfall_mm_day"]),
            "solar": float(r["Solar_Radiation_MJ_m2_day"]),
            "rh_pct": float(r["Relative_Humidity_pct"]),
            "temp_c": float(r["Temperature_C"]),
            "wind_ms": float(r["Wind_Speed_m_s"]),
        }
    return out


def _ym_shift(year: int, month: int, delta_months: int) -> tuple[int, int]:
    idx = (year * 12 + (month - 1)) + delta_months
    return idx // 12, (idx % 12) + 1


def build_mature_panel(raw: dict, train_end_year: int = 2022) -> dict:
    """Construct causal feature rows for mature block-months along with train-only peer benchmarks."""
    weather = _index_weather(raw["weather"])
    leaf_by_blk = _map_leaf_by_block_year(raw["leaf_events"], raw["kcd_membership"])

    # Organize full block histories by (block_id, year, month)
    prod_by_blk: dict[str, dict[tuple[int, int], dict]] = defaultdict(dict)
    for r in raw["productivity"]:
        blk = r["Block_ID"]
        yr, mo = int(r["Year"]), int(r["Month_Number"])
        prod_by_blk[blk][(yr, mo)] = {
            "block_id": blk,
            "year": yr,
            "month": mo,
            "age": int(r["Plant_Age_Years"]),
            "status": r["Plant_Status"],
            "area_ha": float(r["Area_Ha"]),
            "palms_per_ha": float(r["Palms_per_Ha"]),
            "seed_type": r["Seed_Type"],
            "yield_t_ha": float(r["Productivity_t_Ha"]),
            "ffb_t": float(r["FFB_Production_t"]),
        }

    # Compute age-peer medians strictly from training split mature rows
    age_yields_train: dict[int, list[float]] = defaultdict(list)
    age_month_yields_train: dict[tuple[int, int], list[float]] = defaultdict(list)
    seed_types_set: set[str] = set()
    for blk_map in prod_by_blk.values():
        for rec in blk_map.values():
            if rec["year"] <= train_end_year and rec["status"] != "TBM":
                age_yields_train[rec["age"]].append(rec["yield_t_ha"])
                age_month_yields_train[(rec["age"], rec["month"])].append(rec["yield_t_ha"])
                seed_types_set.add(rec["seed_type"])

    global_train_med = statistics.median(
        v for vals in age_yields_train.values() for v in vals
    )
    age_median = {a: statistics.median(v) for a, v in age_yields_train.items()}
    age_month_median = {k: statistics.median(v) for k, v in age_month_yields_train.items()}
    seed_types = sorted(seed_types_set)

    rows = []
    skipped_insufficient_history = 0

    for blk, blk_map in sorted(prod_by_blk.items()):
        for (yr, mo), rec in sorted(blk_map.items()):
            if rec["status"] == "TBM":
                continue

            # Require 12 prior months of observations (may include TBM transition at age 3 -> TM-1)
            hist_12 = [blk_map.get(_ym_shift(yr, mo, -k)) for k in range(1, 13)]
            if any(h is None for h in hist_12):
                skipped_insufficient_history += 1
                continue

            lag1 = hist_12[0]["yield_t_ha"]
            lag2 = hist_12[1]["yield_t_ha"]
            lag3 = hist_12[2]["yield_t_ha"]
            lag12 = hist_12[11]["yield_t_ha"]
            roll3 = sum(h["yield_t_ha"] for h in hist_12[:3]) / 3.0
            roll6 = sum(h["yield_t_ha"] for h in hist_12[:6]) / 6.0
            roll12 = sum(h["yield_t_ha"] for h in hist_12) / 12.0
            roll12_std = statistics.pstdev(h["yield_t_ha"] for h in hist_12)

            # Compare block's trailing 12-month yield to train-fold peer median at prior-6m midpoint age
            peer_ref = age_median.get(rec["age"], global_train_med)
            block_rel_peer = roll12 / max(peer_ref, 0.1)

            # Weather strictly from <= t-1
            w1 = weather.get(_ym_shift(yr, mo, -1))
            w2 = weather.get(_ym_shift(yr, mo, -2))
            w3 = weather.get(_ym_shift(yr, mo, -3))
            w6 = weather.get(_ym_shift(yr, mo, -6))
            w12 = weather.get(_ym_shift(yr, mo, -12))
            if None in (w1, w2, w3, w6, w12):
                skipped_insufficient_history += 1
                continue

            # Latest leaf lab sample strictly BEFORE prediction year (<= year - 1)
            blk_leaf = leaf_by_blk.get(blk, {})
            prior_leaf_years = [y for y in blk_leaf if y <= yr - 1]
            if prior_leaf_years:
                ly = max(prior_leaf_years)
                le = blk_leaf[ly]
                has_leaf = 1.0
                years_since_leaf = float(yr - ly)
                n_pct, p_pct, k_pct, mg_pct = le["n_pct"], le["p_pct"], le["k_pct"], le["mg_pct"]
                dris_nbi = le["dris"]["nbi"]
                dris_k = le["dris"]["indices"]["K"]
            else:
                has_leaf = 0.0
                years_since_leaf = 0.0
                n_pct = p_pct = k_pct = mg_pct = dris_nbi = dris_k = 0.0

            angle = 2.0 * math.pi * (mo - 1) / 12.0
            feat = {
                "sin_m": math.sin(angle),
                "cos_m": math.cos(angle),
                "age": float(rec["age"]),
                "age_sq": float(rec["age"] ** 2) / 100.0,
                "area_ha": rec["area_ha"],
                "palms_per_ha": rec["palms_per_ha"],
                "lag_1m": lag1,
                "lag_2m": lag2,
                "lag_3m": lag3,
                "lag_12m": lag12,
                "roll_3m": roll3,
                "roll_6m": roll6,
                "roll_12m": roll12,
                "roll_12m_std": roll12_std,
                "block_rel_peer": block_rel_peer,
                "peer_age_month": age_month_median.get((rec["age"], mo), peer_ref),
                "rain_lag1": w1["rain_mm_month"],
                "rain_3m_sum": w1["rain_mm_month"] + w2["rain_mm_month"] + w3["rain_mm_month"],
                "rain_lag6": w6["rain_mm_month"],
                "rain_lag12": w12["rain_mm_month"],
                "temp_lag1": w1["temp_c"],
                "solar_lag1": w1["solar"],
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
                feat[f"seed_{st}"] = 1.0 if rec["seed_type"] == st else 0.0

            split = "train" if yr <= train_end_year else ("val" if yr == train_end_year + 1 else "test")
            rows.append({
                "block_id": blk,
                "year": yr,
                "month": mo,
                "split": split,
                "status": rec["status"],
                "target_yield_t_ha": rec["yield_t_ha"],
                "features": feat,
            })

    return {
        "rows": rows,
        "skipped_insufficient_history": skipped_insufficient_history,
        "feature_names": list(rows[0]["features"].keys()) if rows else [],
        "age_median_train": age_median,
        "age_month_median_train": {f"{a}:{m}": v for (a, m), v in sorted(age_month_median.items())},
        "global_train_median": global_train_med,
        "seed_types": seed_types,
    }
