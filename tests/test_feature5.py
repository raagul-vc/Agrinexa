"""Module 5 (Plantation Network) tests: cross-estate separation, exact FedRidge, edge packages / nodes, RBAC.

Every test runs on an isolated tmp_path SQLite DB and tmp data dir; the Feature 1 "model run" and the Ridge
artifacts are small fixture files written under tmp_path. Nothing touches C:/AgriNexaData.
"""
import hashlib
import json
import math
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app" / "backend"))
sys.path.insert(0, str(ROOT))

from agrinexa import feature5_service as f5  # noqa: E402
from agrinexa.config import Settings  # noqa: E402
from agrinexa.feature2_service import ANNUAL_FEATURES  # noqa: E402
from agrinexa.main import create_app  # noqa: E402
from agrinexa.models import AuditLog, Block, Estate, ModelVersion, User  # noqa: E402
from agrinexa.models_f2 import BlockYieldRecord, CohortAnnualMetric, EstateWeatherMonthly  # noqa: E402
from agrinexa.security import hash_password  # noqa: E402
from ml.feature2.train_eval import fit_ridge  # noqa: E402

PW = "correct-horse-1"
USERS = (("admin1", "admin"), ("field1", "field"), ("agro1", "agronomist"))


def _write_artifacts(data_dir: Path, f1_run: Path):
    f1_run.mkdir(parents=True)
    (f1_run / "best.pt").write_bytes(b"fixture-detector-weights" * 100)
    (f1_run / "eval_test.json").write_text(json.dumps({"threshold_from_val": 0.75}))
    (f1_run / "config.json").write_text(json.dumps({"model": "fixture detector", "torch": "x", "torchvision": "y"}))
    mon = data_dir / "runs" / "feature2" / "yield_baseline_v1"; mon.mkdir(parents=True)
    names = list(f5.DEFAULT_MONTHLY_FEATURES)
    (mon / "ridge_model.json").write_text(json.dumps({"feature_names": names, "mean": [0.0] * len(names), "std": [1.0] * len(names),
                                                       "weights": [0.01] * len(names), "bias": 1.0, "seed_types": []}))
    ann = data_dir / "runs" / "feature2" / "phc_annual_v1"; ann.mkdir(parents=True)
    (ann / "ridge_annual_model.json").write_text(json.dumps({"feature_names": ANNUAL_FEATURES, "mean": [0.0] * len(ANNUAL_FEATURES),
                                                              "std": [1.0] * len(ANNUAL_FEATURES), "weights": [0.1] * len(ANNUAL_FEATURES),
                                                              "bias": 10.0}))


def _monthly_estate(db, name, seed, n_blocks=5, months=36, level=1.2):
    rng = np.random.default_rng(seed)
    e = Estate(name=name, data_class="real", region="test"); db.add(e); db.flush()
    for k in range(months):
        y, m = 2020 + k // 12, k % 12 + 1
        db.add(EstateWeatherMonthly(estate_id=e.id, year=y, month=m, rain_mm_month=float(150 + 80 * rng.random()),
                                    temp_c=float(26 + rng.random()), solar_mj_m2_day=float(17 + rng.random())))
    for b in range(n_blocks):
        blk = Block(estate_id=e.id, code=f"{name[:2]}{b:02d}", planting_year=2010 + b, area_ha=20.0 + b); db.add(blk); db.flush()
        for k in range(months):
            y, m = 2020 + k // 12, k % 12 + 1
            val = level + 0.03 * b + 0.25 * math.sin(2 * math.pi * k / 12) + 0.1 * rng.standard_normal()
            db.add(BlockYieldRecord(estate_id=e.id, block_id=blk.id, year=y, month=m, plant_age_years=y - (2010 + b),
                                    plant_status="TM", area_ha=20.0 + b, palms_per_ha=136.0, seed_type="DxP" if b % 2 else "Unknown",
                                    yield_t_ha=max(0.05, float(val))))
    return e


