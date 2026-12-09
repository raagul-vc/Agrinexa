"""Module 4 (Inspection Agent) API tests: priority evidence, task lifecycle and access controls.

Every test runs on an isolated tmp_path SQLite DB and tmp data dir; nothing touches C:/AgriNexaData.
"""
import sys
from datetime import date, timedelta
from pathlib import Path

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app" / "backend"))
sys.path.insert(0, str(ROOT))

from agrinexa.config import Settings  # noqa: E402
from agrinexa.main import create_app  # noqa: E402
from agrinexa.models import AuditLog, User  # noqa: E402
from agrinexa.security import hash_password  # noqa: E402

PW = "correct-horse-1"
# field1 keeps the legacy stored value "field" (normalised to worker); field2 uses the new "worker" value.
USERS = (("admin1", "admin"), ("mgr1", "manager"), ("field1", "field"), ("field2", "worker"), ("agro1", "agronomist"),
         ("agro2", "agronomist"))
TODAY = date.today()


def _png() -> bytes:
    ok, buf = cv2.imencode(".png", np.full((96, 96, 3), 120, np.uint8))
    assert ok
    return buf.tobytes()


@pytest.fixture()
def env(tmp_path):
    s = Settings(data_dir=tmp_path / "data", db_url=f"sqlite:///{(tmp_path / 'f4test.db').as_posix()}",
                 load_model=False, retrain_data_classes=("test",), weather_enabled=False)
    app = create_app(s)
    with TestClient(app) as c:
        with app.state.sessionmaker() as db:
            for name, role in USERS:
                db.add(User(username=name, password_hash=hash_password(PW), role=role))
            db.commit()
        hdr = {n: {"Authorization": "Bearer " + c.post("/api/auth/login", json={"username": n, "password": PW}).json()["token"]}
               for n, _ in USERS}
        ids = {n: c.get("/api/auth/me", headers=hdr[n]).json()["id"] for n, _ in USERS}
        est = c.post("/api/estates", json={"name": "Inspection Test Estate", "data_class": "test"}, headers=hdr["admin1"]).json()
        blocks = [c.post(f"/api/estates/{est['id']}/blocks", json={"code": code, "planting_year": 2012, "area_ha": 20.0},
                         headers=hdr["admin1"]).json() for code in ("A01", "A02", "A03")]
        yield c, app, hdr, ids, est, blocks


def _report(c, h, est, blk, severity="high", category="disease", photo=False, **kw):
    data = {"estate_id": est["id"], "block_id": blk["id"], "category": category, "severity": severity,
            "observed_on": kw.pop("observed_on", TODAY.isoformat()), "description": kw.pop("description", "basal stem rot signs"),
            "palm_tag": kw.pop("palm_tag", "P-12")}
    files = {"photo": ("p.png", _png(), "image/png")} if photo else None
    return c.post("/api/feature4/reports", data=data, files=files, headers=h)


