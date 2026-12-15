"""Yield Prediction module: three-layer arithmetic, M1 / M2 issue losses, recovery, API, estate isolation, CSV."""
import csv
import io
import sys
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app" / "backend"))
sys.path.insert(0, str(ROOT))

from agrinexa.config import Settings  # noqa: E402
from agrinexa.main import create_app  # noqa: E402
from agrinexa.models import Media, Observation, Palm, User  # noqa: E402
from agrinexa.security import hash_password  # noqa: E402
from agrinexa import yield_prediction_service as yp  # noqa: E402

PW = "correct-horse-1"


# ------------------------------------------------------------------ pure layer arithmetic
def test_m1_pollination_issue_lowers_prediction_and_recovers():
    deficits = [{"code": "low_male_ratio", "value": 95.0, "label": "Few male flowers: 95% female"},
                {"code": "low_fruit_set", "value": 50.0, "label": "Low fruit set: 50%"}]
    m1 = yp.m1_issues(deficits, 95.0)
    assert {i["code"] for i in m1} == {"low_male_ratio", "low_fruit_set"}
    L = yp.combine_layers(1.0, 0.0, m1, [])
    assert L["predicted"] < L["healthy"] == 1.0
    assert 0 < L["m1_loss"] <= 1.0 * yp.MAX_M1_PCT + 1e-9
    assert L["predicted"] < L["potential"] <= L["healthy"]
    assert L["m2_loss"] == 0


def test_m2_issues_give_model_and_rule_losses():
    deficits = [{"code": "low_leaf_k", "label": "Low leaf Potassium", "value": 0.5},
                {"code": "low_soil_ph", "label": "Acidic soil: pH 4.1", "value": 4.1},
                {"code": "water_deficit", "label": "Low rainfall: 60 mm/month", "value": 60},
                {"code": "below_peer_yield", "label": "Harvest -15% vs similar-age blocks", "value": -15}]
    m2r = yp.m2_rule_issues(deficits, "monthly")
    assert {i["code"] for i in m2r} == {"low_leaf", "low_soil_ph", "water_deficit"}     # below-peer carries no penalty
    L = yp.combine_layers(1.0, 0.08, [], m2r)                                          # Ridge says fixing DRIS adds 0.08
    assert L["m2_ridge_loss"] == pytest.approx(0.08) and L["m2_rule_loss"] > 0
    assert L["m2_loss"] == pytest.approx(L["m2_ridge_loss"] + L["m2_rule_loss"])
    assert L["predicted"] == pytest.approx(L["healthy"] - L["m2_loss"])
    assert L["potential"] > L["predicted"]
    # a negative model gap is never counted as a loss
    assert yp.combine_layers(1.0, -0.05, [], [])["m2_loss"] == 0
    # annual mode has no leaf feature in the model -> DRIS imbalance falls back to the documented rule
    assert any(i["code"] == "dris_imbalance_rule" for i in yp.m2_rule_issues([{"code": "dris_imbalance", "label": "x"}], "annual"))


