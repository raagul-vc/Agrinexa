# Module 2 (Self-Learning Intelligence) — Phase 1 Data & Leakage Audit

Source audit script: [`tools/audit/m2_audit.py`](file:///c:/Users/iRaagul/OneDrive/Documents/Airei/Phase%203%20features/tools/audit/m2_audit.py)  
Raw JSON output: [`reports/module2/m2_audit.json`](file:///c:/Users/iRaagul/OneDrive/Documents/Airei/Phase%203%20features/reports/module2/m2_audit.json)

## 1. Existing Datasets Already on Disk (No New Download Needed for Steps 1–2)

| Dataset | Location | Coverage & Size | Role in Module 2 |
| --- | --- | --- | --- |
| **T1 Block Productivity + Leaf + Soil** | `C:\Users\iRaagul\Downloads\Long-Term Block-Level Oil Palm Productivity Datase.zip` | `6,552` block-months (`42` blocks `B001..B042`, `2012..2024`), `256` leaf events (`2015..2022`), `23` soil events (`2017`, `2020`) | Core historical yield, age/stage peer curves, leaf nutrient diagnostics |
| **W1 NASA POWER Weather** | `POWER_Point_Monthly_20120101_20241231_002d21S_113d91E_LST.csv` & `Palm_AI/data/NASA_POWER_Monthly_Weather_Clean.csv` | `156` months (`2012..2024`), 5 parameters (`Solar_Radiation`, `Rainfall`, `RH`, `Temp`, `Wind`) | Regional lagged climate context for yield forecasting |
| **DRIS Reference** | `Palm_AI/data/DRIS_Nutrient_Reference_3700.csv` & `DRIS_Reference_Summary.csv` | `3,700` rows, `5` nutrients (`N`, `P`, `K`, `Ca`, `Mg`) | DRIS nutrient ratio norms (`Standart N_P`, `NK`, etc.) and imbalance indices |

## 2. Key Audit Findings & Leakage Guards

1. **Use raw T1 normalized tables over `Palm_AI_Master_FFB_Leaf_Soil_Weather.csv`:**
   - The derived master CSV (`6,552` rows, `63` columns) broadcasts `256` annual leaf events across `3,516` monthly rows (`3,420 + 96`) and `23` soil events across `96` monthly rows, creating correlated pseudo-replicates if modeled naively, and leaves `10+` completely empty columns (`File`, `Variable`, `Definition`, `Unit/Type`, `KCD_Event_ID`, etc.).
2. **Immature (`TBM`) vs Mature (`TM`) split must be explicit:**
   - `TBM`: `1,800` rows — `100%` are `0.0` t/Ha (`2012..2022` only).
   - Mature (`TM-1`, `TM-2`, `TM-3`, `TM-Utama`, `TM-Tua`): `4,752` rows — `0` zero-yield rows (`0.197` to `4.030` t/Ha monthly).
3. **Soil data coverage & anomalies:**
   - Only `7` of `42` blocks have soil lab events (`23` events total, in `2017` and `2020`), and `2` events (`24` rows in the master CSV) have `Base_Saturation_pct > 100`. Soil features should NOT be imputed for the remaining `35` blocks.
4. **Leaf sampling gap in 2023–2024:**
   - Leaf lab events exist only in `2015..2022` (`B_ppm` empty in `152` of `256` events). Any `2023` validation or `2024` test evaluation can only use prior-year (`<= year-1`) leaf status / last-known values with an explicit staleness feature (`years_since_leaf_sample`).
5. **Weather spatial & unit note:**
   - All `42` blocks share a single NASA POWER grid coordinate (`-2.207, 113.913`), so weather captures temporal/seasonal variation across years, not inter-block differences.
   - NASA POWER's `PRECTOTCORR_SUM` is labeled `(mm/day)` in the header, while values range from `7.79` to `573.37` (monthly total `mm/month`).
6. **Temporal Train / Val / Test Split (Mature blocks only):**
   - **Train (`<= 2022`)**: `3,744` mature rows (`TM-1/2/3/Utama/Tua`) + `1,800` `TBM`
   - **Validation (`2023`)**: `504` mature rows (`132` `TM-Tua`, `372` `TM-Utama`)
   - **Test (`2024`)**: `504` mature rows (`132` `TM-Tua`, `372` `TM-Utama`)

## 3. Gaps for True Closed-Loop Self-Learning (To Capture Live in AgriNexa)

- `treatment_or_feedback_columns = []` — no actual **fertiliser / biological treatment application logs** (`product`, `kg/palm`, `date`, `block`) and no **verified field outcome feedback** exist in the current datasets.
- Module 2 should train/serve historical **Block Yield Analytics, Peer Benchmarking & Leaf DRIS Diagnostics** from `T1 + W1 + DRIS` now, and add live **Treatment Log + Verified Field Feedback** tables/UI in AgriNexa so future model updates learn from real estate actions without fabricating treatment rows.

## 4. PHC Commercial Plantation Datasets Audited (2026-12-03)

Source audit script: [`tools/audit/m2_phc_audit.py`](file:///c:/Users/iRaagul/OneDrive/Documents/Airei/Phase%203%20features/tools/audit/m2_phc_audit.py) (`reports/module2/m2_phc_audit.json`)

- **Accepted Real Commercial Exports:**
  1. **PHC Yaligimba (`Summary Production & Yield Budget 2024-Yaligimba.xlsx`):** `66` plantation cohorts (`2021..2023` actuals; `2024` column excluded because it is yield budget) with `Yield (t/ha)`, `ABW (kg)`, `Bunch Number/Palm`, `Fertilizer (kg/palm)`, and `Water Deficit (mm)`. Leak-free Ridge model ([`train_phc.py`](file:///c:/Users/iRaagul/OneDrive/Documents/Airei/Phase%203%20features/ml/feature2/train_phc.py)) evaluated on unseen `2022 -> 2023` reached **MAE `2.6214` t/Ha/yr** / **R² `0.6546`** (beats persistence MAE `2.7461` / R² `0.5953`).
  2. **PHC Lokutu (`Fertilizer Application by Block - LOKUTU.xlsx`, `LeafAnalysis - LOKUTU.xlsx`, `SoilAnalysis - LOKUTU.xlsx`):** `939` non-empty OMP fertilizer rows (`2,942.18 tonnes` across `247` blocks, `2020..2023` — `KISERITE`, `BORATE`, `MOP`, `DAP`, `UREE`, `TSP`), `40` IITA Leaf Frond #17 samples, and `65` IITA Soil analyses (`17` blocks overlap across all 3 tables).
- **Rejected Synthetic / Toy CSVs (Never Used):**
  - `Yield_50rows.csv` (`2,871` rows), `Tenera_Csv.csv` (`1,472` rows — `Trees/Ha × integer` deterministic formula), `Fertilizer Application.csv` (`841` rows — template placeholder `'2012H'`), and `Nutrients Deficiency CSV.csv` (`2,200` rows — random values lacking provenance).