@pytest.fixture()
def env(tmp_path):
    data_dir, f1_run = tmp_path / "data", tmp_path / "f1run"
    _write_artifacts(data_dir, f1_run)
    s = Settings(data_dir=data_dir, db_url=f"sqlite:///{(tmp_path / 'f5test.db').as_posix()}", model_run=f1_run,
                 load_model=False, retrain_data_classes=("test",), weather_enabled=False,
                 enable_module_5=True)  # Module 5 is off by default; these tests cover it switched on
    app = create_app(s)
    with TestClient(app) as c:
        with app.state.sessionmaker() as db:
            for n, role in USERS:
                db.add(User(username=n, password_hash=hash_password(PW), role=role))
            a = _monthly_estate(db, "Alpha Estate", 1)
            b = _monthly_estate(db, "Beta Estate", 2, n_blocks=4, level=1.5)
            ann = Estate(name="Annual Estate", data_class="real"); db.add(ann); db.flush()
            ab = Block(estate_id=ann.id, code="C1", planting_year=2005, area_ha=30.0); db.add(ab); db.flush()
            for y, v in ((2021, 18.0), (2022, 19.5), (2023, 17.2)):
                db.add(CohortAnnualMetric(estate_id=ann.id, block_id=ab.id, year=y, plant_age_years=y - 2005, yield_t_ha=v))
            demo = _monthly_estate(db, "Demo Estate", 3)
            demo.data_class = "demo"
            nut = Estate(name="Nutrient Estate", data_class="real"); db.add(nut); db.flush()
            db.add(Block(estate_id=nut.id, code="N1"))
            db.commit()
            ids = {"alpha": a.id, "beta": b.id, "annual": ann.id, "demo": demo.id, "nutrient": nut.id}
        hdr = {n: {"Authorization": "Bearer " + c.post("/api/auth/login", json={"username": n, "password": PW}).json()["token"]}
               for n, _ in USERS}
        yield c, app, hdr, ids, s


def _blocks(app, estate_id):
    with app.state.sessionmaker() as db:
        return [b.id for b in db.query(Block).filter(Block.estate_id == estate_id).order_by(Block.id)]


def test_overview_separates_real_demo_and_units(env):
    c, app, hdr, ids, s = env
    alpha_blk = _blocks(app, ids["alpha"])[0]
    r = c.post("/api/feature2/leaf-samples", headers=hdr["agro1"], json={"block_id": alpha_blk, "sampled_on": "2022-06-01",
               "n_pct": 2.1, "p_pct": 0.14, "k_pct": 0.6, "ca_pct": 0.7, "mg_pct": 0.18})
    assert r.status_code == 201, r.text
    c.post("/api/feature4/reports", headers=hdr["field1"], data={"estate_id": ids["alpha"], "block_id": alpha_blk, "category": "pest",
           "severity": "low", "observed_on": date.today().isoformat(), "description": "rat damage on fronds"})
    c.post("/api/feature4/reports", headers=hdr["field1"], data={"estate_id": ids["demo"], "block_id": _blocks(app, ids["demo"])[0],
           "category": "pest", "severity": "low", "observed_on": date.today().isoformat(), "description": "demo report"})
    o = c.get("/api/feature5/overview", headers=hdr["field1"]).json()
    real = {e["name"]: e for e in o["real"]}
    assert set(real) == {"Alpha Estate", "Beta Estate", "Annual Estate", "Nutrient Estate"}
    assert [e["name"] for e in o["non_real"]] == ["Demo Estate"] and o["non_real"][0]["pooling"]["reason"] == "demo data excluded"
    assert real["Alpha Estate"]["yield_mode"] == "monthly" and real["Alpha Estate"]["m2"]["unit"] == "t/Ha/mo"
    assert real["Annual Estate"]["yield_mode"] == "annual" and real["Annual Estate"]["m2"]["unit"] == "t/Ha/yr"
    assert real["Annual Estate"]["m2"]["median_yield"] == 17.2 and real["Annual Estate"]["m2"]["median_period"] == "2023"
    assert real["Nutrient Estate"]["yield_mode"] == "empty" and real["Nutrient Estate"]["m2"]["unit"] is None
    assert {x["name"] for x in o["yield_by_unit"]["t/Ha/mo"]} == {"Alpha Estate", "Beta Estate"}
    assert [x["name"] for x in o["yield_by_unit"]["t/Ha/yr"]] == ["Annual Estate"]
    assert real["Alpha Estate"]["m4"]["open_reports"] == 1 and o["real_totals"]["open_reports"] == 1  # demo report not pooled
    assert real["Alpha Estate"]["m2"]["leaf_labs"] == 1 and real["Alpha Estate"]["m2"]["median_n"] == 5 * 12
    prof = o["dris_matrix"][0]
    assert prof["name"] == "Alpha Estate" and prof["blocks_sampled"] == 1 and abs(sum(prof["most_limiting_share"].values()) - 1) < 1e-9
    assert set(o["pooling"]["compatible"]) == {ids["alpha"], ids["beta"]}
    assert real["Annual Estate"]["pooling"]["reason"] == "annual schema — cannot mix with monthly weights"
    assert real["Nutrient Estate"]["pooling"]["reason"] == "no monthly yield records"


