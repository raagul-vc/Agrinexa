"""Module 2 (Self-Learning Intelligence) unit & API tests."""
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app" / "backend"))
sys.path.insert(0, str(ROOT))

from agrinexa.config import Settings  # noqa: E402
from agrinexa.main import create_app  # noqa: E402
from agrinexa.models import User  # noqa: E402
from agrinexa.security import hash_password  # noqa: E402
from ml.feature2.dris import score_leaf_sample  # noqa: E402

PW = "correct-horse-1"


@pytest.fixture()
def f2_env(tmp_path):
    s = Settings(
        data_dir=tmp_path / "data",
        db_url=f"sqlite:///{(tmp_path / 'f2test.db').as_posix()}",
        load_model=False,
        retrain_data_classes=("test", "real"),
    )
    app = create_app(s)
    with TestClient(app) as c:
        with app.state.sessionmaker() as db:
            for name, role in (("admin1", "admin"), ("field1", "field"), ("agro1", "agronomist")):
                db.add(User(username=name, password_hash=hash_password(PW), role=role))
            db.commit()
        tok = {
            n: c.post("/api/auth/login", json={"username": n, "password": PW}).json()["token"]
            for n in ("admin1", "field1", "agro1")
        }
        hdr = {n: {"Authorization": f"Bearer {t}"} for n, t in tok.items()}
        est = c.post("/api/estates", json={"name": "F2 Estate", "data_class": "test"}, headers=hdr["admin1"]).json()
        blk = c.post(
            f"/api/estates/{est['id']}/blocks",
            json={"code": "BLK-01", "planting_year": 2014, "area_ha": 25.0},
            headers=hdr["admin1"],
        ).json()
        yield c, app, hdr, est, blk


def test_dris_indices_balanced_zero_sum():
    res = score_leaf_sample(n_pct=2.55, p_pct=0.16, k_pct=0.80, ca_pct=0.60, mg_pct=0.25, b_ppm=18.0)
    assert abs(sum(res["indices"].values())) < 0.05
    assert res["most_limiting"] == "K"
    assert res["statuses"]["K"] == "low"
    assert res["statuses"]["N"] == "optimal"
    assert res["nbi"] > 0


