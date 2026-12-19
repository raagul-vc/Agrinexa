# Oil Palm Plantation Top-to-Bottom Guide & AgriNexa Mapping

A practical field-to-platform reference linking core oil palm agronomy directly to **AgriNexa** modules (`M1` Field Vision, `M2` Field Conditions, `M3` Block Solutions, `M4` Inspection & Field Record, and `Yield Prediction`).

---

## 1. Genetics, Land Prep, Nursery & Lifecycle

### Commercial Seed Genetics (`Tenera DxP`)
* **Dura:** Thick shell, thin oil flesh (~16% OER).
* **Pisifera:** Shell-less and usually female-sterile; used as the pollen parent.
* **Tenera (`Dura × Pisifera` hybrid):** Thin shell + thick oil-rich mesocarp (~20–25% OER). Estates always plant certified DxP Tenera seedlings (open-pollinated seeds from Tenera trees segregate back into 25% Dura and 25% sterile Pisifera).

### Field Engineering & Two-Stage Nursery
* **Drainage & Terracing:** Flat lowlands require *field -> collection -> main* drains to avoid root anoxia; slopes (> 6°) use contour terraces and **silt pits** to trap runoff.
* **Legume Cover Crops (*Mucuna bracteata*, *Pueraria*):** Established early to fix atmospheric nitrogen, suppress weeds, cool topsoil, and prevent erosion.
* **Two-Stage Nursery (`12–14 months`):** Pre-nursery under 50% shade (`0–3 mo`, ~10% culling) followed by main nursery in polybags (`4–12 mo`, ~10–15% culling of weak/abnormal plants).
* **Equilateral Triangle Spacing (`9m × 9m × 9m`):** Gives `~136–148` palms/Ha (`~143` standard) for maximum crown sunlight without overlap.
* **Ablation / Castration (`Months 14–22`):** Early tiny inflorescences are removed so immature palms invest energy into a thick trunk base and strong root system.

| Stage | Age | Typical Yield (`t FFB/Ha/yr`) | Field Focus | AgriNexa Link |
|---|---|---|---|---|
| **Pre-Nursery & Main Nursery** | `0–12 months` | `0` | Polybag selection & strict culling | Pre-field planting cohort |
| **Immature Phase** | `Years 1–3` | `0` | Cover crop, root/trunk growth, ablation | `planting_year` tracked per block |
| **Young Mature** | `Years 3–6` | `8–18` | Early chisel harvest (`4–10 kg` bunches); canopy closes | `M2` age-peer benchmarking |
| **Prime Mature** | `Years 7–15` | **`22–32`** | Peak FFB (`15–25 kg` bunches); sickle harvesting | `M2` peak curve comparison |
| **Old / Tall Palms** | `Years 16–25+` | `14–20` | `10–15 m` trunks raise harvesting cost; plan zero-burn replanting (~25 yrs) | `plant_age_years` used across `M2` / `M3` / `Yield` |

---

## 2. Palm Anatomy (Top to Bottom)

* **Single Growing Point (*Apical Meristem*):** Only one terminal bud inside the crown — if damaged by pests or rot, the palm dies (no side-branch recovery).
* **Spear Leaf (`Frond #0`):** Unopened upright central shoot at the apex.
* **Fibonacci 1/8th Frond Spiral (`~20–24` fronds/yr):** Fronds follow an 8-spiral arrangement (`#1 -> #9 -> #17 -> #25 -> #33`).
* **Frond #17:** Global mid-canopy standard sampled for **Leaf Nutrient Lab Analysis** (`M2` DRIS); `#1` is too young/mobile-skewed and `#33+` is senescing (`Frond #9` is used on young `< 3 yr` palms).
* **Canopy Retention (`40–48` fronds):** Over-pruning below ~36 fronds reduces photosynthesis and lowers bunch weight.
* **Frond Axils:** Each frond axil produces at most one inflorescence bud (male, female, or aborted).
* **Palm Circle (`~2 m` radius) & Root Zone:** `90%` of feeder roots sit in the top `0–60 cm`; the palm circle is weeded for fertiliser application (`Urea, CIRP, MOP, Kieserite, Borate, GML`) and loose-fruit collection.
* **Inter-Rows & Frond Heaps:** Pruned fronds and **EFB (Empty Fruit Bunches)** stacked in alternating inter-rows to retain moisture and build topsoil carbon.

---

## 3. Climate Needs, 30-Month Clock & Natural Pollination

### Ideal Climate & Soil Requirements
* **Region & Temperature:** Equatorial/tropical (`~10°N–10°S`), optimal `24–32°C` (growth & fruit set drop sharply below `15°C`).
* **Sunlight & Water:** `5+ hours/day` sunshine (`~2,000 hrs/yr`); `1,800–2,500 mm/yr` evenly distributed rainfall (`~150–200 mm/mo`). One mature palm transpires **`~150–250 litres/day`**.
* **Soil:** Deep (`> 1 m`), well-drained clay-loam or volcanic soil at **pH `4.5–6.0`** (peat soils support cultivation with drainage, but risk leaning and Cu/Zn/B deficiencies).