def test_fedridge_equals_pooled_ridge_and_guards(env):
    c, app, hdr, ids, s = env
    r = c.post("/api/feature5/federated/run", headers=hdr["agro1"], json={"estate_ids": [ids["alpha"], ids["beta"]], "alpha": 10})
    assert r.status_code == 201, r.text
    rd = r.json()
    assert rd["status"] == "previewed" and rd["model_version_id"] is None and rd["max_diff_vs_pooled"] < 1e-9
    m = rd["metrics"]
    assert m["single_estate"] is False and len(m["per_estate"]) == 2
    for k in ("mae", "rmse", "r2"):
        assert abs(m["federated_holdout"][k] - m["pooled_holdout"][k]) < 1e-9
    assert m["federated_holdout"]["n"] == sum(p["holdout_rows"] for p in m["per_estate"])
    assert rd["total_samples"] == sum(p["train_rows"] for p in m["per_estate"])

    # independent check against the Module 2 training code on the stacked rows
    with app.state.sessionmaker() as db:
        names, seeds = f5._feature_schema(db, s)
        seeds = ["DxP", "Unknown"]
        parts = [f5._local_partition(db, db.get(Estate, ids[k]), names, seeds) for k in ("alpha", "beta")]
    fed = f5.fed_ridge_solve(parts, 10.0)
    w, b, mu, sd = fit_ridge(np.vstack([p["X_tr"] for p in parts]), np.concatenate([p["y_tr"] for p in parts]), 10.0)
    assert np.max(np.abs(fed["w"] - w)) < 1e-9 and abs(fed["b"] - b) < 1e-12
    assert np.max(np.abs(fed["mu"] - mu)) < 1e-9 and np.max(np.abs(fed["sd"] - sd)) < 1e-9

    single = c.post("/api/feature5/federated/run", headers=hdr["agro1"], json={"estate_ids": [ids["alpha"]]}).json()
    assert single["metrics"]["single_estate"] is True and single["notes"].startswith("single-estate local baseline")

    bad = lambda ids_, **kw: c.post("/api/feature5/federated/run", headers=hdr["admin1"], json={"estate_ids": ids_, **kw})  # noqa: E731
    assert bad([]).status_code == 422
    assert bad([99999]).status_code == 404
    assert bad([ids["alpha"], ids["alpha"]]).status_code == 422
    assert bad([ids["alpha"], ids["demo"]]).status_code == 422 and "excluded" in bad([ids["demo"]]).json()["detail"]
    an = bad([ids["alpha"], ids["annual"]])
    assert an.status_code == 422 and "annual schema" in an.json()["detail"]
    assert bad([ids["nutrient"]]).status_code == 422
    assert bad([ids["alpha"]], alpha=0).status_code == 422

    # promote: admin only, candidate only, artifact written under the tmp data dir
    assert c.post("/api/feature5/federated/run", headers=hdr["agro1"], json={"estate_ids": [ids["alpha"]], "promote": True}).status_code == 403
    p = c.post("/api/feature5/federated/run", headers=hdr["admin1"], json={"estate_ids": [ids["alpha"], ids["beta"]], "promote": True}).json()
    assert p["status"] == "promoted" and p["model_lifecycle"] == "candidate"
    with app.state.sessionmaker() as db:
        mv = db.get(ModelVersion, p["model_version_id"])
        art = Path(mv.run_dir) / "ridge_model.json"
        assert mv.feature == "feature2" and mv.lifecycle == "candidate" and art.exists()
        assert Path(mv.run_dir).is_relative_to(s.data_dir / "runs" / "feature5")
        assert hashlib.sha256(art.read_bytes()).hexdigest() == mv.checkpoint_sha256
        acts = {(a.action, a.entity) for a in db.query(AuditLog).filter(AuditLog.entity == "m5_fed_round")}
    assert acts == {("preview", "m5_fed_round"), ("promote", "m5_fed_round")}
    hist = c.get("/api/feature5/federated/rounds", headers=hdr["field1"]).json()
    assert len(hist) == 3 and hist[0]["status"] == "promoted"


