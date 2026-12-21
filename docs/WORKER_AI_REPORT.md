# SwarmField AI — Next-Gen Worker-First Oil Palm Intelligence Report

**Prepared:** December 21, 2026  
**Objective:** Define **one cohesive, standalone Worker-First AI platform (`SwarmField AI`)** that goes beyond AIREI's current upstream tools (**MyPalm Plantation**, **Unmanned Mill Grading**, **Smart Mill**, and **Drone/ALM AI**), backed strictly by verified local and public datasets and a clean, offline-safe database workflow.

---

## 1. Where Existing Plantation Systems Stop (Verified Baseline)

Across AIREI's current plantation ecosystem and AgriNexa's audited codebase:
* **`MyPalm Plantation` & `MyPalm Nursery`:** Provide offline-capable mobile tracking, RFID/QR tree birth certificates, biometric worker attendance/payroll, manual supervisor operational logging, and GPS truck tracking.
* **Unmanned FFB Grading & Smart Mill:** Grade harvested FFB bunches **at the mill gate** and automate mill sterilizers/feeding (`+0.1–0.2%` OER).
* **Drone AI / Multispectral ALM & AgriNexa M1–M4:** Monitor canopy stress from above and compute block-level yield forecasts, DRIS diagnostics, and manager verification workflows.

### The Unsolved Ground Gap (Observed in Live Data)
* All existing systems are **management-upwards or mill-gate**: they either inspect overhead canopies (missing under-frond flowers, trunk-base *Ganoderma*, and loose fruits), grade FFB **after** unripe bunches have already been cut, or rely on workers/supervisors typing mobile forms in heat and mud.
* Auditing `C:\AgriNexaData\agrinexa.db` confirms this: only **1 worker account** (`ram`, `pollination`) exists among `6` users, with **`0` worker field reports (`m4_reports`)**, **`0` treatments (`m2_treatments`)**, **`0` feedbacks (`m2_feedback`)**, and **`0` live `camera`/`meta_glasses` captures** (all `206` observations are file uploads).

---

## 2. Locked-In Solution: **`SwarmField AI`** *(3 Connected Ground Breakthroughs)*

Instead of building generic CRUD worker forms, **`SwarmField AI`** unifies **three unique, buildable worker capabilities** into one simple mobile/smart-glasses experience (`My Day` · `Smart Scanner` · `Voice Co-Pilot`):

### 2.1 Autonomous Worker Swarm Dispatch *(Pollen Economy + Drone-to-Ground Calibration)*
* **Dynamic Cross-Worker Coordination:** Rather than static morning task lists, the AI coordinates workers like a real-time swarm:
  * **Live Pollen Economy:** When Worker A passes surplus live male flowers (e.g., `B019`), AI alerts him to collect pollen and routes Worker B (`B005`, `36–48h` receptive female window) to coordinate application before receptivity expires.
  * **Drone-to-Ground Verification Loop:** When Drone/Multispectral ALM flags a canopy stress polygon (`Ganoderma UAV` / `D5 anomaly`), the nearest ground worker passing that row is dynamically routed for a `10-second` trunk-base confirmation scan—calibrating aerial maps with real ground truth.
  * **Weather-Adaptive Re-Routing:** Uses Open-Meteo hourly rain forecasts to push pollen/urea rounds into dry windows and shift drainage/loose-fruit checks to rainy hours.

### 2.2 "One Scan = Multi-Head Vision" + Roadside `TPH` Quality Bonus Engine
* **Pre-Cut Ripeness & Yield Protection:** Workers scan bunches before cutting (`D1` + `Outdoor Tenera FFB` models) for instant **Ripe (Cut) vs Unripe (Leave)** guidance—stopping OER loss at the tree rather than discovering unripe cuts 24 hours later at the mill gate.
* **Roadside `TPH` Pile Audit & Fair Bonus Score:** One photo of the harvested roadside pile counts bunches, measures **unripe cut %**, and computes a **Worker Quality Score** tied to fair incentive bonuses rather than flat weight quotas.
* **Multi-Head Disease, Nutrient & Flower Triage:** A single scan also runs **Flower & Sex** (`v5 + v2`), **Trunk *Ganoderma* BSR** (`ganoderma_roboflow / uav`), and **Leaf Nutrient Stress (`N / K / Mg / B`)** visual diagnosis.

### 2.3 Zero-Typing Bilingual Voice Co-Pilot & Chemical-Conflict Guard (`Offline-First Edge`)
* **Hands-Free Voice Execution:** Workers speak naturally in **Tamil / Malay / Indonesian / English** (`Whisper`); AI extracts structured task logs (`palms_checked`, `bunches_cut`, `categories`, `severity`) without form typing.
* **Live Chemical Guardrail (`GraphRAG + SQL`):** Before work begins, the agent checks the block's treatment history in plain worker language (*"Do NOT apply GML lime today—Urea was applied 6 days ago; apply Kieserite instead"*).
* **Offline `INT8 ONNX` + Lone-Worker Safety:** Lightweight quantized models run locally in zero-signal blocks, queuing captures via idempotent `client_uuid` sync, while monitoring IMU/heat-index (`Temp × Humidity`) for pole-fall or heat-exhaustion buddy alerts.
* **Active-Learning Uncertainty Miner:** Only borderline predictions (`0.40–0.65` confidence) are escalated to the Agronomist verification pool, continuously improving estate models.

