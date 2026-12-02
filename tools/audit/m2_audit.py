"""Module 2 (Self-Learning Intelligence) - Phase 1 read-only data & leakage audit.

Audits the raw T1 productivity/leaf/soil tables, NASA POWER W1 weather file,
and the derived Palm_AI tabular/DRIS CSVs before any Module 2 feature engineering
or modeling begins.

Usage:
  C:\\AgriNexaData\\venv\\Scripts\\python.exe -I tools\\audit\\m2_audit.py --out reports\\module2
"""
import argparse
import csv
import io
import json
import os
import zipfile
from collections import Counter, defaultdict

T1_ZIP = r"C:\Users\iRaagul\Downloads\Long-Term Block-Level Oil Palm Productivity Datase.zip"
W1_RAW = r"C:\Users\iRaagul\Downloads\POWER_Point_Monthly_20120101_20241231_002d21S_113d91E_LST.csv"
PALM_AI_DIR = r"C:\Users\iRaagul\OneDrive\Documents\Airei\Palm_AI\data"
MASTER_CSV = os.path.join(PALM_AI_DIR, "Palm_AI_Master_FFB_Leaf_Soil_Weather.csv")
DRIS_CSV = os.path.join(PALM_AI_DIR, "DRIS_Nutrient_Reference_3700.csv")
DRIS_SUM_CSV = os.path.join(PALM_AI_DIR, "DRIS_Reference_Summary.csv")
WEATHER_CLEAN_CSV = os.path.join(PALM_AI_DIR, "NASA_POWER_Monthly_Weather_Clean.csv")