def test_edge_packages_manifest_nodes_and_benchmark(env):
    c, app, hdr, ids, s = env
    pk = c.get("/api/feature5/edge/packages", headers=hdr["field1"]).json()
    det, mon, ann = pk["packages"]
    best = s.model_run / "best.pt"
    assert det["file"]["sha256"] == hashlib.sha256(best.read_bytes()).hexdigest() and det["file"]["size_bytes"] == best.stat().st_size
    assert det["thresholds"]["image_score_threshold"] == 0.75 and det["tiers"]["rpi_cpu"]["supported"] is False
    assert mon["parameters"] == len(f5.DEFAULT_MONTHLY_FEATURES) + 1 and ann["unit"] == "t/Ha/yr"
    assert pk["last_benchmark"] is None

    man = c.get("/api/feature5/edge/manifest?feature=feature2", headers=hdr["field1"])
    assert man.status_code == 200 and "attachment" in man.headers["content-disposition"]
    mj = man.json()
    assert mj["artifact"]["sha256"] == mon["file"]["sha256"] and len(mj["coefficients"]["weights"]) == len(f5.DEFAULT_MONTHLY_FEATURES)
    assert any(e["path"] == "/api/feature4/reports" for e in mj["offline_sync"]["endpoints"])
    assert c.get("/api/feature5/edge/manifest?feature=feature1", headers=hdr["field1"]).json()["thresholds"]["image_score_threshold"] == 0.75
    assert c.get("/api/feature5/edge/manifest?feature=feature9", headers=hdr["field1"]).status_code == 422

    blk = _blocks(app, ids["alpha"])[0]
    mk = lambda **kw: c.post("/api/feature5/nodes", headers=hdr["agro1"], json={"estate_id": ids["alpha"], "node_code": "N-01", "device_tier": "jetson_nano", **kw})  # noqa: E731
    n = mk(block_id=blk)
    assert n.status_code == 201, n.text
    n = n.json()
    assert n["status"] == "registered" and n["heartbeat_label"] == "No heartbeat recorded" and n["reported_latency_ms"] is None
    assert mk().status_code == 409
    assert mk(node_code="N-02", device_tier="toaster").status_code == 422
    assert mk(node_code="N-03", block_id=_blocks(app, ids["beta"])[0]).status_code == 422
    assert c.post("/api/feature5/nodes", headers=hdr["agro1"], json={"estate_id": 99999, "node_code": "X", "device_tier": "rpi_cpu"}).status_code == 404
    pi = c.post("/api/feature5/nodes", headers=hdr["agro1"], json={"estate_id": ids["alpha"], "node_code": "PI-1", "device_tier": "rpi_cpu"}).json()

    url = f"/api/feature5/nodes/{n['id']}"
    assert c.patch(url + "/assign", headers=hdr["agro1"], json={"feature": "feature2", "model_sha256": "0" * 64}).status_code == 422
    assert c.patch(f"/api/feature5/nodes/{pi['id']}/assign", headers=hdr["agro1"],
                   json={"feature": "feature1", "model_sha256": det["file"]["sha256"]}).status_code == 422  # tier unsupported
    assert c.patch(url + "/assign", headers=hdr["agro1"],
                   json={"feature": "feature2", "kind": "annual", "model_sha256": ann["file"]["sha256"]}).status_code == 422  # schema
    assert c.patch("/api/feature5/nodes/99999/assign", headers=hdr["agro1"], json={"feature": "feature2", "model_sha256": "0" * 64}).status_code == 404
    a = c.patch(url + "/assign", headers=hdr["agro1"], json={"feature": "feature2", "model_sha256": mon["file"]["sha256"]})
    assert a.status_code == 200 and a.json()["assigned_model_sha256"] == mon["file"]["sha256"]
    node_man = c.get(f"/api/feature5/edge/manifest?feature=feature2&node_id={n['id']}", headers=hdr["field1"]).json()
    assert node_man["node"]["node_code"] == "N-01" and node_man["node"]["tier_supported"] is True

    assert c.post(url + "/heartbeat", headers=hdr["field1"], json={"latency_ms": -1}).status_code == 422
    assert c.post(url + "/heartbeat", headers=hdr["field1"], json={"fps": -0.5}).status_code == 422
    hb = c.post(url + "/heartbeat", headers=hdr["field1"], json={"latency_ms": 12.5, "fps": 3.0, "offline_queue_count": 4,
                                                                   "model_sha256": "f" * 64}).json()
    assert hb["status"] == "online" and hb["reported_latency_ms"] == 12.5 and hb["offline_queue_count"] == 4
    assert hb["model_mismatch"] is True and hb["heartbeat_label"] is None
    with app.state.sessionmaker() as db:
        from agrinexa.models_f5 import EdgeNode
        from datetime import datetime, timedelta, timezone
        node = db.get(EdgeNode, n["id"])
        now = datetime.now(timezone.utc)
        assert f5.effective_status(node, now + timedelta(hours=2)) == "stale"
        assert f5.effective_status(node, now + timedelta(days=2)) == "offline"

    assert c.post("/api/feature5/edge/benchmark", headers=hdr["field1"]).status_code == 403
    bm = c.post("/api/feature5/edge/benchmark", headers=hdr["agro1"]).json()
    assert {r["kind"] for r in bm["ridge"]} == {"monthly", "annual"} and all(r["single_median_us"] >= 0 for r in bm["ridge"])
    assert "not an edge device" in bm["scope"] and bm["detector"]["loaded_in_server"] is False
    assert c.get("/api/feature5/edge/packages", headers=hdr["field1"]).json()["last_benchmark"]["measured_at"] == bm["measured_at"]

    assert c.delete(url, headers=hdr["agro1"]).status_code == 403
    assert c.delete(url, headers=hdr["admin1"]).status_code == 204
    assert c.delete(url, headers=hdr["admin1"]).status_code == 404
    with app.state.sessionmaker() as db:
        acts = {a.action for a in db.query(AuditLog).filter(AuditLog.entity == "m5_edge_node")}
    assert acts == {"create", "assign_model", "heartbeat", "delete"}