### 30-Month Biological Yield Clock
1. **Bud Initiation (`~24–30 months before harvest`):** Floral primordium forms in each frond axil.
2. **Sex Differentiation (`~18–24 months before harvest`):** Healthy, well-watered palms favor **female** buds; moisture stress, defoliation, or heavy shade shifts buds toward **male** inflorescences, dropping fruit yield `1.5–2` years later.
3. **Inflorescence Abortion (`~9–11 months before harvest`):** Severe drought or over-bearing aborts young unborn inflorescences inside the crown before emergence.
4. **Anthesis — Flower Opening (`~5–6 months before harvest`):**
   * **Male inflorescence:** `100–200` cylindrical spikelets producing `~25–50 g` yellow pollen + aniseed scent for `3–5 days`, then drying into `male_dead`.
   * **Female inflorescence:** Compact spiny cluster with `1,000–3,000` florets, receptive for only **`~36–48 hours`**.
5. **Natural Weevil Pollination (`Elaeidobius kamerunicus`):**
   * Introduced in 1981 (raising natural fruit set from `< 45%` to `75–85%`), weevils breed inside spent male spikelets and carry pollen attracted by the shared aniseed scent on male and receptive female flowers.
   * Natural pollination still falters in young (`3–4 yr`) blocks with few males, heavy monsoon rain (pollen wash-out / low flight), extreme female bias (`> 85% female` -> `low_male_ratio`), or pesticide drift.
   * **Target female sex ratio:** `65–85%` female; **< 60% female** signals moisture/stress shift (`low_female_ratio`).
6. **Fruit Set to Ripeness (`~5–6 months post-pollination`):**
   * Fruitlets turn from dark purple-black to bright orange-red as mesocarp oil peaks, and upper loose fruits begin detaching (field signal for harvest). Incomplete pollination (`< 65%` fruit set) lowers bunch weight directly `5–6 months` later.
   * **AgriNexa M1 -> M3 -> Yield Link:** Stage-1 (`frcnn_mbv3_v5`) detects inflorescences and Stage-2 (`sex_classifier_v2`) classifies `female` / `male` / `male_dead` / `other`. Deficits trigger **Assisted Pollination (pollen + talc spray, 2–4 rounds)** in `M3` and quantify pollination loss in `Yield Prediction`.

---

## 4. Soil Science, Nutrition (DRIS), Water & Crop Protection

### Mineral vs Peat Soils
* **Mineral Soils (Alluvial / Clay-Loam):** Strong trunk anchorage and good moisture/nutrient retention. High tropical rainfall leaches Calcium/Magnesium, lowering **soil pH (`< 4.5`)** and locking up Phosphorus — corrected with **GML (Ground Magnesium Limestone)** broadcast in the palm circle *(never mixed directly with Urea, which volatilizes ammonia)*.
* **Peat Soils (Organic Swamps):** Very acidic (`pH 3.0–4.0`); require strict water-table control (`40–60 cm` depth) and mechanical compaction before planting to reduce palm leaning and micronutrient lockups (`Cu`, `Zn`, `B`).

### Five Core Nutrients & Visual Deficiency Signs (`~50–60%` of Estate Cost)
* **Nitrogen (`N`, Urea 46%):** Canopy growth & chlorophyll. *Sign:* Uniform pale-green to yellow older/mid fronds. Apply on moist soil (avoid midday heat or heavy rain washout).
* **Phosphorus (`P`, Rock Phosphate / CIRP):** Root branching & floral energy. *Sign:* Purple-tinted stunted fronds. Apply near the frond-heap edge where feeder roots concentrate.
* **Potassium (`K`, MOP 60% K₂O):** Primary driver of **bunch weight, oil synthesis, and drought tolerance**. *Sign:* Confluent orange spotting turning brown on older fronds.
* **Magnesium (`Mg`, Kieserite 27% MgO):** Core of chlorophyll. *Sign:* Bright orange yellowing strictly on the **sun-exposed top surface** of older leaflets while shaded portions stay green.
* **Boron (`B`, Borate, `~50–150 g/palm/yr`):** Essential for pollen viability and young leaf formation. *Sign:* Hook-leaf, crinkled, or little-leaf malformation near the spear.

