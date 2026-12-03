"""Module 2 - Causal annual yield model on real PHC Yaligimba estate data (2021-2023).

Uses strictly actual years 2021, 2022, 2023 (never uses the 2024 budget column).
Trains on 2021 -> 2022 transitions (66 cohorts) and evaluates strictly on 2022 -> 2023 (66 cohorts)
using ONLY prior-year inputs: Yield(t-1), ABW(t-1), BunchNo(t-1), Fertilizer(t-1 kg/palm),
WaterDeficit(t-1 mm), Age(t), SPH, Area(Ha).

Usage:
  C:\\AgriNexaData\\venv\\Scripts\\python.exe -m ml.feature2.train_phc
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import numpy as np

from .train_eval import eval_predictions, fit_ridge, predict_ridge

DEFAULT_YALIGIMBA_XLSX = Path(
    r"C:\Users\iRaagul\OneDrive\Documents\Airei\Plantation\Summary Production & Yield Budget 2024-Yaligimba.xlsx"
)


def read_xlsx_sheet(path: Path, sheet_idx: int = 0) -> list[list[str]]:
    with zipfile.ZipFile(path) as z:
        sst = []
        if "xl/sharedStrings.xml" in z.namelist():
            root = ET.fromstring(z.read("xl/sharedStrings.xml"))
            ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
            for si in root.findall(f"{ns}si"):
                sst.append("".join(t.text or "" for t in si.iter(f"{ns}t")))
        ws_files = sorted(n for n in z.namelist() if n.startswith("xl/worksheets/sheet") and n.endswith(".xml"))
        root = ET.fromstring(z.read(ws_files[sheet_idx]))
        ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"

        def col_idx(ref: str) -> int:
            x = 0
            for ch in "".join(c for c in ref if c.isalpha()):
                x = x * 26 + (ord(ch) - 64)
            return x - 1

        table = []
        for r in root.findall(f".//{ns}row"):
            d = {}
            for c in r.findall(f"{ns}c"):
                ci = col_idx(c.attrib["r"])
                t = c.attrib.get("t")
                v = c.find(f"{ns}v")
                if v is None:
                    continue
                d[ci] = sst[int(v.text)] if t == "s" else (v.text or "")
            if d:
                table.append([d.get(i, "") for i in range(max(d) + 1)])
        return table


def _flt(v, default=0.0) -> float:
    try:
        return float(str(v).replace(",", "").strip())
    except (TypeError, ValueError):
        return default


def load_yaligimba_cohorts(xlsx_path: Path = DEFAULT_YALIGIMBA_XLSX) -> list[dict]:
    """Parse 66 actual cohort trajectories (2021-2023) plus 2024 budget metadata."""
    rows = read_xlsx_sheet(xlsx_path, 0)
    cohorts = []
    for r in rows[3:]:
        if len(r) < 28 or r[0] != "Yaligimba":
            continue
        # Col 5 is Year After Planting as of 2024
        yop = int(_flt(r[4], 2015))
        area = _flt(r[3])
        sph = _flt(r[6], 143.0)
        estate, div = r[1].strip(), r[2].strip()
        code = f"{estate[:3].upper()}-{div[:4].upper()}-{yop}"

        years_data = {}
        for idx, yr in enumerate((2021, 2022, 2023)):
            years_data[yr] = {
                "year": yr,
                "age": yr - yop,
                "abw_kg": _flt(r[7 + idx]),
                "bunch_no": _flt(r[11 + idx]),
                "yield_t_ha": _flt(r[15 + idx]),
                "prod_t": _flt(r[19 + idx]),
                "fert_kg_palm": _flt(r[23 + idx]),
                "water_deficit_mm": _flt(r[26 + idx]),
            }
        cohorts.append({
            "code": code,
            "estate": estate,
            "division": div,
            "planting_year": yop,
            "area_ha": area,
            "sph": sph,
            "years": years_data,
            "budget_2024_yield_t_ha": _flt(r[18]) if len(r) > 18 else None,
        })
    return cohorts


def train_and_eval_phc(out_run_dir: Path, out_report_dir: Path, xlsx_path: Path = DEFAULT_YALIGIMBA_XLSX) -> dict:
    cohorts = load_yaligimba_cohorts(xlsx_path)
    feat_names = [
        "age_t", "age_sq", "area_ha", "sph",
        "prev_yield_t_ha", "prev_abw_kg", "prev_bunch_no",
        "prev_fert_kg_palm", "prev_water_deficit_mm",
        "prev_fert_x_rain_ok",
    ]

    def build_pair(src_yr: int, tgt_yr: int):
        X, y = [], []
        for c in cohorts:
            s = c["years"][src_yr]
            t = c["years"][tgt_yr]
            # Interaction: fertilizer response moderated by less severe water deficit (1 / (1 + |wd|/300))
            rain_factor = 1.0 / (1.0 + abs(s["water_deficit_mm"]) / 300.0)
            X.append([
                float(t["age"]),
                float(t["age"] ** 2) / 100.0,
                float(c["area_ha"]),
                float(c["sph"]),
                float(s["yield_t_ha"]),
                float(s["abw_kg"]),
                float(s["bunch_no"]),
                float(s["fert_kg_palm"]),
                float(s["water_deficit_mm"]),
                float(s["fert_kg_palm"]) * rain_factor,
            ])
            y.append(float(t["yield_t_ha"]))
        return np.array(X, dtype=np.float64), np.array(y, dtype=np.float64)

    X_tr, y_tr = build_pair(2021, 2022)
    X_te, y_te = build_pair(2022, 2023)

    # Persistence baseline: next year's yield == previous year's yield
    baseline_pers = eval_predictions(y_te, X_te[:, feat_names.index("prev_yield_t_ha")])
    # Mean baseline: predict training 2022 cohort mean
    baseline_mean = eval_predictions(y_te, np.full_like(y_te, float(np.mean(y_tr))))

    # Leave-one-out / 5-fold CV inside 2021->2022 train split to choose Ridge alpha (zero test leakage!)
    best_alpha, best_cv_mae = 10.0, float("inf")
    n = len(X_tr)
    for alpha in (1.0, 5.0, 10.0, 25.0, 50.0, 100.0):
        errs = []
        for i in range(n):
            mask = np.ones(n, dtype=bool)
            mask[i] = False
            w, b, mu, sd = fit_ridge(X_tr[mask], y_tr[mask], alpha)
            p = predict_ridge(X_tr[i:i + 1], w, b, mu, sd)[0]
            errs.append(abs(float(p - y_tr[i])))
        cv_mae = sum(errs) / len(errs)
        if cv_mae < best_cv_mae:
            best_cv_mae = cv_mae
            best_alpha = alpha

    w, b, mu, sd = fit_ridge(X_tr, y_tr, best_alpha)
    test_metrics = eval_predictions(y_te, predict_ridge(X_te, w, b, mu, sd))

    out_run_dir.mkdir(parents=True, exist_ok=True)
    out_report_dir.mkdir(parents=True, exist_ok=True)

    art = {
        "feature_names": feat_names,
        "mean": mu.tolist(),
        "std": sd.tolist(),
        "weights": w.tolist(),
        "bias": float(b),
        "alpha": float(best_alpha),
    }
    art_path = out_run_dir / "ridge_annual_model.json"
    art_path.write_text(json.dumps(art, indent=2), encoding="utf-8")

    drivers = sorted(
        [{"feature": f, "coef": round(float(c), 4)} for f, c in zip(feat_names, w)],
        key=lambda d: abs(d["coef"]),
        reverse=True,
    )

    summary = {
        "cohorts": len(cohorts),
        "split": "train=2021->2022 (66 cohorts, LOO-CV alpha), test=2022->2023 (66 cohorts)",
        "selected_alpha": best_alpha,
        "train_loocv_mae": round(best_cv_mae, 4),
        "baselines_test_2023": {
            "persistence_prev_year": baseline_pers,
            "train_mean": baseline_mean,
        },
        "ridge_test_2023": test_metrics,
        "standardized_drivers": drivers,
        "artifact_sha256": hashlib.sha256(art_path.read_bytes()).hexdigest(),
    }
    (out_run_dir / "phc_eval_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    (out_report_dir / "phc_eval_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-dir", default=r"C:\AgriNexaData\runs\feature2\phc_annual_v1")
    ap.add_argument("--report-dir", default="reports/module2")
    args = ap.parse_args()
    print(json.dumps(train_and_eval_phc(Path(args.run_dir), Path(args.report_dir)), indent=2))


if __name__ == "__main__":
    main()