def test_rbac_on_every_module5_write(env):
    c, app, hdr, ids, s = env
    for path in ("/api/feature5/overview", "/api/feature5/nodes", "/api/feature5/edge/packages", "/api/feature5/federated/rounds"):
        assert c.get(path).status_code == 401
    f = hdr["field1"]
    assert c.post("/api/feature5/nodes", headers=f, json={"estate_id": ids["alpha"], "node_code": "F", "device_tier": "rpi_cpu"}).status_code == 403
    n = c.post("/api/feature5/nodes", headers=hdr["admin1"], json={"estate_id": ids["alpha"], "node_code": "A", "device_tier": "rpi_cpu"}).json()
    assert c.patch(f"/api/feature5/nodes/{n['id']}/assign", headers=f, json={"feature": "feature2", "model_sha256": "0" * 64}).status_code == 403
    assert c.post("/api/feature5/federated/run", headers=f, json={"estate_ids": [ids["alpha"]]}).status_code == 403
    assert c.post("/api/feature5/edge/benchmark", headers=f).status_code == 403
    assert c.delete(f"/api/feature5/nodes/{n['id']}", headers=hdr["agro1"]).status_code == 403
    assert c.post(f"/api/feature5/nodes/{n['id']}/heartbeat", headers=f, json={}).status_code == 200  # field devices may report
    assert c.post("/api/feature5/federated/run", headers=hdr["agro1"], json={"estate_ids": [ids["alpha"]], "promote": True}).status_code == 403


def test_overview_open_modules_follow_each_estates_data(env):
    c, app, hdr, ids, s = env
    o = c.get("/api/feature5/overview", headers=hdr["field1"]).json()
    mods = {e["name"]: e["open_modules"] for e in o["real"] + o["non_real"]}
    assert mods["Alpha Estate"] == ["m2", "m3", "m4"]          # monthly yield, no pollination data
    assert mods["Annual Estate"] == ["m2", "m3", "m4"]         # annual cohorts still drive M3
    assert mods["Nutrient Estate"] == ["m4"]                   # blocks only: nothing to show in M2 / M3
    assert mods["Demo Estate"][0] == "m1"                      # demo estate keeps its pollination module