### Beaufils DRIS (`NBI`), Moisture & Selective Weeding
* **Ion Antagonism & DRIS:** Excess Potassium (`K`) suppresses Magnesium (`Mg`) uptake; **Beaufils DRIS** evaluates pairwise ratios (`N/K`, `K/Mg`, `N/P`) on `Frond #17` into the **Nutrient Balance Index (`NBI`)** (`NBI >= 60` flags marked imbalance in `M2` / `M3`).
* **Water Stress:** `< 100 mm/month` 3-month mean rainfall triggers `M3` moisture conservation (**EFB mulching** at `30–40 t/Ha`, silt pits, potassium upkeep); `> 350 mm/month` with high humidity (`>= 85%`) raises fungal/bunch-rot & pollen wash-out risk (`wet_stress`).
* **Selective Weeding:** Keep the **2 m palm circle** and harvesting paths clean so fertilisers feed palm roots and fallen loose fruits are recovered; preserve soft ferns (*Nephrolepis*) and legumes in inter-rows to suppress aggressive *Lalang* grass and shelter beneficial insects.

### Major Pests & Diseases (`M4` Field Reports & Inspections)
* **Ganoderma Basal Stem Rot (*BSM*):** Soil-borne fungus rotting the trunk base internally. *Early:* `3+` unopened spear leaves stuck together + drooping lower skirt fronds; *Late:* white/brown bracket mushrooms (conks) at the base causing trunk collapse. Managed via soil mounding, trench isolation, and old-stump sanitation at replanting.
* **Rhinoceros Beetle (*Oryctes rhinoceros*):** Breeds in decaying trunks/piled EFB and chews into unopened spears, leaving characteristic **V-shaped fan cuts** when fronds open (fatal if apical bud is destroyed).
* **Bagworms & Nettle Caterpillars:** Leaf-eating defoliators capable of cutting yield `30–40%+` over 1–2 years. Controlled with targeted sprays (*Bt*) and estate roadside nectar plants (*Turnera subulata*, *Antigonon*) supporting natural predator wasps.
* **Rats (*Rattus tiomanicus*):** Consume `5–10%` of ripe fruit oil; naturally controlled with **Barn Owl (*Tyto alba*)** nest boxes (`1` box per `10–20 Ha`).

---

## 5. Harvesting, Milling & Estate Economics

* **Harvesting Rounds & Ripeness Standard:** Blocks are harvested every **`10–14 days`** (chisel on short palms, sickle on aluminium poles for tall palms). Cutters follow a **Minimum Ripeness Standard** (e.g., `>= 1–5` detached loose fruits on the ground/circle before cutting; over-cutting unripe green bunches lowers OER).
* **Loose Fruit Recovery:** Loose fruitlets contain the highest oil percentage (`~35–40%` oil!) — missing them on the ground directly drops mill OER.
* **24-Hour Mill Delivery & FFA Rule:** Harvested bunches must reach the mill within **`24 hours`** (avoiding bruising) to keep **Free Fatty Acids (`FFA`) below `3.5–5%`** (high FFA degrades oil quality & refining price).
* **Milling Flow (`FFB -> CPO & PKO`):**
  1. **Sterilization (Steam):** Halts FFA-splitting enzymes and loosens fruitlets.
  2. **Threshing (Stripping):** Separates fruitlets from **Empty Fruit Bunches (`EFB` -> returned to fields as mulch)**.
  3. **Digestion & Screw Pressing:** Squeezes **Crude Palm Oil (`CPO`)** from outer mesocarp fiber + separates nuts.
  4. **Nut Cracking & Kernel Extraction:** Cracks inner kernel for **Palm Kernel Oil (`PKO`)** and kernel meal; fiber & shells burn cleanly as mill boiler fuel.

---

## 6. Key Estate Metrics (KPIs)

* **FFB (`t/Ha/mo` & `t/Ha/yr`):** Fresh Fruit Bunches harvested per hectare (`Yield = Bunch Count × Average Bunch Weight`).
* **OER (`%`):** Oil Extraction Rate — tons of CPO extracted per ton of FFB (`~18–22%` good commercial range).
* **KER (`%`):** Kernel Extraction Rate (`~4–6%` of FFB).
* **CPO Yield (`t Oil/Ha/yr`):** `FFB Yield × OER` — true oil productivity per hectare.
* **FFA (`%`):** Free Fatty Acid quality metric (`< 3.5–5%` standard export grade).

---

## 7. Module Cross-Reference in AgriNexa

| Plantation Question | AgriNexa Module |
|---|---|
| *Are there enough male & female flowers, and is pollination working?* | **M1 · Field Vision** (`Captures`, `Block Map`, `Field Census`) |
| *How are block yields, leaf nutrients (DRIS), soil pH, and rainfall trending?* | **M2 · Field Conditions & Nutrition** |
| *Given M1 + M2 issues, what yield will each block produce vs after treatment?* | **Yield Prediction** (`/yield` — Ridge ML + M1/M2 losses + simulator) |
| *Which blocks are High/Medium/Low risk and which team does what?* | **M3 · Block Solutions** (+ **Ask Agronomist**) |
| *Did the field team execute and verify the treatment?* | **M4 · Inspection & Field Record** (closes verified feedback to `M2`) |
