"""Module 3 (Scenario Simulator) API tests.

Every test runs on an isolated tmp_path SQLite DB and tmp data dir. The Ridge artifacts written here are
small fixtures with known weights (same file layout as Module 2's yield_baseline_v1 / phc_annual_v1) so the
direction of each response is checkable; nothing touches C:/AgriNexaData.
"""
import json
import sys
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app" / "backend"))
sys.path.insert(0, str(ROOT))

from agrinexa.config import Settings  # noqa: E402
from agrinexa.feature2_service import ANNUAL_FEATURES  # noqa: E402
from agrinexa.main import create_app  # noqa: E402
from agrinexa.models import User  # noqa: E402
from agrinexa.models_f2 import (  # noqa: E402
    BlockYieldRecord, CohortAnnualMetric, EstateWeatherMonthly, LeafSampleRecord,
)
from agrinexa.security import hash_password  # noqa: E402

PW = "correct-horse-1"
MONTHLY_FEATURES = [
    "sin_m", "cos_m", "age", "age_sq", "area_ha", "palms_per_ha", "lag_1m", "lag_2m", "lag_3m", "lag_12m",
    "roll_3m", "roll_6m", "roll_12m", "roll_12m_std", "block_rel_peer", "peer_age_month", "rain_lag1",
    "rain_3m_sum", "rain_lag6", "rain_lag12", "temp_lag1", "solar_lag1", "has_leaf", "years_since_leaf",
    "leaf_n", "leaf_p", "leaf_k", "leaf_mg", "dris_nbi", "dris_k",
]


def _write_artifacts(data_dir: Path):
    mon = data_dir / "runs" / "feature2" / "yield_baseline_v1"
    mon.mkdir(parents=True)
    w = {n: 0.0 for n in MONTHLY_FEATURES}
    w.update({"lag_1m": 0.5, "rain_lag1": 0.0005, "rain_3m_sum": 0.001, "dris_nbi": -0.002, "years_since_leaf": -0.01})
    (mon / "ridge_model.json").write_text(json.dumps({
        "feature_names": MONTHLY_FEATURES, "mean": [0.0] * len(MONTHLY_FEATURES), "std": [1.0] * len(MONTHLY_FEATURES),
        "weights": [w[n] for n in MONTHLY_FEATURES], "bias": 0.3, "seed_types": [],
    }))
    (mon / "eval_summary.json").write_text(json.dumps({"residual_quantiles": {
        "q05": -0.2, "q95": 0.25, "coverage": 0.9, "n": 40, "source": "fixture holdout"}}))
    ann = data_dir / "runs" / "feature2" / "phc_annual_v1"
    ann.mkdir(parents=True)
    aw = {n: 0.0 for n in ANNUAL_FEATURES}
    aw.update({"prev_yield_t_ha": 0.8, "prev_fert_kg_palm": 1.0, "prev_fert_x_rain_ok": 2.0, "prev_water_deficit_mm": 0.004})
    (ann / "ridge_annual_model.json").write_text(json.dumps({
        "feature_names": ANNUAL_FEATURES, "mean": [0.0] * len(ANNUAL_FEATURES), "std": [1.0] * len(ANNUAL_FEATURES),
        "weights": [aw[n] for n in ANNUAL_FEATURES], "bias": 2.0, "alpha": 5.0,
    }))
    (ann / "phc_eval_summary.json").write_text(json.dumps({
        "split": "fixture split", "train_loocv_mae": 1.2, "holdout": {"n": 20, "mae": 1.5, "rmse": 2.0, "r2": 0.5}}))


