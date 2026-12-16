# Oil Palm Plantation Top-to-Bottom Guide & AgriNexa Mapping

A practical field-to-platform reference linking core oil palm agronomy directly to **AgriNexa** modules (`M1` Field Vision, `M2` Field Conditions, `M3` Block Solutions, `M4` Inspection & Field Record, and `Yield Prediction`).

---

## 1. Oil Palm Lifecycle & Planting Geometry

| Stage | Age | Field Focus | AgriNexa Link |
|---|---|---|---|
| **Pre-Nursery & Main Nursery** | `0–12 months` | Seedling selection in polybags; cull off-types | Pre-field planting cohort |
| **Immature Phase** | `Years 1–3` | Root & trunk establishment; *ablation* (removing early inflorescences) | `planting_year` tracked per block |
| **Young Mature** | `Years 3–6` | Harvesting begins (`~8–15 t FFB/Ha/yr`); canopy closes | `M2` age-peer benchmarking |
| **Prime Mature** | `Years 7–15` | Peak FFB yield (`20–30+ t/Ha/yr` under good management) | `M2` peak curve comparison |
| **Old / Tall Palms** | `Years 16–25+` | Harvesting height increases; yield gradually tapers before replanting | `plant_age_years` used across `M2` / `M3` / `Yield` |

* **Standard Density:** Triangular spacing (~9 m spacing, roughly `136–148` palms/Ha) maximizes light interception.

---

## 2. Palm Anatomy (Top to Bottom)

* **Spear Leaf (`Frond #0`):** Unopened upright central shoot at the apex.
* **Frond #17:** Global industry standard leaf in the middle canopy sampled for **Leaf Nutrient Lab Analysis** (`M2` DRIS).
* **Frond Axils:** Each frond axil produces at most one inflorescence bud (male, female, or aborted).
* **Palm Circle (`~2 m` radius):** Weeded area around the trunk base where fertilisers (`Urea, CIRP, MOP, Kieserite, Borate, GML`) are broadcast and fallen loose fruits are collected.
* **Inter-Rows & Frond Heaps:** Pruned fronds and **EFB (Empty Fruit Bunches)** stacked between palm rows to retain moisture and organic matter.

---

## 3. Flowering, Pollination & Biological Yield Lag

Oil palm yield is governed by a multi-stage biological timeline:

1. **Sex Differentiation (`~20–24 months before harvest`):**
   * Moisture or nutrient stress today shifts differentiating buds toward **male** inflorescences ~15–18 months later, lowering future bunch numbers.
2. **Anthesis — Flower Opening (`~5–6 months before harvest`):**
   * **Male inflorescence:** Finger-like spikelets shedding pollen for `3–5 days` (aniseed scent attracts pollinators), then drying into `male_dead`.
   * **Female inflorescence:** Dense spiky cluster receptive for only `~36–48 hours`.
3. **Pollination (`Elaeidobius kamerunicus` weevil + wind):**
   * Weevils transfer viable pollen from live male inflorescences to receptive female inflorescences.
   * **Target female sex ratio:** `65–85%` female; **> 85% female** indicates pollen shortage (`low_male_ratio`), **< 60% female** signals moisture/stress shift (`low_female_ratio`).
4. **Fruit Set to Harvest (`~5–6 months post-pollination`):**
   * Incomplete pollination (`< 65%` fruit set) or heavy rain washing out pollen (`wet_stress`) produces smaller/unfilled bunches directly lowering Fresh Fruit Bunch (FFB) yield `5–6 months` later.
   * **AgriNexa M1 -> M3 -> Yield Link:** Stage-1 (`frcnn_mbv3_v5`) detects inflorescences and Stage-2 (`sex_classifier_v2`) classifies `female` / `male` / `male_dead` / `other`. Deficits trigger **Assisted Pollination (pollen + talc spray, 2–4 rounds)** in `M3` and quantify pollination loss in `Yield Prediction`.

---

## 4. Nutrition, Soil, Weather & Field Operations

* **Key Nutrients (Leaf Frond #17 DRIS & Soil):**
  * **Nitrogen (`N`, Urea 46%):** Canopy growth, chlorophyll, frond production.
  * **Phosphorus (`P`, Rock Phosphate / CIRP):** Root growth and flowering energy.
  * **Potassium (`K`, MOP 60% K₂O):** Crucial for bunch weight, oil synthesis, and drought tolerance.
  * **Magnesium (`Mg`, Kieserite 27% MgO):** Photosynthesis and preventing orange frond symptoms.
  * **Boron (`B`, Borate):** Flower/pollen viability, fruit set, and preventing hook-leaf.
  * **Soil pH (`< 4.5` acidic):** Locks up nutrients; corrected with **GML / agricultural lime** (not mixed directly with urea).
* **Beaufils DRIS (`NBI`):** Nutrient Balance Index measures overall imbalance across nutrients (`NBI >= 60` flags marked imbalance in `M2` / `M3`).
* **Water Stress:** `< 100 mm/month` 3-month mean rainfall triggers `M3` moisture conservation (EFB mulching, silt pits, potassium upkeep); `> 350 mm/month` with high humidity (`>= 85%`) raises fungal/bunch-rot & pollen wash-out risk (`wet_stress`).
* **Field Rounds & Crop Health:**
  * **Harvesting round:** Standard `10–14 days` interval; collect all loose fruits for peak oil recovery.
  * **Major Pests & Diseases:** *Ganoderma* basal stem rot, bagworm / nettle caterpillar (defoliation), rhinoceros beetle, and rat damage -> logged via `M4` Field Reports & Inspections.

---

## 5. Key Estate Metrics (KPIs)

* **FFB (`t/Ha/mo` & `t/Ha/yr`):** Fresh Fruit Bunches harvested per hectare — primary field output tracked in `M2` and `Yield Prediction`.
* **Yield = Bunch Count × Average Bunch Weight (ABW):** Pollination controls fruit set & bunch weight; female flower share and stress drive bunch count.
* **OER (`%`):** Oil Extraction Rate (`~18–22%` crude palm oil extracted per ton of FFB at the mill).

---

## 6. Module Cross-Reference in AgriNexa

| Plantation Question | AgriNexa Module |
|---|---|
| *Are there enough male & female flowers, and is pollination working?* | **M1 · Field Vision** (`Captures`, `Block Map`, `Field Census`) |
| *How are block yields, leaf nutrients (DRIS), soil pH, and rainfall trending?* | **M2 · Field Conditions & Nutrition** |
| *Given M1 + M2 issues, what yield will each block produce vs after treatment?* | **Yield Prediction** (`/yield` — Ridge ML + M1/M2 losses + simulator) |
| *Which blocks are High/Medium/Low risk and which team does what?* | **M3 · Block Solutions** (+ **Ask Agronomist**) |
| *Did the field team execute and verify the treatment?* | **M4 · Inspection & Field Record** (closes verified feedback to `M2`) |
