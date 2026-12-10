"""4-module workflow: M1 detection + persisted Stage-2 sex (camera / Meta-glasses ingestion), M3 solution rules,
Admin / Manager / Worker roles and the M4 assignment -> worker field record -> verification -> M2 log flow.
Fake detector + fake sex classifier, isolated tmp_path databases only."""
from datetime import date, timedelta

import numpy as np
import pytest
from fastapi.testclient import TestClient

from test_api import PW, FakeDetector, jpg_bytes  # noqa: F401  (also puts app/backend on sys.path)
from agrinexa.config import Settings
from agrinexa.inference import ModelInfo
from agrinexa.main import create_app
from agrinexa.models import User
from agrinexa.models_f2 import FieldFeedbackLog, TreatmentLog
from agrinexa.security import hash_password
from agrinexa.solutions_service import block_solutions


class ZeroDetector(FakeDetector):
    def detect(self, images):
        return [(np.zeros((0, 4), np.float32), np.zeros(0, np.float32)) for _ in images]


class FakeSex:
    info = {"name": "fake-sex", "status": "beta", "classes": ["female", "male", "male_dead", "other"], "metrics": {}, "limitations": []}

    def __init__(self, top="female", prob=0.9):
        self.top, self.prob = top, prob

    def classify(self, img):
        rest = (1 - self.prob) / 3
        probs = {c: (self.prob if c == self.top else rest) for c in self.info["classes"]}
        return {"top": self.top, "top_prob": self.prob, "probs": probs, "sex": self.top, "male_prob": 0, "female_prob": 0}


def _app(tmp_path, detector, sex):
    s = Settings(data_dir=tmp_path / "data", db_url=f"sqlite:///{(tmp_path / 'w.db').as_posix()}", load_model=False,
                 weather_enabled=False)
    app = create_app(s, detector=detector)
    app.state.manual_worker = True
    app.state.sex_classifier = sex
    return app


def _login(c, app, users):
    with app.state.sessionmaker() as db:
        for n, role in users:
            db.add(User(username=n, full_name=n.title(), password_hash=hash_password(PW), role=role))
        db.commit()
    return {n: {"Authorization": "Bearer " + c.post("/api/auth/login", json={"username": n, "password": PW}).json()["token"]}
            for n, _ in users}


def _estate(c, h):
    e = c.post("/api/estates", json={"name": "W Estate", "data_class": "test"}, headers=h).json()
    b = c.post(f"/api/estates/{e['id']}/blocks", json={"code": "W01"}, headers=h).json()
    return e, b


def _send(c, h, e, b, path="/api/feature1/observations", **extra):
    data = {"estate_id": e["id"], "block_id": b["id"], **extra}
    data.setdefault("palm_tag", "P-1")
    if path.endswith("/observations"):
        data.setdefault("observed_on", date.today().isoformat())
    return c.post(path, headers=h, data=data, files={"file": ("a.jpg", jpg_bytes(), "image/jpeg")})


def test_stage2_sex_persisted_per_detection(tmp_path):
    app = _app(tmp_path, FakeDetector(), FakeSex("male", 0.8))
    with TestClient(app) as c:
        h = _login(c, app, [("adm", "admin")])["adm"]
        e, b = _estate(c, h)
        oid = _send(c, h, e, b).json()["id"]; app.state.worker.drain()
        o = c.get(f"/api/feature1/observations/{oid}", headers=h).json()
        assert o["flower_count"] == 1 and o["source"] == "upload"
        d = o["detections"][0]
        assert d["predicted_sex"] == "male" and d["predicted_sex_prob"] == pytest.approx(0.8) and d["whole_frame"] is False
        assert (o["female_count"], o["male_count"], o["male_dead_count"]) == (0, 1, 0)
        assert o["sex_ratio_female_pct"] == 0.0 and o["sex_model"] == "fake-sex"