def _prio(c, h, est):
    r = c.get(f"/api/feature4/priorities?estate_id={est['id']}", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def test_full_lifecycle_with_segregated_verification(env):
    c, app, hdr, ids, est, blocks = env
    a01 = blocks[0]
    r = _report(c, hdr["field1"], est, a01, photo=True)
    assert r.status_code == 201, r.text
    rep = r.json()
    assert rep["status"] == "open" and rep["has_photo"] and rep["data_class"] == "test"
    assert c.get(f"/api/feature4/reports/{rep['id']}/photo", headers=hdr["field2"]).status_code == 200

    p = _prio(c, hdr["field1"], est)
    top = p["blocks"][0]
    assert top["code"] == "A01" and top["score"] == 40 and top["band"] == "medium"
    assert top["reasons"][0]["key"] == "report_high" and top["reasons"][0]["module"] == 4
    assert p["m2_error"] is None and "not a trained or validated model" in p["method"]
    assert all(b["score"] == 0 and b["band"] == "none" for b in p["blocks"][1:])

    # only managers raise tasks; snapshot reasons are computed on the server
    body = {"estate_id": est["id"], "block_id": a01["id"], "assigned_to": ids["field1"]}
    assert c.post("/api/feature4/tasks", json=body, headers=hdr["field1"]).status_code == 403
    assert c.post("/api/feature4/tasks", json=body, headers=hdr["agro1"]).status_code == 403   # agronomists verify, not assign
    t = c.post("/api/feature4/tasks", json=body, headers=hdr["mgr1"])
    assert t.status_code == 201, t.text
    t = t.json()
    assert t["priority_score"] == 40 and t["reasons"][0]["key"] == "report_high"
    assert t["due_on"] == (TODAY + timedelta(days=7)).isoformat()  # medium band default
    assert [x["id"] for x in t["reports"]] == [rep["id"]] and t["reports"][0]["status"] == "linked"
    assert c.post("/api/feature4/tasks", json=body, headers=hdr["mgr1"]).status_code == 409  # one active task per block

    # a new report on the block joins the active task
    r2 = _report(c, hdr["field2"], est, a01, severity="low", category="pest").json()
    assert r2["status"] == "linked" and r2["task_id"] == t["id"]

    # only the assignee (or a manager) can act on the task
    assert c.post(f"/api/feature4/tasks/{t['id']}/start", headers=hdr["field2"]).status_code == 403
    assert c.post(f"/api/feature4/tasks/{t['id']}/start", headers=hdr["field1"]).json()["status"] == "in_progress"
    done = c.post(f"/api/feature4/tasks/{t['id']}/complete", headers=hdr["field1"],
                  data={"outcome": "issue_confirmed", "found_categories": "disease", "finding_notes": "3 palms with fruiting bodies",
                        "recommended_action": "isolate and sanitise", "palms_checked": "40", "palms_affected": "3"},
                  files={"photo": ("f.png", _png(), "image/png")})
    assert done.status_code == 200, done.text
    assert done.json()["status"] == "completed" and done.json()["has_photo"]
    assert c.get(f"/api/feature4/tasks/{t['id']}/photo", headers=hdr["agro1"]).status_code == 200

    # field users cannot verify; verification resolves the linked reports
    assert c.post(f"/api/feature4/tasks/{t['id']}/verify", json={"decision": "accept"}, headers=hdr["field2"]).status_code == 403
    v = c.post(f"/api/feature4/tasks/{t['id']}/verify", json={"decision": "accept", "note": "agreed"}, headers=hdr["agro2"])
    assert v.status_code == 200 and v.json()["status"] == "verified"
    assert {x["status"] for x in v.json()["reports"]} == {"resolved"}
    assert c.post(f"/api/feature4/tasks/{t['id']}/verify", json={"decision": "accept"}, headers=hdr["admin1"]).status_code == 409

    s = c.get(f"/api/feature4/summary?estate_id={est['id']}", headers=hdr["field1"]).json()
    assert s["tasks"]["verified"] == 1 and s["reports"]["resolved"] == 2
    assert s["hit_rate"]["judged"] == 1 and s["hit_rate"]["rate"] == 1.0
    assert s["hit_rate"]["by_signal"][0] == {"key": "report_high", "module": 4, "label": "Field report · high severity",
                                              "n": 1, "confirmed": 1, "rate": 1.0}
    p = _prio(c, hdr["field1"], est)
    a = next(b for b in p["blocks"] if b["code"] == "A01")
    assert a["score"] == 0 and a["last_inspection"]["outcome"] == "issue_confirmed" and a["active_task"] is None

    with app.state.sessionmaker() as db:
        acts = [(x.action, x.entity) for x in db.query(AuditLog).filter(AuditLog.entity.in_(("m4_task", "m4_report")))]
    for a_ in (("create", "m4_report"), ("create", "m4_task"), ("start", "m4_task"), ("complete", "m4_task"), ("verify", "m4_task")):
        assert a_ in acts


def test_completer_cannot_verify_and_reopen_requires_reason(env):
    c, app, hdr, ids, est, blocks = env
    t = c.post("/api/feature4/tasks", json={"estate_id": est["id"], "block_id": blocks[1]["id"], "assigned_to": ids["field1"],
                                           "instructions": "routine walk"}, headers=hdr["admin1"]).json()
    assert t["priority_band"] == "none" and t["due_on"] == (TODAY + timedelta(days=14)).isoformat()
    # a manager may record the finding on the worker's behalf, but then cannot verify it
    c.post(f"/api/feature4/tasks/{t['id']}/complete", headers=hdr["mgr1"],
           data={"outcome": "no_issue", "finding_notes": "walked all rows, nothing seen"})
    r = c.post(f"/api/feature4/tasks/{t['id']}/verify", json={"decision": "accept"}, headers=hdr["mgr1"])
    assert r.status_code == 403 and "different" in r.json()["detail"]
    assert c.post(f"/api/feature4/tasks/{t['id']}/verify", json={"decision": "reopen", "note": ""}, headers=hdr["agro2"]).status_code == 422
    r = c.post(f"/api/feature4/tasks/{t['id']}/verify", json={"decision": "reopen", "note": "check row 14 again"}, headers=hdr["agro2"])
    assert r.json()["status"] == "in_progress" and r.json()["reopen_count"] == 1 and r.json()["outcome"] is None
    # after a reopen the same verifier may accept the re-done work, which someone else completed
    c.post(f"/api/feature4/tasks/{t['id']}/complete", headers=hdr["field1"], data={"outcome": "no_issue", "finding_notes": "rechecked row 14"})
    assert c.post(f"/api/feature4/tasks/{t['id']}/verify", json={"decision": "accept"}, headers=hdr["agro2"]).json()["status"] == "verified"
    hr = c.get(f"/api/feature4/summary?estate_id={est['id']}", headers=hdr["agro1"]).json()["hit_rate"]
    assert hr["judged"] == 1 and hr["confirmed"] == 0 and hr["by_signal"] == []  # no evidence raised this task


def test_input_validation_and_role_controls(env):
    c, app, hdr, ids, est, blocks = env
    f = hdr["field1"]
    assert _report(c, f, est, blocks[0], observed_on=(TODAY + timedelta(days=1)).isoformat()).status_code == 422
    assert _report(c, f, est, blocks[0], observed_on=(TODAY - timedelta(days=400)).isoformat()).status_code == 422
    assert _report(c, f, est, blocks[0], severity="critical").status_code == 422
    assert _report(c, f, est, blocks[0], category="aliens").status_code == 422
    other = c.post("/api/estates", json={"name": "Other Estate", "data_class": "test"}, headers=hdr["admin1"]).json()
    assert _report(c, f, other, blocks[0]).status_code == 422  # block from a different estate
    bad = c.post("/api/feature4/reports", headers=f, files={"photo": ("v.mp4", b"0000", "video/mp4")},
                 data={"estate_id": est["id"], "block_id": blocks[0]["id"], "category": "pest", "severity": "low",
                       "observed_on": TODAY.isoformat(), "description": "rat damage"})
    assert bad.status_code == 422 and "JPG or PNG" in bad.json()["detail"]
    fake = c.post("/api/feature4/reports", headers=f, files={"photo": ("x.png", b"not an image", "image/png")},
                  data={"estate_id": est["id"], "block_id": blocks[0]["id"], "category": "pest", "severity": "low",
                        "observed_on": TODAY.isoformat(), "description": "rat damage"})
    assert fake.status_code == 422

    rep = _report(c, f, est, blocks[0]).json()
    assert c.post(f"/api/feature4/reports/{rep['id']}/dismiss", json={"reason": "duplicate"}, headers=f).status_code == 403
    body = {"estate_id": est["id"], "block_id": blocks[0]["id"], "assigned_to": ids["field1"]}
    m = hdr["mgr1"]
    assert c.post("/api/feature4/tasks", json=body | {"due_on": (TODAY - timedelta(days=1)).isoformat()}, headers=m).status_code == 422
    for not_worker in ("admin1", "mgr1", "agro1"):   # inspections go to workers only
        r = c.post("/api/feature4/tasks", json=body | {"assigned_to": ids[not_worker]}, headers=m)
        assert r.status_code == 422 and "worker" in r.json()["detail"]
    assert c.get(f"/api/feature4/assignees?estate_id={est['id']}", headers=f).status_code == 403
    assert c.get(f"/api/feature4/assignees?estate_id={est['id']}", headers=hdr["agro1"]).status_code == 403
    who = c.get(f"/api/feature4/assignees?estate_id={est['id']}", headers=m).json()
    assert {u["name"] for u in who} == {"field1", "field2"} and {u["role"] for u in who} == {"worker"}

    t = c.post("/api/feature4/tasks", json=body, headers=m).json()
    url = f"/api/feature4/tasks/{t['id']}"
    assert c.post(url + "/verify", json={"decision": "accept"}, headers=hdr["agro2"]).status_code == 409  # not completed
    assert c.post(url + "/complete", headers=f, data={"outcome": "issue_confirmed", "finding_notes": "seen"}).status_code == 422
    assert c.post(url + "/complete", headers=f, data={"outcome": "no_issue", "found_categories": "pest", "finding_notes": "x y"}).status_code == 422
    assert c.post(url + "/complete", headers=f, data={"outcome": "no_issue", "finding_notes": "ok then", "palms_checked": "2",
                                                       "palms_affected": "5"}).status_code == 422
    # cancelling needs a manager and a reason, and returns linked reports to the queue
    assert c.post(url + "/cancel", json={"reason": "rain"}, headers=f).status_code == 403
    assert c.post(url + "/cancel", json={"reason": "flooded access road"}, headers=hdr["agro1"]).status_code == 403
    cx = c.post(url + "/cancel", json={"reason": "flooded access road"}, headers=m).json()
    assert cx["status"] == "cancelled" and cx["reports"] == []
    assert c.get(f"/api/feature4/reports?estate_id={est['id']}&status=open", headers=f).json()[0]["id"] == rep["id"]
    assert c.post(url + "/start", headers=f).status_code == 409
    d = c.post(f"/api/feature4/reports/{rep['id']}/dismiss", json={"reason": "duplicate of earlier report"}, headers=m)
    assert d.json()["status"] == "dismissed"
    assert c.get("/api/feature4/priorities?estate_id=99999", headers=f).status_code == 404
    assert c.get(f"/api/feature4/export.csv?estate_id={est['id']}", headers=f).status_code == 403
    csv_text = c.get(f"/api/feature4/export.csv?estate_id={est['id']}", headers=hdr["agro1"]).text
    assert csv_text.splitlines()[0].startswith("task_id,block,status") and len(csv_text.splitlines()) == 2


def test_rules_are_validated_audited_and_change_the_queue(env):
    c, app, hdr, ids, est, blocks = env
    _report(c, hdr["field1"], est, blocks[2], severity="medium")
    assert _prio(c, hdr["field1"], est)["blocks"][0]["band"] == "medium"  # 25 points
    rules = c.get("/api/feature4/rules", headers=hdr["field1"]).json()["rules"]
    assert c.put("/api/feature4/rules", json={"rules": rules}, headers=hdr["field1"]).status_code == 403
    assert c.put("/api/feature4/rules", json={"rules": rules}, headers=hdr["agro1"]).status_code == 403
    bad = rules | {"bands": {"high": 10, "medium": 20}}
    assert c.put("/api/feature4/rules", json={"rules": bad}, headers=hdr["mgr1"]).status_code == 422
    assert c.put("/api/feature4/rules", json={"rules": rules | {"points": rules["points"] | {"leaf_low": 500}}},
                 headers=hdr["mgr1"]).status_code == 422
    new = rules | {"points": rules["points"] | {"report_medium": 60}}
    r = c.put("/api/feature4/rules", json={"rules": new}, headers=hdr["mgr1"])
    assert r.status_code == 200 and r.json()["meta"]["customised"] and r.json()["meta"]["updated_by"] == "mgr1"
    assert _prio(c, hdr["field1"], est)["blocks"][0]["band"] == "high"
    assert c.delete("/api/feature4/rules", headers=hdr["mgr1"]).json()["meta"]["customised"] is False
    with app.state.sessionmaker() as db:
        assert {x.action for x in db.query(AuditLog).filter(AuditLog.entity == "m4_rules")} == {"update", "reset"}


def test_module2_treatment_followup_signal_and_closure(env):
    c, app, hdr, ids, est, blocks = env
    b = blocks[1]
    tr = c.post("/api/feature2/treatments", headers=hdr["agro1"], json={
        "block_id": b["id"], "applied_on": (TODAY - timedelta(days=100)).isoformat(), "category": "fertiliser",
        "product_name": "MOP", "nutrient_focus": "K"})
    assert tr.status_code == 201, tr.text
    c.post("/api/feature2/treatments", headers=hdr["agro1"], json={  # too recent to follow up yet
        "block_id": blocks[2]["id"], "applied_on": (TODAY - timedelta(days=10)).isoformat(), "category": "fertiliser",
        "product_name": "MOP"})
    p = _prio(c, hdr["field1"], est)
    row = next(x for x in p["blocks"] if x["code"] == "A02")
    assert [r["key"] for r in row["reasons"]] == ["treatment_followup"] and row["reasons"][0]["module"] == 2
    assert "MOP" in row["reasons"][0]["evidence"] and row["score"] == 15 and row["band"] == "low"
    assert next(x for x in p["blocks"] if x["code"] == "A03")["score"] == 0
    fb = c.post("/api/feature2/feedback", headers=hdr["field1"], json={
        "block_id": b["id"], "observed_on": TODAY.isoformat(), "treatment_id": tr.json()["id"],
        "issue_category": "nutrient_imbalance", "outcome_status": "improved"})
    assert fb.status_code == 201, fb.text
    assert next(x for x in _prio(c, hdr["field1"], est)["blocks"] if x["code"] == "A02")["score"] == 0


def test_cooldown_suppresses_data_signals_after_a_verified_inspection(env):
    c, app, hdr, ids, est, blocks = env
    b = blocks[0]
    c.post("/api/feature2/treatments", headers=hdr["agro1"], json={
        "block_id": b["id"], "applied_on": (TODAY - timedelta(days=90)).isoformat(), "category": "fertiliser", "product_name": "Urea"})
    t = c.post("/api/feature4/tasks", json={"estate_id": est["id"], "block_id": b["id"], "assigned_to": ids["field1"]},
               headers=hdr["mgr1"]).json()
    assert t["priority_score"] == 15
    c.post(f"/api/feature4/tasks/{t['id']}/complete", headers=hdr["field1"], data={"outcome": "no_issue", "finding_notes": "palms look fine"})
    c.post(f"/api/feature4/tasks/{t['id']}/verify", json={"decision": "accept"}, headers=hdr["agro1"])
    row = next(x for x in _prio(c, hdr["field1"], est)["blocks"] if x["code"] == "A01")
    assert row["score"] == 0 and row["reasons"][0]["suppressed"].startswith("inspected and verified")
    assert row["reasons"][0]["rule_points"] == 15
    # a fresh field report still counts during the cool-down
    _report(c, hdr["field1"], est, b, severity="low")
    assert next(x for x in _prio(c, hdr["field1"], est)["blocks"] if x["code"] == "A01")["score"] == 10


def test_worker_teams_filter_assignees_and_tasks(env):
    c, app, hdr, ids, est, blocks = env
    a, m = hdr["admin1"], hdr["mgr1"]
    mk = lambda name, role, team=None: c.post("/api/users", headers=a, json={"username": name, "password": "longpassword-1",
                                                                              "role": role, **({"team": team} if team else {})})
    pol = mk("pol1", "worker", "pollination"); nut = mk("nut1", "worker", "nutrition"); hlth = mk("hlt1", "worker", "field_health")
    gen = mk("gen1", "worker", "general")
    assert pol.status_code == 201 and pol.json()["team"] == "pollination" and pol.json()["team_label"] == "Pollination team"
    assert mk("bad1", "worker", "rockets").status_code == 422
    assert mk("agr9", "agronomist", "nutrition").json()["team"] is None            # teams are for workers only
    # admin can move a worker between teams, or clear it
    assert c.patch(f"/api/users/{ids['field2']}", headers=a, json={"team": "nutrition"}).json()["team"] == "nutrition"
    assert c.patch(f"/api/users/{ids['field2']}", headers=a, json={"team": ""}).json()["team"] is None
    assert c.patch(f"/api/users/{ids['field2']}", headers=a, json={"team": "space"}).status_code == 422
    url = f"/api/feature4/assignees?estate_id={est['id']}"
    names = lambda team=None: {u["name"] for u in c.get(url + (f"&team={team}" if team else ""), headers=m).json()}
    assert names("pollination") == {"pol1"} and names("nutrition") == {"nut1"} and names("field_health") == {"hlt1"}
    assert names() == {"field1", "field2", "pol1", "nut1", "hlt1", "gen1"}         # no filter: every active worker
    assert c.get(url + "&team=rockets", headers=m).status_code == 422
    row = next(u for u in c.get(url + "&team=nutrition", headers=m).json())
    assert row["team"] == "nutrition" and row["team_label"] == "Nutrition & soil team" and row["role"] == "worker"
    # a fertiliser task belongs to the nutrition team: a pollination worker is refused, a nutrition worker accepted
    body = {"estate_id": est["id"], "block_id": blocks[0]["id"], "solution_code": "fertiliser",
            "solution_detail": "Nutrient & soil fertiliser plan (nutrients: N, K)"}
    r = c.post("/api/feature4/tasks", headers=m, json=body | {"assigned_to": pol.json()["id"]})
    assert r.status_code == 422 and "Nutrition & soil team" in r.json()["detail"]
    assert c.post("/api/feature4/tasks", headers=m, json=body | {"assigned_to": gen.json()["id"]}).status_code == 422
    t = c.post("/api/feature4/tasks", headers=m, json=body | {"assigned_to": nut.json()["id"]})
    assert t.status_code == 201 and t.json()["team"] == "nutrition" and t.json()["team_label"] == "Nutrition & soil team"
    # the same block can have one active task per team (parallel teams), but not two for the same team
    assert c.post("/api/feature4/tasks", headers=m, json=body | {"assigned_to": nut.json()["id"]}).status_code == 409
    tp = c.post("/api/feature4/tasks", headers=m, json={"estate_id": est["id"], "block_id": blocks[0]["id"], "assigned_to": pol.json()["id"],
                                                         "solution_code": "assisted_pollination", "solution_detail": "pollen spray"})
    assert tp.status_code == 201 and tp.json()["team"] == "pollination"
    # a task without a solution has no team and can go to any worker
    t2 = c.post("/api/feature4/tasks", headers=m, json={"estate_id": est["id"], "block_id": blocks[1]["id"], "assigned_to": gen.json()["id"]})
    assert t2.status_code == 201 and t2.json()["team"] is None
    # verified multi-nutrient fertiliser task -> one M2 treatment with all nutrients as focus
    tid = t.json()["id"]
    c.post(f"/api/feature4/tasks/{tid}/complete", headers={"Authorization": "Bearer " + c.post("/api/auth/login", json={
        "username": "nut1", "password": "longpassword-1"}).json()["token"]},
           data={"outcome": "solution_applied_ok", "solution_executed": "fertiliser", "finding_notes": "Applied urea and MOP"})
    v = c.post(f"/api/feature4/tasks/{tid}/verify", headers=hdr["agro1"], json={"decision": "accept"}).json()
    assert v["status"] == "verified" and v["treatment_id"]
    from agrinexa.models_f2 import TreatmentLog
    with app.state.sessionmaker() as db:
        assert db.get(TreatmentLog, v["treatment_id"]).nutrient_focus == "N+K"


def test_priority_band_agrees_with_block_solutions_high_risk(env):
    c, app, hdr, ids, est, blocks = env
    b = blocks[1]
    # several nutrients low in one leaf test -> Module 3 rates the block high risk
    r = c.post("/api/feature2/leaf-samples", headers=hdr["agro1"], json={
        "block_id": b["id"], "sampled_on": (TODAY - timedelta(days=30)).isoformat(),
        "n_pct": 1.9, "p_pct": 0.12, "k_pct": 0.6, "ca_pct": 0.5, "mg_pct": 0.15, "b_ppm": 8.0})
    assert r.status_code == 201, r.text
    sol = c.get(f"/api/feature3/solutions?estate_id={est['id']}", headers=hdr["mgr1"]).json()
    m3 = next(x for x in sol["blocks"] if x["code"] == "A02")
    assert m3["severity"] == "high"
    p = _prio(c, hdr["field1"], est)
    row = next(x for x in p["blocks"] if x["code"] == "A02")
    assert row["band"] == "high" and row["score"] >= p["rules"]["bands"]["high"]
    keys = [x["key"] for x in row["reasons"]]
    assert "leaf_low" in keys and "m3_high" in keys
    lift = next(x for x in row["reasons"] if x["key"] == "m3_high")
    assert lift["module"] == 3 and "Low leaf" in lift["evidence"]
    # blocks Module 3 does not rate high keep their plain rule score
    assert next(x for x in p["blocks"] if x["code"] == "A03")["band"] == "none"
    # the rules screen only lists editable point weights
    assert "m3_high" not in c.get("/api/feature4/rules", headers=hdr["mgr1"]).json()["signals"]