@pytest.fixture()
def f3_env(tmp_path):
    data_dir = tmp_path / "data"
    _write_artifacts(data_dir)
    s = Settings(data_dir=data_dir, db_url=f"sqlite:///{(tmp_path / 'f3test.db').as_posix()}",
                 load_model=False, retrain_data_classes=("test",), weather_enabled=False)
    app = create_app(s)
    with TestClient(app) as c:
        with app.state.sessionmaker() as db:
            for name, role in (("admin1", "admin"), ("field1", "field"), ("agro1", "agronomist")):
                db.add(User(username=name, password_hash=hash_password(PW), role=role))
            db.commit()
        hdr = {n: {"Authorization": "Bearer " + c.post("/api/auth/login", json={"username": n, "password": PW}).json()["token"]}
               for n in ("admin1", "field1", "agro1")}

        def estate(name):
            return c.post("/api/estates", json={"name": name, "data_class": "test"}, headers=hdr["admin1"]).json()

        def block(est, code, py, area):
            return c.post(f"/api/estates/{est['id']}/blocks", json={"code": code, "planting_year": py, "area_ha": area},
                          headers=hdr["admin1"]).json()

        mon = estate("Monthly Estate")
        mblocks = [block(mon, f"M-{i}", 2012 + i, 20.0 + 5 * i) for i in range(3)]
        ann = estate("Annual Estate")
        ablocks = [block(ann, f"A-{i}", 2008 + i, 30.0 + i) for i in range(4)]
        empty = estate("Empty Estate")
        with app.state.sessionmaker() as db:
            for yr in (2023, 2024):
                for mo in range(1, 13):
                    db.add(EstateWeatherMonthly(estate_id=mon["id"], year=yr, month=mo, rain_mm_month=150.0 + 20 * (mo % 6),
                                                temp_c=26.5, solar_mj_m2_day=18.0))
                    for i, b in enumerate(mblocks):
                        db.add(BlockYieldRecord(estate_id=mon["id"], block_id=b["id"], year=yr, month=mo,
                                                plant_age_years=yr - b["planting_year"], plant_status="TM-Utama",
                                                area_ha=b["area_ha"], yield_t_ha=1.2 + 0.1 * i + 0.05 * (mo % 4)))
            for i, b in enumerate(mblocks):
                db.add(LeafSampleRecord(estate_id=mon["id"], block_id=b["id"], sampled_on=date(2023, 6, 1), sampling_year=2023,
                                        event_code=f"L{i}", n_pct=2.4, p_pct=0.15, k_pct=1.0, ca_pct=0.6, mg_pct=0.25,
                                        dris_nbi=30.0 + 20 * i, most_limiting="K", dris_indices={"K": -10.0}))
            for i, b in enumerate(ablocks):
                for yr in (2022, 2023):
                    db.add(CohortAnnualMetric(estate_id=ann["id"], block_id=b["id"], year=yr, plant_age_years=yr - b["planting_year"],
                                              area_ha=b["area_ha"], sph=136.0, abw_kg=8.0 + 0.2 * i, bunch_no_per_palm=11.0,
                                              yield_t_ha=14.0 + i + (yr - 2022), fert_kg_per_palm=0.8 + 0.2 * i,
                                              water_deficit_mm=-200.0 - 60.0 * i - 20.0 * (yr - 2022), is_budget=False))
            db.commit()
        yield c, hdr, {"mon": mon, "mblocks": mblocks, "ann": ann, "ablocks": ablocks, "empty": empty}


def sim(c, hdr, **body):
    r = c.post("/api/feature3/simulate", json=body, headers=hdr["field1"])
    assert r.status_code == 200, r.text
    return r.json()