def test_overview_nutrient_only_estate_and_region_kept_out_of_totals(env):
    c, app, hdr, ids, s = env
    blk = _blocks(app, ids["nutrient"])[0]
    r = c.post("/api/feature2/treatments", headers=hdr["agro1"], json={"block_id": blk, "applied_on": "2024-01-10",
               "category": "fertiliser", "product_name": "MOP", "nutrient_focus": "K"})
    assert r.status_code == 201, r.text
    o = c.get("/api/feature5/overview", headers=hdr["field1"]).json()
    nut = next(e for e in o["real"] if e["name"] == "Nutrient Estate")
    assert nut["yield_mode"] == "nutrient_only" and nut["open_modules"] == ["m2", "m4"]
    assert nut["m2"]["treatment_focus"] == [{"focus": "K", "count": 1, "share": 1.0}]
    assert nut["pooling"] == {"compatible": False, "reason": "no monthly yield records", "schema": None, "monthly_rows": 0}
    assert o["real_totals"]["treatments"] == 1 and "t/Ha/mo" in o["yield_by_unit"] and nut["id"] not in o["pooling"]["compatible"]


# ------------------------------------------------------------------ Executive Estate Dossier (all modules)
def test_executive_report_summarises_all_modules_without_estimates(env):
    c, app, hdr, ids, s = env
    assert c.get(f"/api/report/executive?estate_id={ids['alpha']}").status_code == 401
    assert c.get("/api/report/executive?estate_id=999999", headers=hdr["field1"]).status_code == 404
    blk = _blocks(app, ids["alpha"])[0]
    c.post("/api/feature4/reports", headers=hdr["field1"], data={"estate_id": ids["alpha"], "block_id": blk, "category": "pest",
           "severity": "high", "observed_on": date.today().isoformat(), "description": "rat damage"})
    r = c.get(f"/api/report/executive?estate_id={ids['alpha']}", headers=hdr["field1"])
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["estate"]["name"] == "Alpha Estate" and d["estate"]["blocks"] == 5
    assert d["m1"]["kpis"]["observations"] == 0 and d["m1"]["captures_by_data_class"] == {}
    assert d["m2"]["mode"] == "monthly" and d["m2"]["unit"] == "t/Ha/mo" and d["m2"]["error"] is None
    assert d["m2"]["kpis"]["yield_records"] == 5 * 36
    assert d["m3"] == {"saved": 0, "recent": []}
    assert d["m4"]["open_reports"] == 1 and d["m4"]["top"][0]["block_id"] == blk and d["m4"]["hit_rate"] is None
    assert d["m5"]["edge_nodes"] == 0 and d["m5"]["fed_rounds"] == 0 and d["m5"]["pooling"]["compatible"] is True
    assert any("No edge node" in n for n in d["notes"])
    ann = c.get(f"/api/report/executive?estate_id={ids['annual']}", headers=hdr["agro1"]).json()
    assert ann["m2"]["mode"] == "annual" and ann["m2"]["unit"] == "t/Ha/yr" and ann["m2"]["median_yield"] == 17.2
    # read-only: no audit rows written
    with app.state.sessionmaker() as db:
        assert db.query(AuditLog).filter(AuditLog.entity == "executive_report").count() == 0


def test_retrain_excludes_sample_observations_inside_a_training_estate(env):
    from agrinexa import retrain
    from agrinexa.models import Media, Observation
    c, app, hdr, ids, s = env
    with app.state.sessionmaker() as db:
        e = db.get(Estate, ids["alpha"]); e.data_class = "test"           # fixture trains on data class "test"
        m = Media(kind="image", original_name="d1.jpg", path="media/x.jpg", sha256="0" * 64, size_bytes=1, width=10, height=10)
        db.add(m); db.flush()
        uid = db.query(User).filter(User.username == "admin1").one().id
        db.add(Observation(estate_id=e.id, block_id=_blocks(app, e.id)[0], observed_on=date.today(), media_id=m.id, user_id=uid,
                           status="done", flower_count=0, data_class="demo", notes="sample D1 media"))
        db.commit()
        items, summary = retrain.eligible(db, s)
        assert items == [] and summary["excluded"] == {"demo/real data (not used for training)": 1}