---

## 3. Verified Dataset Backing (100% Grounded)

| Feature | Verified Dataset Source | Exact Size & Classes | Status |
|---|---|---|---|
| **Flower & Sex Detection** | `C:\AgriNexaData` (`D1` + Roboflow `Sawit Deteksi 2` + `hunch`) | `frcnn_mbv3_v5` (`0.665` close-up AP50) + `sex_classifier_v2` (`93.18%` 4-class acc) | **On Disk & Trained** |
| **Pre-Cut Ripeness & `TPH` Pile Audit** | `C:\PalmVisionData\raw\d1_fruits_kalimantan` + `outdoor_tenera_ffb` | `12,569` D1 images + `440` videos (`Ripe, Underripe, Unripe, Abnormal, Flower`) + `466` Tenera FFB images (`Ripe, Unripe, Overripe, Damaged, Empty`) | **On Disk** |
| ***Ganoderma* & Tree Anomaly** | `C:\PalmVisionData\raw\ganoderma_uav`, `ganoderma_roboflow`, `oilpalm_tree_detection` | `1,133 / 1,352` UAV boxes (`gano_only_yolo11n`, `two_class_yolo11n`) + `424` `PalmSan / PalmAnom` boxes | **On Disk** |
| **Visual Leaf Nutrients (`N/K/Mg/B`)** | Roboflow Universe (`palm-oil-leaf-nutrient-detection` / `palm-oil-leaf-disease-using-cv`) + Mendeley Leaf Diseases | Multi-class foliar stress (`Healthy`, `N`, `K`, `Mg`, `Boron`) | **Publicly Verified (Download Ready)** |
| **Agronomy, Chemical & Yield Rules** | `data/estate1_monthly_T1/` + `DRIS_Nutrient_Reference_3700.csv` + `NASA_POWER_Monthly_Weather_Clean.csv` | `6,552` block-months, `294` leaf labs, `3,700` DRIS norms, `156` weather months | **On Disk & Audited** |

---

## 4. Standalone Database Workflow (`Relational + Offline Sync + Vector/Graph`)

To guarantee clean auditability, zero duplicate offline syncs, and clean separation between unverified field captures and model training:

```text
1. MASTER & CREW LAYER
   estates ──▶ blocks (GPS polygons + Drone stress zones) ──▶ palms (QR/RFID Row-Palm IDs)
   workers (team_skill: harvest | pollination | nutrition | crop_health, safety_profile)

2. SWARM DISPATCH LAYER
   swarm_routes (dynamic donor-receiver + Drone-to-ground + weather window) ──▶ work_orders
   State machine: assigned ──▶ en_route ──▶ in_progress ──▶ submitted ──▶ verified | sent_back

3. OFFLINE-SAFE CAPTURE INGESTION (Idempotent via client_uuid)
   edge_sync_queue (client_uuid, worker_id, device_id, gps_lat, gps_lng, captured_at)
     └──▶ field_captures (media + voice audio + IMU telemetry)

4. MULTI-AI & RAG AUDIT LAYER
   ai_inferences (model_name, head: flower_sex | ripeness | ganoderma | leaf_nutrient | tph_audit,
                  boxes_json, label, confidence, uncertainty_flag, recommended_action)
   voice_interactions (transcript, rag_citations, chemical_conflict_blocked)

5. FIELD EXECUTION, QUALITY BONUS & SAFETY
   field_logs (palms_checked, bunches_cut, action_taken)
   tph_harvest_audits (bunch_count, unripe_pct, quality_bonus_score)
   incident_reports (auto-escalated on HIGH risk Ganoderma/pest)
   safety_alerts (fall_detected / heat_stress / emergency_sos)

6. VERIFICATION & SELF-LEARNING FLYWHEEL
   verifications (verifier_id != worker_id enforced)
     └──▶ active_learning_pool (verified low-confidence real captures ONLY) ──▶ shadow_eval
```

---

## 5. Phased Implementation Plan

| Phase | Scope | Outcome |
|---|---|---|
| **Phase 1: DB Workflow, Offline Sync & Voice Guard** | Standalone FastAPI + SQLite/PostgreSQL schema (`client_uuid` sync), 3-tab Worker PWA (`My Day`, `Smart Scanner`, `Voice Mic`), Bilingual Voice-to-Log, Chemical-Conflict RAG Guard, Weather-Smart Route | Clean working DB flow + zero-typing worker experience using `T1` & `DRIS` data |
| **Phase 2: Multi-Head Vision + `TPH` Quality Bonus** | Unified CV pipeline combining `v5+v2` (Flower/Sex) + **Harvest Ripeness (`D1 + Outdoor Tenera`)** + ***Ganoderma* (`ganoderma_roboflow`)** + **Leaf Nutrients (`Roboflow`)** + `INT8 ONNX` offline inference + `TPH` pile grading | Live multi-head worker scanning + pre-cut ripeness protection + quality score |
| **Phase 3: Swarm Dispatch, Drone Fusion & Safety AI** | Real-time Donor-Receiver pollen matchmaking, Drone anomaly -> ground worker verification routing, IMU pole-fall & heat-stress alerts, Uncertainty Miner -> retrain flywheel | Full autonomous **`SwarmField AI`** worker platform |
