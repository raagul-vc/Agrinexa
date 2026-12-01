"""AgriNexa Phase 1 - read-only checks of non-D1 sources for Feature 1 relevance.

1. Class lists of the other image datasets (do any contain flower / inflorescence / pollinator classes?).
2. T1 block productivity tables (original zip): completeness, duplicates, consistency.
3. W1 NASA POWER monthly file: coverage and missing-value markers.

Usage: python -I tools/audit/context_audit.py --out reports/phase1
"""
import argparse, csv, io, json, os, zipfile, glob
from collections import Counter

RAW = "C:/PalmVisionData/raw"
DL = "C:/Users/iRaagul/Downloads"
T1_ZIP = DL + "/Long-Term Block-Level Oil Palm Productivity Datase.zip"
W1 = DL + "/POWER_Point_Monthly_20120101_20241231_002d21S_113d91E_LST.csv"
KEYWORDS = ("flower", "inflor", "pollin", "anthes", "male", "female", "weevil", "spikelet", "bunga")


def coco_classes(pattern):
    out = Counter()
    for p in glob.glob(pattern, recursive=True):
        d = json.load(open(p, encoding="utf-8"))
        names = {c["id"]: c["name"] for c in d["categories"]}
        out.update(names[a["category_id"]] for a in d["annotations"])
    return dict(out)


def image_classes():
    res = {}
    res["D2a_ganoderma_v1"] = coco_classes(RAW + "/ganoderma_roboflow/**/_annotations.coco.json")
    res["D2b_ganoderma_v2"] = coco_classes(RAW + "/ganoderma_uav/**/instances_all.json") or "instances_all.json not found"
    t = Counter()
    for p in glob.glob(RAW + "/oilpalm_tree_detection/**/_annotations.csv", recursive=True):
        t.update(r["class"] for r in csv.DictReader(open(p, encoding="utf-8")))
    res["D5_peru_anomaly"] = dict(t)
    res["D4_tenera_folders"] = dict(Counter(os.path.basename(os.path.dirname(p)) for p in
                                            glob.glob(RAW + "/outdoor_tenera_ffb/**/*.jpg", recursive=True)))
    z = zipfile.ZipFile(DL + "/uav_palm_data-20261014T040108Z-1-001.zip")
    d = json.loads(z.read("uav_palm_data/annotations/instances_train2017.json"))
    res["D6_mopad_like_train"] = sorted(c["name"] for c in d["categories"])
    hits = {k: [c for c in (v if isinstance(v, (list, dict)) else []) if any(w in c.lower() for w in KEYWORDS)]
            for k, v in res.items()}
    return res, hits


def t1_audit():
    z = zipfile.ZipFile(T1_ZIP); base = "Long-Term Block-Level Oil Palm Productivity Datase/"
    rd = lambda n: list(csv.DictReader(io.StringIO(z.read(base + n).decode("utf-8-sig"))))
    p = rd("productivity_monthly.csv")
    keys = Counter((r["Block_ID"], r["Year"], r["Month_Number"]) for r in p)
    blocks = sorted({r["Block_ID"] for r in p}); years = sorted({r["Year"] for r in p})
    empty = Counter(k for r in p for k, v in r.items() if v in ("", "NA", "nan", None))
    bad_ratio, zero_prod, neg = 0, 0, 0
    for r in p:
        try:
            pt, ft, ar = float(r["Productivity_t_Ha"]), float(r["FFB_Production_t"]), float(r["Area_Ha"])
        except ValueError:
            continue
        zero_prod += pt == 0; neg += pt < 0
        if ar > 0 and abs(ft / ar - pt) > 0.01 + 0.01 * pt:
            bad_ratio += 1
    leaf, soil = rd("leaf_sampling_event.csv"), rd("soil_sampling_event.csv")
    return {"productivity_rows": len(p), "blocks": len(blocks), "years": f"{years[0]}-{years[-1]}",
            "expected_rows_42x156": len(blocks) * 12 * len(years), "duplicate_block_month_keys": sum(1 for v in keys.values() if v > 1),
            "empty_cells_by_column": dict(empty), "zero_productivity_rows": zero_prod, "negative_rows": neg,
            "rows_where_FFB_t_div_area_ne_productivity": bad_ratio,
            "plant_status": dict(Counter(r["Plant_Status"] for r in p)), "seed_type": dict(Counter(r["Seed_Type"] for r in p)),
            "leaf_events": len(leaf), "leaf_years": dict(Counter(r["Sampling_Year"] for r in leaf)),
            "soil_events": len(soil), "soil_years": dict(Counter(r["Sampling_Year"] for r in soil)),
            "fruit_set_or_pollination_columns": [c for c in p[0] if any(w in c.lower() for w in ("set", "pollin", "flower", "bunch_weight", "bunch_count"))]}


def w1_audit():
    lines = open(W1, encoding="utf-8", errors="replace").read().splitlines()
    i = lines.index("-END HEADER-")
    rows = list(csv.DictReader(lines[i + 1:]))
    months = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]
    miss = Counter(r["PARAMETER"] for r in rows for m in months if r[m].strip() in ("-999", "-999.0", ""))
    return {"header": lines[1:i], "parameters": dict(Counter(r["PARAMETER"] for r in rows)),
            "years": f'{min(r["YEAR"] for r in rows)}-{max(r["YEAR"] for r in rows)}', "missing_month_values": dict(miss)}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--out", required=True); a = ap.parse_args(); os.makedirs(a.out, exist_ok=True)
    cls, hits = image_classes()
    rep = {"image_dataset_classes": cls, "flower_or_pollination_class_hits": hits, "T1_productivity": t1_audit(), "W1_nasa_power": w1_audit()}
    json.dump(rep, open(os.path.join(a.out, "context_audit.json"), "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    print(json.dumps(rep, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