def test_closeup_whole_frame_fallback_and_meta_glasses_ingest(tmp_path):
    app = _app(tmp_path, ZeroDetector(), FakeSex("female", 0.92))
    with TestClient(app) as c:
        h = _login(c, app, [("w1", "field")])["w1"]
        with app.state.sessionmaker() as db:  # admin creates the estate; reuse a temp admin
            db.add(User(username="adm", password_hash=hash_password(PW), role="admin")); db.commit()
        ha = {"Authorization": "Bearer " + c.post("/api/auth/login", json={"username": "adm", "password": PW}).json()["token"]}
        e, b = _estate(c, ha)
        assert _send(c, h, e, b, "/api/feature1/ingest/camera", source="upload").status_code == 422
        r = _send(c, h, e, b, "/api/feature1/ingest/camera", source="meta_glasses", device_id="glasses-07")
        assert r.status_code == 202, r.text
        app.state.worker.drain()
        o = c.get(f"/api/feature1/observations/{r.json()['id']}", headers=h).json()
        assert o["source"] == "meta_glasses" and o["device_id"] == "glasses-07" and o["observed_on"] == date.today().isoformat()
        assert o["flower_count"] == 1 and o["detections"][0]["whole_frame"] is True       # never a silent 0
        assert o["detections"][0]["predicted_sex"] == "female" and o["female_count"] == 1
        assert _send(c, h, e, b, source="drone").status_code == 422


@pytest.mark.parametrize("top,prob", [("other", 0.95), ("female", 0.55)])
def test_no_fallback_for_bunch_or_low_confidence(tmp_path, top, prob):
    app = _app(tmp_path, ZeroDetector(), FakeSex(top, prob))
    with TestClient(app) as c:
        h = _login(c, app, [("adm", "admin")])["adm"]
        e, b = _estate(c, h)
        oid = _send(c, h, e, b).json()["id"]; app.state.worker.drain()
        o = c.get(f"/api/feature1/observations/{oid}", headers=h).json()
        assert o["flower_count"] == 0 and o["detections"] == [] and o["female_count"] == 0


def test_capture_ids_are_mandatory_before_analysis(tmp_path):
    app = _app(tmp_path, FakeDetector(), FakeSex("male", 0.8))
    with TestClient(app) as c:
        h = _login(c, app, [("adm", "admin")])["adm"]
        e, b = _estate(c, h)
        cases = [({"palm_tag": ""}, "Palm ID"), ({"palm_tag": "   "}, "Palm ID"),
                 ({"source": "camera", "device_id": ""}, "Device ID"),
                 ({"source": "meta_glasses", "device_id": "  "}, "Device ID")]
        for extra, msg in cases:
            r = _send(c, h, e, b, **extra)
            assert r.status_code == 422 and msg in r.text, (extra, r.text)
        r = _send(c, h, e, b, "/api/feature1/ingest/camera", source="camera", device_id="", palm_tag="P-1")
        assert r.status_code == 422 and "Device ID" in r.text
        r = _send(c, h, e, b, "/api/feature1/ingest/camera", source="camera", device_id="cam-1", palm_tag=" ")
        assert r.status_code == 422 and "Palm ID" in r.text
        # nothing was stored or queued for the rejected requests
        assert c.get("/api/feature1/observations", headers=h).json() == []
        # the old one-off check (never saved) is retired
        assert c.post("/api/feature1/sex-classify", headers=h, files={"file": ("a.jpg", jpg_bytes(), "image/jpeg")}).status_code == 410


def test_valid_capture_saves_metadata_and_ai_results_without_manual_save(tmp_path):
    app = _app(tmp_path, FakeDetector(), FakeSex("female", 0.9))
    with TestClient(app) as c:
        h = _login(c, app, [("adm", "admin")])["adm"]
        e, b = _estate(c, h)
        r = _send(c, h, e, b, source="camera", device_id=" cam-B12 ", palm_tag="  R12-P07 ")
        assert r.status_code == 202, r.text
        oid = r.json()["id"]
        app.state.worker.drain()   # worker finishes -> results committed, no save call made
        o = c.get(f"/api/feature1/observations/{oid}", headers=h).json()
        assert o["status"] == "done" and o["palm"] == "R12-P07" and o["device_id"] == "cam-B12"
        assert o["block_id"] == b["id"] and o["estate_id"] == e["id"] and o["source"] == "camera"
        assert o["flower_count"] == len(o["detections"]) >= 1 and all(len(d["box"]) == 4 for d in o["detections"])
        assert o["female_count"] == o["flower_count"] and o["male_count"] == 0 and o["male_dead_count"] == 0
        assert o["sex_ratio_female_pct"] == 100.0
        with app.state.sessionmaker() as db:   # straight from SQLite
            from agrinexa.models import Observation
            row = db.get(Observation, oid)
            assert row.status == "done" and row.palm.tag == "R12-P07" and row.female_count == o["female_count"]
            assert len(row.detections) == o["flower_count"]
        # downstream lists and block summary see it immediately
        assert [x["id"] for x in c.get("/api/feature1/observations", headers=h).json()] == [oid]
        rows = c.get(f"/api/feature1/block-summary?estate_id={e['id']}", headers=h).json()["blocks"]
        assert next(x for x in rows if x["block_id"] == b["id"])["observations"] >= 1