# ------------------------------------------------------------------ API on a trained tmp model
@pytest.fixture()
def env(tmp_path):
    s = Settings(data_dir=tmp_path / "data", db_url=f"sqlite:///{(tmp_path / 'yp.db').as_posix()}", load_model=False,
                 retrain_data_classes=("test", "real"), weather_enabled=False)
    app = create_app(s)
    with TestClient(app) as c:
        with app.state.sessionmaker() as db:
            for name, role in (("admin1", "admin"), ("mgr1", "manager"), ("agro1", "agronomist"), ("wk1", "worker")):
                db.add(User(username=name, password_hash=hash_password(PW), role=role))
            db.commit()
        hdr = {n: {"Authorization": "Bearer " + c.post("/api/auth/login", json={"username": n, "password": PW}).json()["token"]}
               for n in ("admin1", "mgr1", "agro1", "wk1")}
        est = c.post("/api/estates", json={"name": "Y Estate", "data_class": "test"}, headers=hdr["admin1"]).json()
        blocks = [c.post(f"/api/estates/{est['id']}/blocks", json={"code": code, "planting_year": py, "area_ha": a},
                         headers=hdr["admin1"]).json() for code, py, a in (("B001", 2014, 25.0), ("B002", 2013, 22.0), ("B003", 2015, 18.0))]
        for b in blocks:
            for i in range(45):
                c.post("/api/feature2/yields", json={"block_id": b["id"], "year": 2021 + i // 12, "month": i % 12 + 1,
                                                    "yield_t_ha": 1.1 + 0.08 * ((i % 12 + 1) % 5)}, headers=hdr["admin1"])
        cand = c.post("/api/feature2/retrain", json={"estate_id": est["id"]}, headers=hdr["admin1"]).json()
        assert c.post(f"/api/feature2/models/{cand['model_version_id']}/activate", headers=hdr["admin1"]).status_code == 200
        # M1: block B001 -> 95% female (pollen shortage) from saved AI counts
        with app.state.sessionmaker() as db:
            uid = db.query(User).filter_by(username="wk1").one().id
            palm = Palm(block_id=blocks[0]["id"], tag="P-1"); db.add(palm); db.flush()
            for i in range(2):
                m = Media(kind="image", original_name=f"{i}.jpg", path=f"x/{i}.jpg", sha256=f"{i:064d}", size_bytes=1, width=1, height=1)
                db.add(m); db.flush()
                db.add(Observation(estate_id=est["id"], block_id=blocks[0]["id"], palm_id=palm.id, observed_on=date.today(),
                                   media_id=m.id, user_id=uid, status="done", flower_count=10, female_count=10 - i,
                                   male_count=i, male_dead_count=0, data_class="test"))
            db.commit()
        # M2: block B002 -> low leaf nutrients
        r = c.post("/api/feature2/leaf-samples", headers=hdr["agro1"], json={"block_id": blocks[1]["id"], "sampled_on": "2024-06-01",
                   "n_pct": 1.9, "p_pct": 0.11, "k_pct": 0.55, "ca_pct": 0.6, "mg_pct": 0.15, "b_ppm": 12})
        assert r.status_code == 201, r.text
        yield c, app, hdr, est, blocks