def test_feature2_crud_and_analytics(f2_env):
    c, _, hdr, est, blk = f2_env

    # Yields
    for i in range(15):
        yr = 2023 + (i // 12)
        mo = (i % 12) + 1
        r = c.post(
            "/api/feature2/yields",
            json={"block_id": blk["id"], "year": yr, "month": mo, "yield_t_ha": 1.25 + 0.05 * (mo % 4)},
            headers=hdr["field1"],
        )
        assert r.status_code == 201

    # Leaf lab -> role guard (field cannot create lab record; agro can)
    leaf_payload = {
        "block_id": blk["id"], "sampled_on": "2024-02-01",
        "n_pct": 2.15, "p_pct": 0.16, "k_pct": 0.98, "ca_pct": 0.62, "mg_pct": 0.27, "b_ppm": 16.0,
    }
    assert c.post("/api/feature2/leaf-samples", json=leaf_payload, headers=hdr["field1"]).status_code == 403
    lr = c.post("/api/feature2/leaf-samples", json=leaf_payload, headers=hdr["agro1"])
    assert lr.status_code == 201
    assert lr.json()["most_limiting"] == "N"

    # Treatment log + verified feedback
    tr = c.post(
        "/api/feature2/treatments",
        json={"block_id": blk["id"], "applied_on": "2024-02-15", "category": "fertiliser",
              "product_name": "Urea 46%", "nutrient_focus": "N", "dose_kg_per_palm": 1.5},
        headers=hdr["field1"],
    )
    assert tr.status_code == 201

    fb = c.post(
        "/api/feature2/feedback",
        json={"block_id": blk["id"], "observed_on": "2024-04-20", "treatment_id": tr.json()["id"],
              "issue_category": "nutrient_imbalance", "action_taken": "Applied 1.5 kg/palm Urea",
              "outcome_status": "improved", "verified_yield_t_ha": 1.55, "recommendation_helpful": True},
        headers=hdr["agro1"],
    )
    assert fb.status_code == 201

    ov = c.get(f"/api/feature2/overview?estate_id={est['id']}", headers=hdr["field1"]).json()
    assert ov["kpis"]["yield_records"] == 15
    assert ov["kpis"]["leaf_samples"] == 1
    assert ov["kpis"]["treatments_logged"] == 1
    assert ov["kpis"]["feedback_verified"] == 1
    assert ov["blocks"][0]["signal_status"] == "attention"

    det = c.get(f"/api/feature2/blocks/{blk['id']}", headers=hdr["field1"]).json()
    assert len(det["yields"]) == 15
    assert len(det["treatments"]) == 1
    assert len(det["feedback"]) == 1


def test_feature2_retrain_and_activate(f2_env):
    c, _, hdr, est, blk = f2_env
    # Too few rows -> 422
    assert c.post("/api/feature2/retrain", json={"estate_id": est["id"]}, headers=hdr["admin1"]).status_code == 422

    # Populate 3 blocks x 45 months = 135 rows so causal >=12m filter has plenty for train+holdout
    b2 = c.post(f"/api/estates/{est['id']}/blocks", json={"code": "BLK-02", "planting_year": 2013, "area_ha": 22.0}, headers=hdr["admin1"]).json()
    b3 = c.post(f"/api/estates/{est['id']}/blocks", json={"code": "BLK-03", "planting_year": 2015, "area_ha": 18.0}, headers=hdr["admin1"]).json()
    for b in (blk, b2, b3):
        for i in range(45):
            yr = 2021 + (i // 12)
            mo = (i % 12) + 1
            r = c.post(
                "/api/feature2/yields",
                json={"block_id": b["id"], "year": yr, "month": mo, "yield_t_ha": 1.1 + 0.08 * (mo % 5)},
                headers=hdr["admin1"],
            )
            assert r.status_code == 201

    assert c.post("/api/feature2/retrain", json={"estate_id": est["id"]}, headers=hdr["agro1"]).status_code == 403
    rt = c.post("/api/feature2/retrain", json={"estate_id": est["id"]}, headers=hdr["admin1"])
    assert rt.status_code == 201
    cand = rt.json()
    assert cand["lifecycle"] == "candidate"

    act = c.post(f"/api/feature2/models/{cand['model_version_id']}/activate", headers=hdr["admin1"])
    assert act.status_code == 200
    assert act.json()["lifecycle"] == "active"

    # Candidate now makes next-month forecast on blocks with >=12m history
    ov = c.get(f"/api/feature2/overview?estate_id={est['id']}", headers=hdr["admin1"]).json()
    assert ov["kpis"]["forecast_ready_blocks"] == 3
    assert all(b["forecast_next_t_ha"] is not None for b in ov["blocks"])
    # Retrain stored held-out residual quantiles -> every forecast carries a real uncertainty range
    assert ov["forecast_interval"]["coverage"] == 0.9
    assert "temporal holdout" in ov["forecast_interval"]["basis"]
    for b in ov["blocks"]:
        assert b["forecast_low"] <= b["forecast_next_t_ha"] <= b["forecast_high"]


def test_import_t1_estate_creates_estate_and_is_idempotent(tmp_path):
    import zipfile
    from agrinexa import feature2_service as f2s
    base = "Long-Term Block-Level Oil Palm Productivity Datase/"
    zip_path = tmp_path / "mini_t1.zip"
    with zipfile.ZipFile(zip_path, "w") as z:
        z.writestr(base + "block_characteristics.csv", "Division_ID,Block_ID,Observed_Planting_Years,Observed_Seed_Types,Observed_Area_Ha\nDivision_A,B001,2012,PPKS,20\n")
        z.writestr(base + "productivity_monthly.csv", "Year,Month_Number,Month,Division_ID,Block_ID,Planting_Year,Plant_Age_Years,Plant_Status,Area_Ha,Productive_Palms,Palms_per_Ha,Seed_Type,Productivity_t_Ha,FFB_Production_kg,FFB_Production_t\n2022,1,Januari,Division_A,B001,2012,10,TM-Utama,20,2700,135,PPKS,1.4,28000,28\n")
        z.writestr(base + "leaf_sampling_event.csv", "Sampling_Year,KCD_Event_ID,Planting_Year,Area_Ha,N_pct,P_pct,K_pct,Ca_pct,Mg_pct,B_ppm\n2021,KCD_1,2012,20,2.5,0.16,1.0,0.6,0.25,18\n")
        z.writestr(base + "kcd_block_membership.csv", "Sampling_Year,KCD_Event_ID,Block_ID,Member_Count,Sampling_Type\n2021,KCD_1,B001,1,single-block\n")
        z.writestr(base + "soil_sampling_event.csv", "Sampling_Year,Soil_Event_ID,Reported_Planting_Year,Sand_pct,Silt_pct,Clay_pct,pH_H2O,pH_KCl,C_Organic_pct,N_Total_pct,C_N,P_Available_ppm,K_exch_me_100g,Ca_exch_me_100g,Na_exch_me_100g,Mg_exch_me_100g,JKB_me_100g,CEC_KTK_me_100g,Base_Saturation_pct,Al_exch_me_100g\n")
        z.writestr(base + "soil_block_membership.csv", "Sampling_Year,Soil_Event_ID,Division_ID,Block_ID,Member_Count,Sampling_Type\n")
    w_csv = tmp_path / "w.csv"
    w_csv.write_text("Year,Month_Number,Solar_Radiation_MJ_m2_day,Rainfall_mm_day,Relative_Humidity_pct,Temperature_C,Wind_Speed_m_s\n2022,1,18.0,250.0,88.0,26.5,0.1\n", encoding="utf-8")

    s = Settings(data_dir=tmp_path / "d", db_url=f"sqlite:///{(tmp_path / 'imp.db').as_posix()}", load_model=False)
    app = create_app(s)
    with TestClient(app):
        with app.state.sessionmaker() as db:
            u = User(username="u1", password_hash=hash_password(PW), role="admin")
            db.add(u); db.flush()
            r1 = f2s.import_t1_estate(db, u, s, t1_zip=zip_path, weather_csv=w_csv)
            assert r1["estate_name"] == "Estate 1"
            assert r1["yield_rows_added"] == 1
            r2 = f2s.import_t1_estate(db, u, s, t1_zip=zip_path, weather_csv=w_csv)
            assert r2["yield_rows_added"] == 0
            assert r2["estate_id"] == r1["estate_id"]


def test_legacy_estate_names_are_reused_not_duplicated(tmp_path):
    from sqlalchemy import func, select
    from agrinexa import feature2_service as f2s
    from agrinexa.models import Block, Estate

    s = Settings(data_dir=tmp_path / "d", db_url=f"sqlite:///{(tmp_path / 'legacy.db').as_posix()}", load_model=False)
    app = create_app(s)
    with TestClient(app):
        with app.state.sessionmaker() as db:
            legacy = Estate(name="PHC Yaligimba Estate", region="Tshopo (Yaligimba)", country="DR Congo", data_class="real")
            db.add(legacy); db.flush()
            db.add(Block(estate_id=legacy.id, code="KEEP-1")); db.commit()
            e = f2s._find_or_create_estate(db, "yaligimba", region="x", country="y")
            assert e.id == legacy.id and e.name == "Estate 2" and e.region == "Tshopo (Yaligimba)"
            assert f2s._find_or_create_estate(db, "yaligimba").id == legacy.id  # idempotent under the new name
            assert db.scalar(select(func.count(Estate.id))) == 1
            assert db.scalar(select(func.count(Block.id)).where(Block.estate_id == legacy.id)) == 1
            new = f2s._find_or_create_estate(db, "lokutu", region="Tshopo (Lokutu)", country="DR Congo")
            assert new.name == "Estate 3" and new.data_class == "real" and new.id != legacy.id


def test_upload_csv_yields_and_rejects_bad_headers(f2_env):
    c, _, hdr, est, _ = f2_env
    good_csv = b"block_code,year,month,yield_t_ha\nBLK-01,2024,1,1.42\nBLK-99,2024,2,1.55\n"
    r = c.post(
        "/api/feature2/upload-csv",
        data={"estate_id": est["id"], "kind": "yields"},
        files={"file": ("y.csv", good_csv, "text/csv")},
        headers=hdr["agro1"],
    )
    assert r.status_code == 201 or r.status_code == 200
    assert r.json()["rows_processed"] == 2
    assert r.json()["blocks_created"] == 1

    bad_csv = b"wrong_col,year\nA,2024\n"
    r_bad = c.post(
        "/api/feature2/upload-csv",
        data={"estate_id": est["id"], "kind": "yields"},
        files={"file": ("bad.csv", bad_csv, "text/csv")},
        headers=hdr["agro1"],
    )
    assert r_bad.status_code == 422

    # Leaf CSV + Treatments CSV + PATCH pending feedback outcome
    leaf_csv = b"block_code,sampled_on,n_pct,p_pct,k_pct,ca_pct,mg_pct,b_ppm\nBLK-01,2024-06-15,2.5,0.16,0.95,0.62,0.26,18\n"
    r_leaf = c.post(
        "/api/feature2/upload-csv",
        data={"estate_id": est["id"], "kind": "leaf_samples"},
        files={"file": ("leaf.csv", leaf_csv, "text/csv")},
        headers=hdr["agro1"],
    )
    assert r_leaf.status_code == 200 and r_leaf.json()["rows_processed"] == 1

    tr_csv = b"block_code,applied_on,category,product_name,nutrient_focus,dose_kg_per_palm\nBLK-01,2024-07-01,fertiliser,MOP,K,2.0\n"
    r_tr = c.post(
        "/api/feature2/upload-csv",
        data={"estate_id": est["id"], "kind": "treatments"},
        files={"file": ("tr.csv", tr_csv, "text/csv")},
        headers=hdr["agro1"],
    )
    assert r_tr.status_code == 200 and r_tr.json()["rows_processed"] == 1

    # Pending feedback -> verify via PATCH
    blk_id = c.get(f"/api/feature2/overview?estate_id={est['id']}", headers=hdr["agro1"]).json()["blocks"][0]["block_id"]
    fb = c.post(
        "/api/feature2/feedback",
        json={"block_id": blk_id, "observed_on": "2024-07-10", "issue_category": "nutrient_imbalance", "outcome_status": "pending"},
        headers=hdr["field1"],
    )
    assert fb.status_code == 201
    pf = c.patch(
        f"/api/feature2/feedback/{fb.json()['id']}",
        json={"outcome_status": "improved", "verified_yield_t_ha": 1.62, "notes": "Confirmed harvest lift"},
        headers=hdr["agro1"],
    )
    assert pf.status_code == 200 and pf.json()["outcome_status"] == "improved"


def test_csv_templates_download_and_roundtrip(f2_env):
    c, _, hdr, est, _ = f2_env
    for kind in ("yields", "leaf_samples", "treatments"):
        res = c.get(f"/api/feature2/csv-template/{kind}", headers=hdr["agro1"])
        assert res.status_code == 200
        up = c.post(
            "/api/feature2/upload-csv",
            data={"estate_id": est["id"], "kind": kind},
            files={"file": (f"{kind}.csv", res.content, "text/csv")},
            headers=hdr["agro1"],
        )
        assert up.status_code == 200 and up.json()["rows_processed"] == 1
    assert c.get("/api/feature2/csv-template/unknown", headers=hdr["agro1"]).status_code == 404


def test_export_blocks_csv(f2_env):
    c, _, hdr, est, _ = f2_env
    res = c.get(f"/api/feature2/export.csv?estate_id={est['id']}", headers=hdr["field1"])
    assert res.status_code == 200
    import csv as _csv, io as _io
    rows = list(_csv.reader(_io.StringIO(res.text.lstrip("\ufeff"))))
    assert rows[0][:3] == ["Estate", "Block", "Planted"] and "Leaf nutrients" in rows[0] and "Risk" in rows[0]
    assert "DRIS" not in res.text and "Signal" not in rows[0]          # plain English only
    blocks = c.get(f"/api/estates", headers=hdr["admin1"]).json()
    codes = sorted(b["code"] for e in blocks if e["id"] == est["id"] for b in e["blocks"])
    assert sorted(r[1] for r in rows[1:]) == codes                       # one row per block, every block


def test_export_single_block_csv(f2_env):
    c, _, hdr, est, blk = f2_env
    res = c.get(f"/api/feature2/blocks/{blk['id']}/export.csv", headers=hdr["field1"])
    assert res.status_code == 200, res.text
    assert f'agrinexa_block_{blk["code"]}.csv' in res.headers["content-disposition"]
    text = res.text.lstrip("\ufeff")
    assert text.startswith(f"Block {blk['code']}")
    for section in ("SUMMARY", "PROBLEMS FOUND", "MONTHLY HARVEST", "LEAF TESTS", "SOIL SAMPLES", "TREATMENTS",
                    "POLLINATION PHOTOS"):
        assert section in text
    other = [b for e in c.get("/api/estates", headers=hdr["admin1"]).json() if e["id"] == est["id"] for b in e["blocks"]
             if b["id"] != blk["id"]]
    if other:
        assert f"Block {other[0]['code']} -" not in text                  # only this block
    assert c.get("/api/feature2/blocks/999999/export.csv", headers=hdr["field1"]).status_code == 404
    assert c.get(f"/api/feature2/blocks/{blk['id']}/export.csv").status_code == 401


def test_annual_cohort_analytics_and_soil_summary(f2_env):
    from agrinexa.models_f2 import CohortAnnualMetric, SoilSampleRecord
    from datetime import date

    c, app, hdr, est, blk = f2_env
    with app.state.sessionmaker() as db:
        for yr, yld, fert in ((2022, 11.4, 0.9), (2023, 13.8, 1.2)):
            db.add(CohortAnnualMetric(
                estate_id=est["id"], block_id=blk["id"], year=yr, plant_age_years=yr - 2014,
                area_ha=25.0, sph=143.0, abw_kg=8.4, bunch_no_per_palm=12.1,
                yield_t_ha=yld, fert_kg_per_palm=fert, water_deficit_mm=-180.0, is_budget=False,
            ))
        db.add(SoilSampleRecord(
            estate_id=est["id"], block_id=blk["id"], sampled_on=date(2023, 5, 10),
            sampling_year=2023, event_code="SOIL_TEST_1", ph_h2o=5.25, p_avail_ppm=24.0, cec=8.1,
        ))
        db.commit()

    ov = c.get(f"/api/feature2/overview?estate_id={est['id']}", headers=hdr["field1"]).json()
    assert ov["yield_mode"] == "annual"
    assert ov["yield_unit"] == "t/Ha/yr"
    assert ov["kpis"]["soil_samples"] == 1
    assert ov["blocks"][0]["soil_latest"]["ph_h2o"] == 5.25
    assert ov["blocks"][0]["cohort_extra"]["abw_kg"] == 8.4


def test_forecast_interval_uses_recorded_errors_only():
    from agrinexa.feature2_service import _apply_interval, forecast_interval

    assert forecast_interval(None) is None
    assert forecast_interval({"split": "x"}) is None
    # Stored residual quantiles win (asymmetric, from a real holdout)
    rq = forecast_interval({"residual_quantiles": {"q05": -0.42, "q95": 0.31, "coverage": 0.9, "n": 50, "source": "h"}})
    assert (rq["low"], rq["high"], rq["coverage"]) == (-0.42, 0.31, 0.9)
    assert _apply_interval(1.5, rq) == (1.08, 1.81)
    assert _apply_interval(0.2, rq) == (0.0, 0.51)  # never below zero yield
    assert _apply_interval(None, rq) == (None, None)
    # One-sided (biased) residuals: range is extended to include the point forecast, never narrowed
    assert _apply_interval(10.0, {"low": 0.6, "high": 1.4}) == (10.0, 11.4)
    # Baseline eval_summary layout: smallest |error| threshold covering >= 80% of validation rows
    base = {"models": {"ridge_alpha_10": {"val": {"n": 504, "mae": 0.24, "within_0_30_t_ha": 0.7044, "within_0_50_t_ha": 0.8968}}}}
    iv = forecast_interval(base)
    assert (iv["low"], iv["high"], iv["coverage"]) == (-0.5, 0.5, 0.897)
    assert "89.7%" in iv["basis"]
    # PHC annual layout (no quantiles, low coverage points) -> labelled held-out MAE, coverage unknown
    phc = {"train_loocv_mae": 1.4465, "ridge_test_2023": {"n": 66, "mae": 2.6214, "within_0_30_t_ha": 0.05, "within_0_50_t_ha": 0.09}}
    iv = forecast_interval(phc)
    assert (iv["low"], iv["high"], iv["coverage"]) == (-2.6214, 2.6214, None)
    assert "MAE" in iv["basis"]


def test_annual_cohort_retrain_and_guardrails(f2_env):
    from agrinexa.models_f2 import CohortAnnualMetric

    c, app, hdr, est, blk = f2_env
    # Crisp validation: unknown estate -> 404; estate with no history -> 422 naming both sources
    assert c.post("/api/feature2/retrain", json={"estate_id": 99999}, headers=hdr["admin1"]).status_code == 404
    r = c.post("/api/feature2/retrain", json={"estate_id": est["id"]}, headers=hdr["admin1"])
    assert r.status_code == 422 and "annual cohort rows" in r.json()["detail"]

    with app.state.sessionmaker() as db:
        from agrinexa.models import Block
        blocks = [db.get(Block, blk["id"])] + [
            Block(estate_id=est["id"], code=f"C-{i:02d}", planting_year=2008 + i, area_ha=20.0 + i) for i in range(1, 12)
        ]
        db.add_all(blocks[1:])
        db.flush()
        for i, b in enumerate(blocks):
            for yr in (2021, 2022, 2023):
                db.add(CohortAnnualMetric(
                    estate_id=est["id"], block_id=b.id, year=yr, plant_age_years=yr - (b.planting_year or 2014),
                    area_ha=b.area_ha, sph=136.0 + i, abw_kg=7.5 + 0.2 * i + 0.3 * (yr - 2021),
                    bunch_no_per_palm=10.0 + 0.4 * i - 0.2 * (yr - 2021),
                    yield_t_ha=12.0 + 0.6 * i + 1.1 * (yr - 2021) + (0.4 if i % 3 == 0 else -0.2),
                    fert_kg_per_palm=0.8 + 0.05 * i, water_deficit_mm=-150.0 - 10.0 * i, is_budget=False,
                ))
        db.commit()

    rt = c.post("/api/feature2/retrain", json={"estate_id": est["id"]}, headers=hdr["admin1"])
    assert rt.status_code == 201, rt.text
    cand = rt.json()
    assert cand["mode"] == "annual" and cand["lifecycle"] == "candidate"
    assert cand["name"].startswith("feature2-annual-")
    assert "holdout 2023 (12 pairs)" in cand["metrics"]["source"]

    assert c.post(f"/api/feature2/models/{cand['model_version_id']}/activate", headers=hdr["admin1"]).status_code == 200
    ov = c.get(f"/api/feature2/overview?estate_id={est['id']}", headers=hdr["admin1"]).json()
    assert ov["yield_mode"] == "annual"
    assert ov["model"]["name"] == cand["name"]
    assert ov["forecast_interval"]["coverage"] == 0.9
    assert ov["kpis"]["forecast_ready_blocks"] == 12
    for b in ov["blocks"]:
        assert b["forecast_target"] == "2024"
        assert b["forecast_low"] <= b["forecast_next_t_ha"] <= b["forecast_high"]


def test_upload_csv_reports_line_and_column(f2_env):
    c, _, hdr, est, _ = f2_env

    def up(body: str, estate_id=None):
        return c.post(
            "/api/feature2/upload-csv",
            data={"estate_id": str(estate_id or est["id"]), "kind": "yields"},
            files={"file": ("y.csv", body.encode(), "text/csv")},
            headers=hdr["agro1"],
        )

    hdr_row = "block_code,year,month,yield_t_ha\n"
    r = up(hdr_row + "BLK-01,2025,1,1.4\nBLK-01,twenty,2,1.5\n")
    assert r.status_code == 422
    assert r.json()["detail"] == "yields CSV line 3: 'year' must be a whole number (got 'twenty')"
    r = up("block_code,year,yield_t_ha\nBLK-01,2025,1.4\n")
    assert r.status_code == 422 and "missing required column(s): month" in r.json()["detail"]
    assert up("").status_code == 422
    assert up(hdr_row + "BLK-01,2025,1,1.4\n", estate_id=99999).status_code == 404
    ok = up(hdr_row + "BLK-01,2025,1,1.4\nBLK-01,2025,13,1.5\n")
    assert ok.status_code == 200
    assert ok.json()["rows_processed"] == 1 and ok.json()["rows_skipped"] == 1


def test_ml_package_importable_in_isolated_server_process(tmp_path):
    """Regression: the server runs as `python -I -m uvicorn --app-dir app/backend`, where the repo root is not on
    sys.path; Module 2 must still import `ml.feature2` (pytest's own sys.path hid this before)."""
    import subprocess
    code = (
        "import sys; sys.path.insert(0, sys.argv[1]);"
        "from agrinexa.config import Settings; from agrinexa import feature2_service as f;"
        "f._ensure_ml_on_path(Settings(data_dir=__import__('pathlib').Path(sys.argv[2])));"
        "import ml.feature2.dris, ml.feature2.train_eval; print('ok')"
    )
    r = subprocess.run([sys.executable, "-I", "-c", code, str(ROOT / "app" / "backend"), str(tmp_path)],
                       cwd=tmp_path, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0 and r.stdout.strip() == "ok", r.stderr[-800:]


def test_estate_summary_counts(f2_env):
    c, _, hdr, est, blk = f2_env
    empty = c.get(f"/api/feature2/summary?estate_id={est['id']}", headers=hdr["field1"]).json()
    assert empty["yield_mode"] is None and empty["monthly_yield_rows"] == 0 and empty["year_from"] is None
    for yr, mo in ((2023, 11), (2024, 2)):
        assert c.post("/api/feature2/yields", json={"block_id": blk["id"], "year": yr, "month": mo, "yield_t_ha": 1.3},
                      headers=hdr["admin1"]).status_code == 201
    s = c.get(f"/api/feature2/summary?estate_id={est['id']}", headers=hdr["field1"]).json()
    assert (s["yield_mode"], s["monthly_yield_rows"], s["blocks_with_yield"], s["year_from"], s["year_to"]) == ("monthly", 2, 1, 2023, 2024)
    assert c.get("/api/feature2/summary?estate_id=99999", headers=hdr["field1"]).status_code == 404


def test_treatment_only_block_is_not_reported_on_track(f2_env):
    c, _, hdr, est, blk = f2_env
    r = c.post("/api/feature2/treatments", json={"block_id": blk["id"], "applied_on": "2025-03-01", "category": "fertiliser",
                                                 "product_name": "MOP (KCl)", "nutrient_focus": "K", "dose_kg_per_palm": 2.0},
               headers=hdr["admin1"])
    assert r.status_code == 201, r.text
    row = c.get(f"/api/feature2/overview?estate_id={est['id']}", headers=hdr["field1"]).json()["blocks"][0]
    assert row["treatments_count"] == 1
    assert (row["signal_status"], row["signal_label"]) == ("no_data", "Treatments logged; no yield or lab data")


def test_ingest_weather_upserts_month_with_roles_and_audit(f2_env):
    from agrinexa.models import AuditLog
    from agrinexa.models_f2 import EstateWeatherMonthly
    c, app, hdr, est, blk = f2_env
    body = {"estate_id": est["id"], "year": 2024, "month": 11, "rain_mm_month": 410.5, "temp_c": 26.4,
            "rh_pct": 88.0, "solar_mj_m2_day": 16.2, "source": "station-07"}
    assert c.post("/api/feature2/ingest/weather", json=body).status_code == 401
    assert c.post("/api/feature2/ingest/weather", json=body, headers=hdr["field1"]).status_code == 403
    r = c.post("/api/feature2/ingest/weather", json=body, headers=hdr["agro1"])
    assert r.status_code == 200, r.text
    assert r.json()["created"] is True and r.json()["rain_mm_month"] == 410.5
    # same month again = update, not a duplicate row; omitted fields are kept
    r2 = c.post("/api/feature2/ingest/weather", json={"estate_id": est["id"], "year": 2024, "month": 11, "rain_mm_month": 95.0},
                headers=hdr["admin1"]).json()
    assert r2["created"] is False and r2["id"] == r.json()["id"] and r2["rain_mm_month"] == 95.0 and r2["temp_c"] == 26.4
    # a new month needs temperature + solar (no invented values)
    assert c.post("/api/feature2/ingest/weather", json={"estate_id": est["id"], "year": 2024, "month": 10, "rain_mm_month": 50},
                  headers=hdr["admin1"]).status_code == 422
    assert c.post("/api/feature2/ingest/weather", json=body | {"rain_mm_month": -1}, headers=hdr["admin1"]).status_code == 422
    assert c.post("/api/feature2/ingest/weather", json=body | {"year": 2099}, headers=hdr["admin1"]).status_code == 422
    assert c.post("/api/feature2/ingest/weather", json=body | {"estate_id": 99999}, headers=hdr["admin1"]).status_code == 404
    with app.state.sessionmaker() as db:
        assert db.query(EstateWeatherMonthly).filter_by(estate_id=est["id"]).count() == 1
        assert db.query(AuditLog).filter_by(action="ingest_weather").count() == 2


def test_ingest_soil_records_sample_and_feeds_overview(f2_env):
    from agrinexa.models import AuditLog
    c, app, hdr, est, blk = f2_env
    body = {"block_id": blk["id"], "sampled_on": "2024-06-01", "ph_h2o": 4.2, "cec": 9.5, "source": "probe"}
    assert c.post("/api/feature2/ingest/soil", json=body, headers=hdr["field1"]).status_code == 403
    r = c.post("/api/feature2/ingest/soil", json=body, headers=hdr["agro1"])
    assert r.status_code == 201, r.text
    assert r.json()["ph_h2o"] == 4.2 and r.json()["block"] == "BLK-01"
    assert c.post("/api/feature2/ingest/soil", json={"block_id": blk["id"], "sampled_on": "2024-06-01"},
                  headers=hdr["agro1"]).status_code == 422  # no measurement at all
    assert c.post("/api/feature2/ingest/soil", json=body | {"ph_h2o": 14}, headers=hdr["agro1"]).status_code == 422
    assert c.post("/api/feature2/ingest/soil", json=body | {"block_id": 99999}, headers=hdr["agro1"]).status_code == 404
    det = c.get(f"/api/feature2/blocks/{blk['id']}", headers=hdr["field1"]).json()
    assert det["soil_samples"][0]["ph_h2o"] == 4.2
    with app.state.sessionmaker() as db:
        assert db.query(AuditLog).filter_by(action="ingest_soil").count() == 1