def test_solution_rules_bundle_one_solution_per_team():
    today = date(2026, 12, 9)
    row = {"block_id": 1, "code": "B1", "vs_peer_pct": -15.0, "avg_12m_t_ha": 1.2,
           "leaf": {"statuses": {"N": "low", "P": "low", "K": "low", "B_ppm": "low", "Ca": "low"}, "k_pct": 0.7, "b_ppm": 11.0,
                    "sampled_on": "2026-06-01", "sampling_year": 2026, "dris_nbi": 80},
           "soil_latest": {"sampling_year": 2025, "ph_h2o": 4.1},
           "f1_pollination": {"male_tags": 1, "female_tags": 9, "sex_ratio_female_pct": 90.0, "fruit_set_pct": 60.0,
                              "last_capture": "2026-01-01"}}
    rain = {"mean_mm_month": 80.0, "months": ["2026-09", "2026-10", "2026-11"], "latest_mm": 60.0, "latest_ym": "2026-11"}
    d, s = block_solutions(row, rain, today, None, [{"category": "pest", "severity": "high"}, {"category": "nutrient", "severity": "low"}])
    codes = {x["code"] for x in d}
    assert {"low_male_ratio", "low_fruit_set", "no_recent_capture", "low_leaf_n", "low_leaf_p", "low_leaf_k", "low_leaf_b",
            "low_soil_ph", "water_deficit", "below_peer_yield", "dris_imbalance", "report_pest"} <= codes
    assert "low_leaf_ca" not in codes and "report_nutrient" not in codes   # Ca has no rule; nutrient reports are not crop health
    assert {x["group"] for x in d} == {"pollination", "nutrition", "water", "health"}
    # ONE solution per team, never one card per nutrient
    assert [x["team"] for x in s] == ["pollination", "nutrition", "field_health"]
    poll, nut, health = s
    assert poll["code"] == "assisted_pollination" and len(poll["steps"]) == 2 and "Meta-glasses" in poll["detail"]
    assert nut["code"] == "fertiliser" and nut["title"] == "Nutrient & soil fertiliser plan (N, P, K, B, lime)"
    assert [i["nutrient"] for i in nut["items"]] == ["N", "P", "K", "B", "pH"] and nut["nutrient_focus"] == "N,P,K,B"
    assert "MOP" in nut["detail"] and "GML" in nut["detail"] and nut["dose_is_indicative"] is True
    assert health["code"] == "crop_health" and health["executed_as"] == "pest_control" and "Ganoderma" in health["detail"]
    assert "EFB" in health["detail"]
    # low female ratio from the AI + stale captures, no lab data -> pollination capture + moisture only
    row2 = {"block_id": 2, "code": "B2", "f1_pollination": {"ai_male": 6, "ai_female": 4, "ai_sex_ratio_female_pct": 40.0,
                                                             "last_capture": "2026-01-01"}}
    d2, s2 = block_solutions(row2, None, today)
    assert {x["code"] for x in d2} == {"low_female_ratio", "no_recent_capture"}
    assert [(x["code"], x["team"]) for x in s2] == [("capture_inspection", "pollination"), ("moisture_conservation", "field_health")]
    assert "AI Stage-2" in next(x for x in d2 if x["code"] == "low_female_ratio")["source"]
    # too few sexed flowers -> no ratio call; no data at all -> only the capture prompt
    d3, s3 = block_solutions({"block_id": 3, "code": "B3", "f1_pollination": {"male_tags": 1, "female_tags": 2}}, None, today)
    assert [x["code"] for x in d3] == ["no_recent_capture"] and [x["code"] for x in s3] == ["capture_inspection"]