def _to_float(val):
    if val is None:
        return None
    s = str(val).strip()
    if s in ("", "NA", "nan", "NaN", "None", "null"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def audit_t1_zip():
    base = "Long-Term Block-Level Oil Palm Productivity Datase/"
    with zipfile.ZipFile(T1_ZIP) as z:
        def rd(name):
            return list(csv.DictReader(io.StringIO(z.read(base + name).decode("utf-8-sig"))))

        prod = rd("productivity_monthly.csv")
        leaf = rd("leaf_sampling_event.csv")
        kcd_mem = rd("kcd_block_membership.csv")
        soil = rd("soil_sampling_event.csv")
        soil_mem = rd("soil_block_membership.csv")
        blk_char = rd("block_characteristics.csv")

    blocks = sorted({r["Block_ID"] for r in prod})
    years = sorted({int(r["Year"]) for r in prod})
    status_counts = Counter(r["Plant_Status"] for r in prod)
    zero_by_status = Counter(
        r["Plant_Status"] for r in prod if (_to_float(r["Productivity_t_Ha"]) or 0.0) == 0.0
    )
    by_status = defaultdict(list)
    for r in prod:
        v = _to_float(r["Productivity_t_Ha"])
        if v is not None:
            by_status[r["Plant_Status"]].append(v)

    status_stats = {}
    for st, vals in sorted(by_status.items()):
        nz = [v for v in vals if v > 0]
        status_stats[st] = {
            "count": len(vals),
            "zero_count": sum(1 for v in vals if v == 0),
            "min": round(min(vals), 4),
            "max": round(max(vals), 4),
            "mean": round(sum(vals) / len(vals), 4),
            "nonzero_min": round(min(nz), 4) if nz else None,
        }

    splits = {"train_le_2022": Counter(), "val_2023": Counter(), "test_2024": Counter()}
    for r in prod:
        y = int(r["Year"])
        sp = "train_le_2022" if y <= 2022 else ("val_2023" if y == 2023 else "test_2024")
        splits[sp][r["Plant_Status"]] += 1

    leaf_years = Counter(r["Sampling_Year"] for r in leaf)
    soil_years = Counter(r["Sampling_Year"] for r in soil)

    soil_bs_gt100 = sum(
        1 for r in soil if (_to_float(r.get("Base_Saturation_pct")) or 0.0) > 100.0
    )
    leaf_empty = Counter(
        k for r in leaf for k, v in r.items() if str(v).strip() in ("", "NA", "nan")
    )
    soil_empty = Counter(
        k for r in soil for k, v in r.items() if str(v).strip() in ("", "NA", "nan")
    )

    kcd_blocks = {r["Block_ID"] for r in kcd_mem if "Block_ID" in r}
    soil_blocks = {r["Block_ID"] for r in soil_mem if "Block_ID" in r}

    return {
        "productivity_rows": len(prod),
        "unique_blocks": len(blocks),
        "block_range": f"{blocks[0]}..{blocks[-1]}",
        "year_range": f"{years[0]}..{years[-1]}",
        "block_characteristics_rows": len(blk_char),
        "plant_status_counts": dict(status_counts),
        "zero_productivity_by_status": dict(zero_by_status),
        "productivity_by_status": status_stats,
        "temporal_splits": {k: dict(v) for k, v in splits.items()},
        "leaf_events": len(leaf),
        "leaf_unique_blocks_via_kcd_membership": len(kcd_blocks),
        "leaf_events_by_year": dict(sorted(leaf_years.items())),
        "leaf_empty_cells": dict(leaf_empty),
        "soil_events": len(soil),
        "soil_unique_blocks_via_membership": len(soil_blocks),
        "soil_events_by_year": dict(sorted(soil_years.items())),
        "soil_base_saturation_gt_100": soil_bs_gt100,
        "soil_empty_cells": dict(soil_empty),
    }


def audit_master_csv():
    with open(MASTER_CSV, encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    if not rows:
        return {"rows": 0}
    cols = list(rows[0].keys())
    avail_flags = Counter(
        (
            r["Leaf_Data_Available"],
            r["Soil_Data_Available"],
            r["Weather_Data_Available"],
            r["DRIS_Reference_Available"],
            r["Prescription_Input_Available"],
        )
        for r in rows
    )
    empty_top = Counter(
        c for r in rows for c in cols if str(r[c]).strip() in ("", "NA", "nan")
    )
    bs_gt100 = sum(1 for r in rows if (_to_float(r.get("Base_Saturation_pct")) or 0.0) > 100.0)
    weird_meta_cols = [c for c in ("File", "Variable", "Definition", "Unit/Type") if c in cols]
    treatment_cols = [
        c for c in cols if any(w in c.lower() for w in ("fert", "dose", "treat", "kg_palm", "feedback", "npk", "urea", "mop"))
    ]
    return {
        "rows": len(rows),
        "column_count": len(cols),
        "leftover_metadata_columns_nonempty": {
            c: sum(1 for r in rows if str(r[c]).strip() != "") for c in weird_meta_cols
        },
        "availability_flag_combos": {str(k): v for k, v in avail_flags.items()},
        "rows_with_base_saturation_gt_100": bs_gt100,
        "top_10_sparse_columns": dict(empty_top.most_common(10)),
        "treatment_or_feedback_columns": treatment_cols,
    }


def audit_weather():
    with open(W1_RAW, encoding="utf-8", errors="replace") as f:
        lines = f.read().splitlines()
    hdr = lines[1:lines.index("-END HEADER-")]
    raw_rows = list(csv.DictReader(lines[lines.index("-END HEADER-") + 1:]))
    prectot_2012_jan = next(
        (r["JAN"] for r in raw_rows if r["YEAR"] == "2012" and r["PARAMETER"] == "PRECTOTCORR_SUM"),
        None,
    )
    prectot_param_desc = [h for h in hdr if "PRECTOT" in h]

    with open(WEATHER_CLEAN_CSV, encoding="utf-8-sig") as f:
        clean_rows = list(csv.DictReader(f))
    rain_vals = [_to_float(r["Rainfall_mm_day"]) for r in clean_rows if _to_float(r["Rainfall_mm_day"]) is not None]
    return {
        "w1_raw_header_prectot": prectot_param_desc,
        "w1_2012_jan_PRECTOTCORR_SUM": prectot_2012_jan,
        "clean_csv_rows": len(clean_rows),
        "clean_csv_2012_jan_Rainfall_mm_day": clean_rows[0]["Rainfall_mm_day"] if clean_rows else None,
        "clean_csv_rainfall_min_max": [min(rain_vals), max(rain_vals)],
        "unit_mismatch_detected": prectot_2012_jan == clean_rows[0]["Rainfall_mm_day"] if clean_rows else False,
    }


def audit_dris():
    with open(DRIS_CSV, encoding="utf-8-sig") as f:
        dris_rows = list(csv.DictReader(f))
    with open(DRIS_SUM_CSV, encoding="utf-8-sig") as f:
        sum_rows = list(csv.DictReader(f))
    return {
        "dris_reference_rows": len(dris_rows),
        "dris_summary_rows": len(sum_rows),
        "dris_summary_nutrients": [r["Nutrient"] for r in sum_rows],
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)

    report = {
        "t1_raw_zip": audit_t1_zip(),
        "palm_ai_master_csv": audit_master_csv(),
        "weather_w1_vs_clean": audit_weather(),
        "dris_reference": audit_dris(),
    }
    out_path = os.path.join(args.out, "m2_audit.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
