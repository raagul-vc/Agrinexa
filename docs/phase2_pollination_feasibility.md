# AgriNexa – Feature 1 – Phase 2: Pollination Data Feasibility

Date: 2026-11-30 · Based only on the Phase 1 audit (`docs/phase1_dataset_audit.md`) · Status: **awaiting approval**

Legend: **Detectable** = existing labelled data supports a model that can be evaluated ·
**Inferable (limited)** = possible, but with caveats on what it means · **Needs field data** = no
usable labels exist on this computer · **Not validatable now** = no ground truth exists at all.

## 1. Capability-by-capability verdict

| # | Capability | Data available | Verdict | Why |
|---|---|---|---|---|
| 1 | Inflorescence ("Flower") **presence** detection | D1: 3,106 Flower boxes (≈1,560 original, rest augmented), 177 trees named with flowers | **Detectable** | Labelled boxes exist; video-level split possible (Phase 1 §5) |
| 2 | Inflorescence **count per tree** | D1 video names (301 flowers in 200 videos), 96 % consistent with boxes | **Inferable (limited)** | Needs tracking across frames to avoid double counting; counts are collector-reported |
| 3 | Male vs female inflorescence | None. D1 "Flower" has no sex label; samples look mostly male (unconfirmed) | **Needs new labels** | An agronomist could re-label D1 Flower boxes if images are clear enough → becomes feasible, unknown balance |
| 4 | Flowering / anthesis stage | None | **Needs field data** | Stage is time-dependent; needs dated, stage-labelled images (pre-anthesis, anthesis, post-anthesis) |
| 5 | Pollinating insect observation | None; weevil ≈ 1 px in D1 frames | **Impossible with D1** | Needs close-up / macro images or sticky-trap / spikelet counts |
| 6 | Pollination activity assessment | None | **Needs field data** | Standard practice is weevil counts per male spikelet and pollinator population per ha |
| 7 | Fruit-set measurement | None | **Needs field data** | Requires bunch analysis (fertile vs parthenocarpic fruit %) at harvest |
| 8 | Historical fruit-set prediction | None. T1 has monthly yield only | **Not validatable now** | No fruit-set outcome exists; yield integrates many factors and is not a fruit-set label |
| – | Weather context for flowering | NASA POWER monthly (2012–2024), Open-Meteo API | **Available as context** | Monthly, ~50 km grid; may describe conditions, cannot validate pollination |

## 2. What the honest Feature 1 MVP can say

| Allowed output | Not allowed |
|---|---|
| "N flowering structures detected in this image/video (confidence x)" | "Pollination is good / poor" |
| "Tree has flowering structures; field check suggested" | "Fruit-set will be y %" |
| Weather conditions for the observation date (labelled as regional reanalysis) | "Male / female" (until re-labelled) |

## 3. Limits of the MVP model (known before training)
* Trained on young palms (1–3 m), one province, smartphone video, 2023 → will need validation images
  from your estates before use on tall Malaysian palms.
* Validation/test come from ~100 trees; any metric will carry wide uncertainty (to be reported with
  confidence intervals).
* "Flower" may mix male inflorescences at different stages and some ambiguous structures.

## 4. Field data needed to unlock the full feature
Minimal protocol to propose to the estate (to design in Phase 3):
1. **Inflorescence census** per sample palm: sex, stage (pre-anthesis / anthesis / post-anthesis), date,
   palm ID, block, plus 2–3 phone photos per inflorescence → unlocks #3, #4.
2. **Pollinator counts**: weevils per male spikelet at anthesis (standard field method) → unlocks #5, #6.
3. **Bunch analysis at harvest** for tagged female inflorescences (fruit-set %) → unlocks #7, and with
   ≥ 1 season of linked records, #8.
4. Estate rainfall gauge + block coordinates → better context than gridded weather.

## 5. Recommendation
Proceed to Phase 3 with **scope 1–2 only** (flower detection + tree-level counting from images/videos),
using a strict video-level split, and design the field-data protocol (§4) in parallel so that
capabilities 3–8 can be added when real labelled data exists.