def test_wet_stress_needs_high_rain_and_humid_week():
    today = date(2026, 12, 9)
    fresh = {"block_id": 4, "code": "B4", "f1_pollination": {"last_capture": today.isoformat()}}
    wet = {"mean_mm_month": 300.0, "months": ["2026-09", "2026-10", "2026-11"], "latest_mm": 420.0, "latest_ym": "2026-11"}
    d, s = block_solutions(fresh, wet, today, {"rh_mean_pct": 90})
    assert [x["code"] for x in d] == ["wet_stress"] and "humidity 90%" in d[0]["label"]
    assert len(s) == 1 and s[0]["team"] == "field_health" and s[0]["code"] == "crop_health"
    assert "drain" in s[0]["detail"] and "rot" in s[0]["detail"] and s[0]["executed_as"] == "moisture_pruning"
    assert block_solutions(fresh, wet, today, {"rh_mean_pct": 70}) == ([], [])          # dry week -> no wet stress
    assert block_solutions(fresh, wet | {"latest_mm": 300.0}, today, {"rh_mean_pct": 95}) == ([], [])   # rain not high
    assert [x["code"] for x in block_solutions(fresh, wet, today, None)[0]] == ["wet_stress"]       # humidity unknown


def test_roles_and_task_record_flow(tmp_path):
    app = _app(tmp_path, FakeDetector(), FakeSex())
    with TestClient(app) as c:
        h = _login(c, app, [("adm", "admin"), ("mgr", "manager"), ("agr", "agronomist"), ("wk", "field")])
        # four distinct roles; the legacy stored value "field" is read as worker
        for role, label in (("manager", "Manager"), ("agronomist", "Agronomist"), ("worker", "Worker"), ("field", "Worker")):
            r = c.post("/api/users", headers=h["adm"], json={"username": f"new-{role}", "full_name": "N", "password": "longpassword-1", "role": role})
            assert r.status_code == 201, r.text
            assert r.json()["role"] == ("worker" if role == "field" else role) and r.json()["role_label"] == label
        assert c.post("/api/users", headers=h["adm"], json={"username": "bad", "password": "longpassword-1", "role": "boss"}).status_code == 422
        assert {u["role"] for u in c.get("/api/users", headers=h["adm"]).json()} == {"admin", "manager", "agronomist", "worker"}
        me = c.get("/api/auth/me", headers=h["wk"]).json()
        assert me["role"] == "worker" and me["role_label"] == "Worker"
        assert c.get("/api/auth/me", headers=h["agr"]).json()["role_label"] == "Agronomist"
        e, b = _estate(c, h["adm"])
        sol = c.get(f"/api/feature3/solutions?estate_id={e['id']}", headers=h["mgr"])
        assert sol.status_code == 200 and sol.json()["blocks"][0]["solutions"][0]["code"] == "capture_inspection"
        assert c.get(f"/api/feature2/deficits?estate_id={e['id']}", headers=h["wk"]).status_code == 200
        wk_id = c.get("/api/auth/me", headers=h["wk"]).json()["id"]
        assert c.patch(f"/api/users/{wk_id}", headers=h["adm"], json={"team": "nutrition"}).json()["team"] == "nutrition"
        body = {"estate_id": e["id"], "block_id": b["id"], "assigned_to": wk_id, "instructions": "Check palms R10-R14",
                "solution_code": "fertiliser", "solution_detail": "Apply MOP 1.5-2.5 kg/palm (nutrient: K)"}
        assert c.post("/api/feature4/tasks", headers=h["wk"], json=body).status_code == 403   # worker cannot assign
        assert c.post("/api/feature4/tasks", headers=h["agr"], json=body).status_code == 403  # agronomist verifies, not assigns
        who = c.get(f"/api/feature4/assignees?estate_id={e['id']}", headers=h["mgr"]).json()
        assert len(who) == 3 and all(u["role"] == "worker" for u in who)   # wk + new-worker + new-field only
        assert c.post("/api/feature4/tasks", headers=h["mgr"], json={**body, "assigned_to": c.get("/api/auth/me", headers=h["agr"]).json()["id"]}).status_code == 422
        assert c.post("/api/feature4/tasks", headers=h["mgr"], json={**body, "solution_code": "magic"}).status_code == 422
        t = c.post("/api/feature4/tasks", headers=h["mgr"], json=body)
        assert t.status_code == 201, t.text
        tid = t.json()["id"]; assert t.json()["solution_code"] == "fertiliser"
        mine = c.get(f"/api/feature4/tasks?estate_id={e['id']}&mine=true", headers=h["wk"]).json()
        assert [x["id"] for x in mine] == [tid]
        form = {"outcome": "solution_applied_ok", "finding_notes": "Applied MOP to 40 palms", "palms_checked": "40", "palms_affected": "12"}
        assert c.post(f"/api/feature4/tasks/{tid}/complete", headers=h["wk"], data=form).status_code == 422   # which solution?
        assert c.post(f"/api/feature4/tasks/{tid}/complete", headers=h["wk"], data={**form, "solution_executed": "dance"}).status_code == 422
        r = c.post(f"/api/feature4/tasks/{tid}/complete", headers=h["wk"], data={**form, "solution_executed": "fertiliser"},
                   files={"photo": ("p.jpg", jpg_bytes(), "image/jpeg")})
        assert r.status_code == 200, r.text
        assert r.json()["solution_executed"] == "fertiliser" and r.json()["has_photo"] is True
        assert c.post(f"/api/feature4/tasks/{tid}/verify", headers=h["wk"], json={"decision": "accept"}).status_code == 403
        v = c.post(f"/api/feature4/tasks/{tid}/verify", headers=h["agr"], json={"decision": "accept", "note": "checked"})
        assert v.status_code == 200 and v.json()["status"] == "verified" and v.json()["treatment_id"]
        with app.state.sessionmaker() as db:
            tr = db.get(TreatmentLog, v.json()["treatment_id"])
            assert tr.category == "fertiliser" and tr.nutrient_focus == "K" and f"task #{tid}" in tr.notes
            fb = db.query(FieldFeedbackLog).filter_by(treatment_id=tr.id).one()
            assert fb.issue_category == "nutrient_imbalance" and fb.outcome_status == "pending"


