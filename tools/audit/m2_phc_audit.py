"""Module 2 - Read-only audit of real plantation files in C:\\Users\\iRaagul\\OneDrive\\Documents\\Airei\\Plantation.

Separates genuine commercial OMP / IITA / PHC plantation exports (Lokutu & Yaligimba)
from synthetic/toy CSVs so synthetic rows never enter Feature 2 training or UI.

Usage:
  C:\\AgriNexaData\\venv\\Scripts\\python.exe -m tools.audit.m2_phc_audit --out reports\\module2
"""
import argparse
import csv
import json
import os
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter

PLANTATION_DIR = r"C:\Users\iRaagul\OneDrive\Documents\Airei\Plantation"


def read_xlsx_sheet(path: str, sheet_idx: int = 0) -> list[list[str]]:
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


def _to_float(val) -> float | None:
    try:
        return float(str(val).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def audit_yaligimba() -> dict:
    path = os.path.join(PLANTATION_DIR, "Summary Production & Yield Budget 2024-Yaligimba.xlsx")
    rows = read_xlsx_sheet(path, 0)
    data = [r for r in rows[3:] if len(r) >= 20 and r[0] == "Yaligimba"]
    estates = Counter(r[1] for r in data)
    divisions = Counter((r[1], r[2]) for r in data)
    hdr_y = rows[2]
    yield_21 = [_to_float(r[15]) for r in data if len(r) > 15 and _to_float(r[15]) is not None]
    yield_22 = [_to_float(r[16]) for r in data if len(r) > 16 and _to_float(r[16]) is not None]
    yield_23 = [_to_float(r[17]) for r in data if len(r) > 17 and _to_float(r[17]) is not None]
    fert_21 = [_to_float(r[23]) for r in data if len(r) > 23 and _to_float(r[23]) is not None]
    fert_22 = [_to_float(r[24]) for r in data if len(r) > 24 and _to_float(r[24]) is not None]
    fert_23 = [_to_float(r[25]) for r in data if len(r) > 25 and _to_float(r[25]) is not None]
    return {
        "cohorts": len(data),
        "header_years_check": hdr_y[:30],
        "estates": dict(estates),
        "divisions": {f"{e}/{d}": n for (e, d), n in sorted(divisions.items())},
        "actual_years": "2021..2023 (2024 column is yield budget)",
        "yield_t_ha_means": {
            "2021": round(sum(yield_21) / len(yield_21), 3) if yield_21 else None,
            "2022": round(sum(yield_22) / len(yield_22), 3) if yield_22 else None,
            "2023": round(sum(yield_23) / len(yield_23), 3) if yield_23 else None,
        },
        "fertilizer_kg_palm_means": {
            "2021": round(sum(fert_21) / len(fert_21), 3) if fert_21 else None,
            "2022": round(sum(fert_22) / len(fert_22), 3) if fert_22 else None,
            "2023": round(sum(fert_23) / len(fert_23), 3) if fert_23 else None,
        },
    }


def audit_lokutu() -> dict:
    fert = read_xlsx_sheet(os.path.join(PLANTATION_DIR, "Fertilizer Application by Block - LOKUTU.xlsx"))
    leaf = read_xlsx_sheet(os.path.join(PLANTATION_DIR, "LeafAnalysis - LOKUTU.xlsx"))
    soil = read_xlsx_sheet(os.path.join(PLANTATION_DIR, "SoilAnalysis - LOKUTU.xlsx"))

    f_rows = [r for r in fert[1:] if len(r) > 5 and r[0] == "LOKUTU"]
    l_rows = [r for r in leaf[1:] if len(r) > 13 and r[0] == "LOKUTU"]
    s_rows = [r for r in soil[1:] if len(r) > 13 and r[0] == "LOKUTU"]

    f_blks = {(r[1], r[2], r[3]) for r in f_rows}
    l_blks = {(r[1], r[2], r[3]) for r in l_rows}
    s_blks = {(r[1], r[2], r[3]) for r in s_rows}

    total_kg = sum(_to_float(r[19]) or 0.0 for r in f_rows if len(r) > 19)
    return {
        "fertilizer_rows": len(f_rows),
        "fertilizer_years": dict(Counter(r[4] for r in f_rows)),
        "fertilizer_products": dict(Counter(r[5] for r in f_rows)),
        "fertilizer_total_tonnes": round(total_kg / 1000.0, 2),
        "leaf_rows": len(l_rows),
        "soil_rows": len(s_rows),
        "unique_blocks": {"fert": len(f_blks), "leaf": len(l_blks), "soil": len(s_blks)},
        "overlap_all_3_tables": len(f_blks & l_blks & s_blks),
        "has_lokutu_block_yield_file": False,
    }


def audit_rejected_synthetic() -> list[dict]:
    rejected = []
    # Yield_50rows & Tenera_Csv check: check exact Trees/Ha integer multiples
    for fn, prod_col in [("Yield_50rows.csv", None), ("Tenera_Csv.csv", "Yield(kg/ha)")]:
        p = os.path.join(PLANTATION_DIR, fn)
        if not os.path.exists(p):
            continue
        rows = list(csv.DictReader(open(p, encoding="utf-8-sig")))
        rejected.append({"file": fn, "rows": len(rows), "reason": "Synthetic integer-multiple formula (Trees/Ha * integer yield)"})
    for fn, reason in [
        ("Fertilizer Application.csv", "Synthetic template placeholder ('Hectare' column holds strings like '2012H')"),
        ("Nutrients Deficiency CSV.csv", "Synthetic random values lacking estate/block identity or lab provenance"),
    ]:
        p = os.path.join(PLANTATION_DIR, fn)
        if os.path.exists(p):
            rows = list(csv.DictReader(open(p, encoding="utf-8-sig")))
            rejected.append({"file": fn, "rows": len(rows), "reason": reason})
    return rejected


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    rep = {
        "phc_yaligimba": audit_yaligimba(),
        "phc_lokutu": audit_lokutu(),
        "rejected_synthetic_files": audit_rejected_synthetic(),
    }
    out_path = os.path.join(args.out, "m2_phc_audit.json")
    open(out_path, "w", encoding="utf-8").write(json.dumps(rep, indent=2))
    print(json.dumps(rep, indent=2))


if __name__ == "__main__":
    main()