def test_monthly_context_and_drought_vs_optimal(f3_env):
    c, hdr, e = f3_env
    ctx = c.get(f"/api/feature3/context?estate_id={e['mon']['id']}", headers=hdr["field1"]).json()
    assert ctx["mode"] == "monthly" and ctx["max_horizon"] == 6
    assert [p["key"] for p in ctx["presets"]] == ["severe_drought", "normal", "balanced", "delayed_harvest"]
    assert ctx["bounds"]["rain_mm_month"]["min"] == 150.0 and ctx["bounds"]["rain_mm_month"]["max"] == 250.0
    assert len(ctx["blocks"]) == 3 and ctx["model"]["interval"]["coverage"] == 0.9

    bid = e["mblocks"][0]["id"]
    base = sim(c, hdr, estate_id=e["mon"]["id"], block_id=bid, horizon_months=6)
    drought = sim(c, hdr, estate_id=e["mon"]["id"], block_id=bid, horizon_months=6, rain_delta_pct=-50)
    optimal = sim(c, hdr, estate_id=e["mon"]["id"], block_id=bid, horizon_months=6, rain_delta_pct=30)
    assert base["periods"] == ["2025-01", "2025-02", "2025-03", "2025-04", "2025-05", "2025-06"]
    assert abs(base["kpis"]["model_delta_t_ha"]) < 1e-9
    assert drought["kpis"]["model_delta_t_ha"] < 0 < optimal["kpis"]["model_delta_t_ha"]
    # Causal: rainfall acts through lags, so the first forecast month is unchanged
    assert drought["trajectory"][0]["model_t_ha"] == drought["trajectory"][0]["baseline_t_ha"]
    assert drought["trajectory"][-1]["model_t_ha"] < drought["trajectory"][-1]["baseline_t_ha"]
    for st in drought["trajectory"]:
        assert st["model_low"] <= st["model_t_ha"] <= st["model_high"]
    climate = next(a for a in drought["attribution"] if a["driver"] == "climate")
    assert climate["t_ha"] < 0 and climate["kg_ha"] == round(climate["t_ha"] * 1000, 1)
    assert len(sim(c, hdr, estate_id=e["mon"]["id"], block_id=bid, horizon_months=3)["trajectory"]) == 3

    # Estate-wide rollup: area-weighted, FFB tonnes summed across blocks
    roll = sim(c, hdr, estate_id=e["mon"]["id"], rain_delta_pct=-50, horizon_months=6)
    assert roll["scope"] == "estate" and roll["kpis"]["blocks_simulated"] == 3
    assert roll["kpis"]["area_ha"] == 75.0
    top = roll["estate_rollup"]["top_sensitive"]
    assert 1 <= len(top) <= 5
    assert roll["kpis"]["delta_ffb_t"] == pytest.approx(sum(t["delta_ffb_t"] for t in top), abs=0.02)


def test_harvest_recovery_is_separate_from_model(f3_env):
    c, hdr, e = f3_env
    bid = e["mblocks"][1]["id"]
    full = sim(c, hdr, estate_id=e["mon"]["id"], block_id=bid, horizon_months=4, rain_delta_pct=-20)
    late = sim(c, hdr, estate_id=e["mon"]["id"], block_id=bid, horizon_months=4, rain_delta_pct=-20, harvest_recovery_pct=90)
    k_full, k_late = full["kpis"], late["kpis"]
    assert k_late["model_t_ha"] == k_full["model_t_ha"]            # ML forecast untouched by the harvest layer
    assert k_late["model_delta_t_ha"] == k_full["model_delta_t_ha"]
    assert k_full["harvest_adjusted_t_ha"] == k_full["model_t_ha"]
    assert k_late["harvest_adjusted_t_ha"] == pytest.approx(0.9 * k_late["model_t_ha"], abs=1e-3)
    hv = next(a for a in late["attribution"] if a["driver"] == "harvest_recovery")
    assert hv["layer"] == "operational" and hv["t_ha"] == pytest.approx(-0.1 * k_late["model_t_ha"], abs=1e-3)
    assert all(a["layer"] == "model" for a in late["attribution"] if a["driver"] != "harvest_recovery")
    for st in late["trajectory"]:
        assert st["harvest_adjusted_t_ha"] == pytest.approx(0.9 * st["model_t_ha"], abs=1e-4)
    assert any("not a trained prediction" in n for n in late["honesty_notes"])


def test_annual_fertiliser_response_moderated_by_water_deficit(f3_env):
    c, hdr, e = f3_env
    ctx = c.get(f"/api/feature3/context?estate_id={e['ann']['id']}", headers=hdr["field1"]).json()
    assert ctx["mode"] == "annual" and ctx["max_horizon"] == 1
    assert ctx["bounds"]["water_deficit_mm"]["min"] == -400.0
    bid = e["ablocks"][0]["id"]

    def gain(wd):
        lo = sim(c, hdr, estate_id=e["ann"]["id"], block_id=bid, water_deficit_mm=wd, fert_kg_per_palm=1.0)
        hi = sim(c, hdr, estate_id=e["ann"]["id"], block_id=bid, water_deficit_mm=wd, fert_kg_per_palm=1.5)
        assert lo["periods"] == ["2024"]
        return hi["kpis"]["model_t_ha"] - lo["kpis"]["model_t_ha"], hi

    wet_gain, wet = gain(-200.0)
    dry_gain, _ = gain(-380.0)
    assert wet_gain > dry_gain > 0
    drivers = {a["driver"]: a for a in wet["attribution"]}
    assert drivers["interaction"]["t_ha"] != 0 and drivers["nutrition"]["t_ha"] != 0
    assert "Uncertainty band" in " ".join(wet["honesty_notes"])
    assert wet["model"]["caveats"] == []  # fixture learned a positive (agronomic) water-deficit response
    k = wet["kpis"]
    assert k["model_low_t_ha"] == pytest.approx(k["model_t_ha"] - 1.5, abs=1e-3)  # +/- held-out MAE convention