def test_overview_block_simulate_and_export(env):
    c, app, hdr, est, blocks = env
    assert c.get(f"/api/yield/overview?estate_id={est['id']}").status_code == 401
    assert c.get(f"/api/yield/overview?estate_id={est['id']}", headers=hdr["wk1"]).status_code == 403
    r = c.get(f"/api/yield/overview?estate_id={est['id']}", headers=hdr["mgr1"])
    assert r.status_code == 200, r.text
    ov = r.json()
    assert ov["mode"] == "monthly" and ov["kpis"]["blocks_predicted"] == 3 and "rule-based" in ov["layers_note"]
    by = {b["code"]: b for b in ov["blocks"]}
    b1, b2 = by["B001"], by["B002"]
    # M1 pollen shortage: measurably below the healthy baseline, recovered after solutions
    assert b1["available"] and b1["m1_loss_t_ha"] > 0 and b1["predicted_t_ha_mo"] < b1["baseline_t_ha_mo"]
    assert b1["potential_t_ha_mo"] > b1["predicted_t_ha_mo"] and b1["recoverable_gain_t_ha_yr"] > 0
    assert b1["m1_drivers"][0]["code"] == "low_male_ratio" and b1["m1_drivers"][0]["layer"] == "rule"
    assert b1["predicted_t_ha_yr"] == pytest.approx(b1["predicted_t_ha_mo"] * 12, abs=0.01)
    # M2 low leaf nutrients: non-zero M2 loss
    assert b2["m2_loss_t_ha"] > 0 and any(d["code"] == "low_leaf" for d in b2["m2_drivers"])
    assert b2["low_t_ha"] <= b2["predicted_t_ha_mo"] <= b2["high_t_ha"]
    # block detail + estate isolation
    d = c.get(f"/api/yield/blocks/{blocks[0]['id']}?estate_id={est['id']}", headers=hdr["agro1"])
    assert d.status_code == 200 and d.json()["prediction"]["code"] == "B001" and len(d.json()["history"]) > 12
    other = c.post("/api/estates", json={"name": "Other", "data_class": "test"}, headers=hdr["admin1"]).json()
    assert c.get(f"/api/yield/blocks/{blocks[0]['id']}?estate_id={other['id']}", headers=hdr["agro1"]).status_code == 404
    assert c.post("/api/yield/simulate", json={"estate_id": other["id"], "block_id": blocks[0]["id"]}, headers=hdr["mgr1"]).status_code == 404
    # simulate: no change == current; assisted pollination raises the B001 prediction
    s0 = c.post("/api/yield/simulate", json={"estate_id": est["id"], "block_id": blocks[0]["id"]}, headers=hdr["mgr1"]).json()
    assert s0["simulated_t_ha_mo"] == pytest.approx(s0["current_predicted_t_ha_mo"], abs=1e-4)
    s1 = c.post("/api/yield/simulate", json={"estate_id": est["id"], "block_id": blocks[0]["id"], "assisted_pollination_applied": True},
                headers=hdr["mgr1"]).json()
    assert s1["simulated_t_ha_mo"] > s0["simulated_t_ha_mo"] and s1["change_t_ha_yr"] > 0
    s2 = c.post("/api/yield/simulate", json={"estate_id": est["id"], "block_id": blocks[1]["id"], "fertiliser_applied": True},
                headers=hdr["agro1"]).json()
    assert s2["change_t_ha_mo"] > 0
    assert c.post("/api/yield/simulate", json={"estate_id": est["id"], "horizon_months": 9}, headers=hdr["mgr1"]).status_code == 422
    # export
    x = c.get(f"/api/yield/export.csv?estate_id={est['id']}", headers=hdr["admin1"])
    assert x.status_code == 200 and "yield_prediction" in x.headers["content-disposition"]
    rows = list(csv.reader(io.StringIO(x.text.lstrip("﻿"))))
    assert rows[0][1] == "Block" and sorted(r[1] for r in rows[1:4]) == ["B001", "B002", "B003"]
    assert c.get(f"/api/yield/export.csv?estate_id={est['id']}", headers=hdr["wk1"]).status_code == 403
    # health flag next to the existing module keys
    h = c.get("/api/health").json()
    assert h["yield"] is True and set(h["modules"]) >= {"m1", "m2", "m3", "m4", "m5"}


def test_overview_without_model_is_honest(tmp_path):
    s = Settings(data_dir=tmp_path / "data", db_url=f"sqlite:///{(tmp_path / 'e.db').as_posix()}", load_model=False, weather_enabled=False)
    app = create_app(s)
    with TestClient(app) as c:
        with app.state.sessionmaker() as db:
            db.add(User(username="admin1", password_hash=hash_password(PW), role="admin")); db.commit()
        h = {"Authorization": "Bearer " + c.post("/api/auth/login", json={"username": "admin1", "password": PW}).json()["token"]}
        est = c.post("/api/estates", json={"name": "Empty", "data_class": "test"}, headers=h).json()
        c.post(f"/api/estates/{est['id']}/blocks", json={"code": "B001"}, headers=h)
        ov = c.get(f"/api/yield/overview?estate_id={est['id']}", headers=h).json()
        assert ov["model"] is None and ov["kpis"]["blocks_predicted"] == 0
        assert all(not b["available"] and b["reason"] for b in ov["blocks"])          # no invented numbers
        assert c.get("/api/yield/overview?estate_id=99999", headers=h).status_code == 404