def test_two_estate_consolidation_moves_samples_and_removes_extra_estates(tmp_path):
    import sqlite3
    sys.path.insert(0, str(ROOT / "app" / "scripts"))
    import consolidate_two_estates as cons
    from agrinexa.models import Media, Observation, Palm
    from agrinexa.models_census import InflorescenceTag
    from agrinexa.models_f2 import TreatmentLog
    dbp = tmp_path / "cons.db"
    s = Settings(data_dir=tmp_path / "d", db_url=f"sqlite:///{dbp.as_posix()}", model_run=tmp_path / "none", load_model=False, weather_enabled=False)
    app = create_app(s)
    with TestClient(app), app.state.sessionmaker() as db:
        u = User(username="a", password_hash="x", role="admin"); db.add(u)
        demo = Estate(name="Demo Estate", data_class="demo"); e1 = Estate(name="Estate 1"); e2 = Estate(name="Estate 2"); e3 = Estate(name="Estate 3")
        db.add_all([demo, e1, e2, e3]); db.flush()
        for code in ("B001", "B002", "B003", "B004"):
            db.add(Block(estate_id=e1.id, code=code))
        db.add(Block(estate_id=e2.id, code="C1"))
        a1 = Block(estate_id=demo.id, code="BLK-A1"); x3 = Block(estate_id=e3.id, code="L1"); db.add_all([a1, x3]); db.flush()
        p = Palm(block_id=a1.id, tag="R1-P1"); m = Media(kind="image", original_name="d1.jpg", path="m.jpg", sha256="1" * 64, size_bytes=1, width=10, height=10)
        db.add_all([p, m]); db.flush()
        db.add(Observation(estate_id=demo.id, block_id=a1.id, palm_id=p.id, observed_on=date.today(), media_id=m.id, user_id=u.id,
                           status="done", flower_count=2, data_class="demo", notes="Canopy check"))
        db.add(InflorescenceTag(palm_id=p.id, tag_code="M-1", sex="male", first_seen=date.today(), created_by=u.id, notes="Anthesis"))
        db.add(TreatmentLog(estate_id=e3.id, block_id=x3.id, applied_on=date(2024, 1, 1), category="fertiliser", product_name="MOP", recorded_by=u.id))
        db.commit()
    out = cons.consolidate(dbp, backup=True)
    assert set(out) == {"Estate 1", "Estate 2"}
    assert out["Estate 1"]["f1_observations"] == 1 and out["Estate 1"]["palms"] == 1 and out["Estate 1"]["f1_inflorescence_tags"] == 1
    assert len(list(tmp_path.glob("cons.backup-*-pre-2estate.db"))) == 1
    con = sqlite3.connect(dbp)
    code, dc, notes = con.execute("select b.code, o.data_class, o.notes from f1_observations o join blocks b on b.id=o.block_id").fetchone()
    assert code == "B001" and dc == "demo" and notes.startswith("[Sample D1 media") and notes.endswith("Canopy check")
    assert con.execute("select notes from f1_inflorescence_tags").fetchone()[0].startswith("[Sample census entry")
    assert con.execute("select count(*) from m2_treatments").fetchone()[0] == 0
    con.close()
    again = cons.consolidate(dbp, backup=False)                          # idempotent
    assert again == out


def test_module5_hidden_when_flag_off(tmp_path):
    s = Settings(data_dir=tmp_path / "d", db_url=f"sqlite:///{(tmp_path / 'off.db').as_posix()}", load_model=False,
                 weather_enabled=False)
    assert s.enable_module_5 is False  # default
    app = create_app(s)
    with TestClient(app) as c:
        with app.state.sessionmaker() as db:
            db.add(User(username="adm", password_hash=hash_password(PW), role="admin")); db.commit()
        h = {"Authorization": "Bearer " + c.post("/api/auth/login", json={"username": "adm", "password": PW}).json()["token"]}
        assert c.get("/api/health").json()["modules"] == {"m1": True, "m2": True, "m3": True, "m4": True, "m5": False}
        assert c.get("/api/feature5/overview", headers=h).status_code == 404
        e = c.post("/api/estates", json={"name": "Flag Estate", "data_class": "test"}, headers=h).json()
        r = c.get(f"/api/report/executive?estate_id={e['id']}", headers=h)
        assert r.status_code == 200 and r.json()["m5"] is None and "m4" in r.json()