def test_counter_agronomic_model_sign_is_flagged(f3_env, tmp_path):
    c, hdr, e = f3_env
    art_path = tmp_path / "data" / "runs" / "feature2" / "phc_annual_v1" / "ridge_annual_model.json"
    art = json.loads(art_path.read_text())
    art["weights"][ANNUAL_FEATURES.index("prev_water_deficit_mm")] = -0.004  # drier -> higher yield
    art_path.write_text(json.dumps(art))
    r = sim(c, hdr, estate_id=e["ann"]["id"], water_deficit_mm=-390)
    assert r["kpis"]["model_delta_t_ha"] > 0
    assert len(r["model"]["caveats"]) == 1 and r["honesty_notes"][0] == r["model"]["caveats"][0]


def test_ood_warnings(f3_env):
    c, hdr, e = f3_env
    normal = sim(c, hdr, estate_id=e["mon"]["id"], horizon_months=6)
    assert normal["ood_warnings"] == []
    wet = sim(c, hdr, estate_id=e["mon"]["id"], horizon_months=6, rain_delta_pct=150, nbi_delta=200)
    drivers = {w["driver"] for w in wet["ood_warnings"]}
    assert drivers == {"rainfall", "dris_nbi"}
    assert "extrapolating" in wet["ood_warnings"][0]["message"]
    ann = sim(c, hdr, estate_id=e["ann"]["id"], water_deficit_mm=-900, fert_kg_per_palm=3.0)
    assert {w["driver"] for w in ann["ood_warnings"]} == {"water_deficit", "fertiliser"}
    assert sim(c, hdr, estate_id=e["ann"]["id"], water_deficit_mm=-250)["ood_warnings"] == []


def test_scenarios_crud_and_validation(f3_env):
    c, hdr, e = f3_env
    mid = e["mon"]["id"]
    # validation
    assert c.post("/api/feature3/simulate", json={"estate_id": 99999}, headers=hdr["field1"]).status_code == 404
    assert c.post("/api/feature3/simulate", json={"estate_id": mid, "block_id": e["ablocks"][0]["id"]}, headers=hdr["field1"]).status_code == 404
    assert c.post("/api/feature3/simulate", json={"estate_id": mid, "harvest_recovery_pct": 120}, headers=hdr["field1"]).status_code == 422
    assert c.post("/api/feature3/simulate", json={"estate_id": mid, "harvest_recovery_pct": 101}, headers=hdr["field1"]).status_code == 422
    assert c.post("/api/feature3/simulate", json={"estate_id": mid, "horizon_months": 7}, headers=hdr["field1"]).status_code == 422
    r = c.post("/api/feature3/simulate", json={"estate_id": e["empty"]["id"]}, headers=hdr["field1"])
    assert r.status_code == 422 and "Module 2" in r.json()["detail"]
    assert c.get(f"/api/feature3/context?estate_id={e['empty']['id']}", headers=hdr["field1"]).json()["mode"] == "empty"
    assert c.get("/api/feature3/scenarios?estate_id=99999", headers=hdr["field1"]).status_code == 404
    assert c.post("/api/feature3/scenarios", json={"estate_id": mid, "name": ""}, headers=hdr["admin1"]).status_code == 422
    assert c.get(f"/api/feature3/context?estate_id={mid}").status_code == 401

    # save / list / delete
    saved = c.post("/api/feature3/scenarios", json={"estate_id": mid, "name": "Drought 6m", "rain_delta_pct": -50,
                                                     "horizon_months": 6, "harvest_recovery_pct": 95}, headers=hdr["admin1"])
    assert saved.status_code == 201, saved.text
    s = saved.json()
    assert s["horizon_months"] == 6 and s["params"]["rain_delta_pct"] == -50
    assert s["summary"]["delta_t_ha"] < 0 and s["summary"]["scope"] == "estate"
    s2 = c.post("/api/feature3/scenarios", json={"estate_id": mid, "block_id": e["mblocks"][0]["id"], "name": "Block wet"},
                headers=hdr["field1"]).json()
    lst = c.get(f"/api/feature3/scenarios?estate_id={mid}", headers=hdr["field1"]).json()
    assert [x["id"] for x in lst] == [s2["id"], s["id"]]
    assert c.delete(f"/api/feature3/scenarios/{s['id']}", headers=hdr["field1"]).status_code == 403  # not the author
    assert c.delete(f"/api/feature3/scenarios/{s2['id']}", headers=hdr["field1"]).status_code == 204
    assert c.delete(f"/api/feature3/scenarios/{s['id']}", headers=hdr["agro1"]).status_code == 204
    assert c.delete(f"/api/feature3/scenarios/{s['id']}", headers=hdr["agro1"]).status_code == 404
    assert c.get(f"/api/feature3/scenarios?estate_id={mid}", headers=hdr["field1"]).json() == []