def test_four_role_access_matrix(tmp_path):
    """Admin / Manager / Agronomist / Worker each get their own scope (403 outside it)."""
    app = _app(tmp_path, FakeDetector(), FakeSex())
    with TestClient(app) as c:
        h = _login(c, app, [("adm", "admin"), ("mgr", "manager"), ("agr", "agronomist"), ("wk", "worker")])
        e, b = _estate(c, h["adm"])
        # users / estates: admin only
        for r in ("mgr", "agr", "wk"):
            assert c.get("/api/users", headers=h[r]).status_code == 403
        # M1 expert review queue: agronomist + admin, not manager / worker
        assert c.get("/api/feature1/review-queue", headers=h["agr"]).status_code == 200
        assert c.get("/api/feature1/review-queue", headers=h["adm"]).status_code == 200
        for r in ("mgr", "wk"):
            assert c.get("/api/feature1/review-queue", headers=h[r]).status_code == 403
        # M1 capture upload: worker + admin
        up = lambda who: _send(c, h[who], e, b)
        assert up("wk").status_code == 202 and up("mgr").status_code == 403 and up("agr").status_code == 403
        # M1 condition thresholds: agronomist + admin
        th = {"weevils_watch": 10, "weevils_risk": 3, "fruit_set_watch": 70, "fruit_set_risk": 50, "source_note": "estate agronomist"}
        assert c.put("/api/feature1/conditions/thresholds", headers=h["agr"], json=th).status_code == 200
        for r in ("mgr", "wk"):
            assert c.put("/api/feature1/conditions/thresholds", headers=h[r], json=th).status_code == 403
        # M2 leaf / DRIS lab entry: agronomist + admin
        leaf = {"block_id": b["id"], "sampled_on": date.today().isoformat(), "n_pct": 2.6, "p_pct": 0.16, "k_pct": 0.9,
                "ca_pct": 0.6, "mg_pct": 0.25, "b_ppm": 15}
        assert c.post("/api/feature2/leaf-samples", headers=h["wk"], json=leaf).status_code == 403
        assert c.post("/api/feature2/leaf-samples", headers=h["mgr"], json=leaf).status_code == 403
        assert c.post("/api/feature2/leaf-samples", headers=h["agr"], json=leaf).status_code == 201
        # M2 treatments: every role can log one
        tr = {"block_id": b["id"], "applied_on": date.today().isoformat(), "category": "fertiliser", "product_name": "MOP"}
        for r in ("adm", "mgr", "agr", "wk"):
            assert c.post("/api/feature2/treatments", headers=h[r], json=tr).status_code == 201
        # M4 rules: manager + admin
        rules = c.get("/api/feature4/rules", headers=h["wk"]).json()["rules"]
        assert c.put("/api/feature4/rules", headers=h["mgr"], json={"rules": rules}).status_code == 200
        for r in ("agr", "wk"):
            assert c.put("/api/feature4/rules", headers=h[r], json={"rules": rules}).status_code == 403