def test_block_severity_and_primary_issue_rules():
    from agrinexa.solutions_service import block_severity, primary_issue

    def d(*codes):
        return [{"code": c, "label": c} for c in codes]
    assert block_severity(d()) == "low" and primary_issue(d()) == "No active deficit"
    assert block_severity(d("no_recent_capture")) == "low" and primary_issue(d("no_recent_capture")) == "Capture needed"
    assert block_severity(d("low_leaf_n", "no_recent_capture")) == "medium"
    assert block_severity(d("water_deficit", "low_soil_ph")) == "medium"
    assert block_severity(d("low_leaf_n", "low_leaf_p", "low_soil_ph")) == "high"  # 3 active deficits
    for code in ("low_fruit_set", "low_male_ratio", "below_peer_yield", "dris_imbalance", "report_pest", "report_disease"):
        assert block_severity(d(code)) == "high", code
    assert primary_issue(d("low_leaf_n", "low_leaf_p", "low_leaf_k", "low_leaf_mg")) == "Low leaf N, P, K, Mg"
    assert primary_issue(d("low_leaf_b", "low_fruit_set")) == "Assisted pollination needed"
    assert primary_issue(d("water_deficit", "dris_imbalance")) == "Moisture & leaf health"
    assert primary_issue(d("report_pest")) == "Open pest report"


def test_solutions_api_keeps_all_blocks_with_severity(f3_env):
    c, hdr, e = f3_env
    for key, n in (("mon", 3), ("empty", 0)):
        r = c.get(f"/api/feature3/solutions?estate_id={e[key]['id']}", headers=hdr["admin1"])
        assert r.status_code == 200, r.text
        res = r.json()
        assert len(res["blocks"]) == res["summary"]["blocks"] == n
        sev = res["summary"]["by_severity"]
        assert set(sev) == {"high", "medium", "low"} and sum(sev.values()) == n
        for b in res["blocks"]:
            assert b["severity"] in ("high", "medium", "low") and b["primary_issue"]
            assert {"latest_yield_t_ha", "vs_peer_pct", "plant_age_years"} <= set(b)
            assert sev[b["severity"]] >= 1
    mon = c.get(f"/api/feature3/solutions?estate_id={e['mon']['id']}", headers=hdr["admin1"]).json()
    codes = sorted(b["code"] for b in mon["blocks"])
    assert codes == ["M-0", "M-1", "M-2"]  # healthy blocks are kept, not filtered out
    if mon["analytics_error"] is None:
        assert all(b["latest_yield_t_ha"] is not None for b in mon["blocks"])
    else:  # Module 2 unavailable: Module 1 fallback rows carry no yield, and an uncaptured block is only "Capture needed"
        assert all(b["latest_yield_t_ha"] is None and b["severity"] == "low" and b["primary_issue"] == "Capture needed"
                   for b in mon["blocks"])
        assert mon["summary"]["by_severity"] == {"high": 0, "medium": 0, "low": 3}
