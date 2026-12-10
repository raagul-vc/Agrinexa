"""Role landing views (Expert Inbox, Manager Priorities), M3 'Ask Agronomist', M1 smart batch auto-route and
42-block M1 coverage. All on tmp_path databases."""
import io
import zipfile
from datetime import date

import cv2
import numpy as np
from fastapi.testclient import TestClient

from test_api import FakeDetector, jpg_bytes  # noqa: F401  (also puts app/backend on sys.path)
from test_workflow import FakeSex, _app, _login
from agrinexa.m1_coverage import SamplePhoto, coverage, fill_estate
from agrinexa.models import Observation
from agrinexa.routers.feature1 import parse_route


def _estate(c, h, codes=("B001", "B002", "B005", "B012")):
    e = c.post("/api/estates", json={"name": "R Estate", "data_class": "test"}, headers=h).json()
    blocks = {code: c.post(f"/api/estates/{e['id']}/blocks", json={"code": code}, headers=h).json() for code in codes}
    return e, blocks


def _jpg(seed):
    rng = np.random.default_rng(seed)
    img = rng.integers(0, 255, (240, 160, 3), dtype=np.uint8)
    return cv2.imencode(".jpg", img)[1].tobytes()


# ---------------- M1 smart batch ----------------
def test_parse_route_patterns():
    assert parse_route("B001_R12-P07.jpg") == {"block_code": "B001", "palm_tag": "R12-P07", "device_id": None}
    assert parse_route("B005/P14.jpg") == {"block_code": "B005", "palm_tag": "P14", "device_id": None}
    assert parse_route("B012-R03-P02_glasses07.jpg") == {"block_code": "B012", "palm_tag": "R03-P02", "device_id": "glasses07"}
    assert parse_route("export/glasses-07/B5/R3P2.JPG") == {"block_code": "B005", "palm_tag": "R03-P02", "device_id": "glasses07"}
    assert parse_route("IMG_0001.jpg") == {"block_code": None, "palm_tag": None, "device_id": None}


def test_batch_ingest_routes_files_and_zip_and_saves_results(tmp_path):
    app = _app(tmp_path, FakeDetector(), FakeSex("female", 0.9))
    with TestClient(app) as c:
        h = _login(c, app, [("adm", "admin"), ("wk", "worker")])
        e, b = _estate(c, h["adm"])
        zbuf = io.BytesIO()
        with zipfile.ZipFile(zbuf, "w") as z:
            z.writestr("B005/P14.jpg", _jpg(1))
            z.writestr("B012-R03-P02_glasses07.jpg", _jpg(2))
            z.writestr("__MACOSX/B005/._P14.jpg", b"junk")
            z.writestr("readme.txt", b"ignored")
        files = [("files", ("B001_R12-P07.jpg", _jpg(3), "image/jpeg")), ("files", ("bundle.zip", zbuf.getvalue(), "application/zip"))]
        # preview tells the UI where each file goes; nothing is stored
        pv = c.post("/api/feature1/ingest/batch/preview", headers=h["wk"],
                    json={"estate_id": e["id"], "names": ["B001_R12-P07.jpg", "IMG_1.jpg"], "source": "meta_glasses"}).json()["files"]
        assert pv[0]["matched"] is False and "device ID" in pv[0]["missing"]          # glasses need a device id
        assert pv[1]["missing"][:2] == ["block", "palm ID"]
        # without a device id for meta glasses -> 422, nothing saved
        r = c.post("/api/feature1/ingest/batch", headers=h["wk"], data={"estate_id": e["id"], "source": "meta_glasses"}, files=files)
        assert r.status_code == 422 and "device ID" in r.text
        assert c.get("/api/feature1/observations", headers=h["adm"]).json() == []
        r = c.post("/api/feature1/ingest/batch", headers=h["wk"],
                   data={"estate_id": e["id"], "source": "meta_glasses", "device_id": "glasses-01"}, files=files)
        assert r.status_code == 202, r.text
        got = {o["name"]: o for o in r.json()["observations"]}
        assert r.json()["count"] == 3
        assert (got["B001_R12-P07.jpg"]["block"], got["B001_R12-P07.jpg"]["palm"], got["B001_R12-P07.jpg"]["device_id"]) == ("B001", "R12-P07", "glasses-01")
        assert (got["B005/P14.jpg"]["block"], got["B005/P14.jpg"]["palm"]) == ("B005", "P14")
        assert got["B012-R03-P02_glasses07.jpg"]["device_id"] == "glasses07"
        app.state.worker.drain()
        for o in r.json()["observations"]:
            d = c.get(f"/api/feature1/observations/{o['id']}", headers=h["adm"]).json()
            assert d["status"] == "done" and d["block"] == o["block"] and d["palm"] == o["palm"] and d["female_count"] is not None


def test_batch_rejects_unroutable_files_unless_filled_in(tmp_path):
    app = _app(tmp_path, FakeDetector(), FakeSex())
    with TestClient(app) as c:
        h = _login(c, app, [("wk", "worker"), ("adm", "admin"), ("agr", "agronomist")])
        e, b = _estate(c, h["adm"])
        files = [("files", ("IMG_0001.jpg", _jpg(5), "image/jpeg")), ("files", ("B099_P1.jpg", _jpg(6), "image/jpeg"))]
        r = c.post("/api/feature1/ingest/batch", headers=h["wk"], data={"estate_id": e["id"], "source": "upload"}, files=files)
        assert r.status_code == 422 and "IMG_0001.jpg" in r.text and "B099" in r.text
        assert c.get("/api/feature1/observations", headers=h["adm"]).json() == []
        assert c.post("/api/feature1/ingest/batch", headers=h["agr"], data={"estate_id": e["id"]}, files=files).status_code == 403
        routes = '{"IMG_0001.jpg": {"block_code": "B002", "palm_tag": "R1-P9"}, "B099_P1.jpg": {"block_code": "B001"}}'
        r = c.post("/api/feature1/ingest/batch", headers=h["wk"], data={"estate_id": e["id"], "source": "upload", "routes": routes}, files=files)
        assert r.status_code == 202, r.text
        assert sorted((o["block"], o["palm"]) for o in r.json()["observations"]) == [("B001", "P01"), ("B002", "R1-P9")]


# ---------------- M3 Ask Agronomist + role views ----------------
def test_ask_agronomist_flow_and_role_views(tmp_path):
    app = _app(tmp_path, FakeDetector(), FakeSex("female", 0.95))
    with TestClient(app) as c:
        h = _login(c, app, [("adm", "admin"), ("mgr", "manager"), ("agr", "agronomist"), ("wk", "worker")])
        e, b = _estate(c, h["adm"])
        blk = b["B001"]
        body = {"estate_id": e["id"], "block_id": blk["id"], "solution_code": "assisted_pollination",
                "solution_title": "Assisted pollination", "question": "Is this the right week for pollen spray?"}
        assert c.post("/api/feature3/consultations", headers=h["agr"], json=body).status_code == 403
        assert c.post("/api/feature3/consultations", headers=h["wk"], json=body).status_code == 403
        r = c.post("/api/feature3/consultations", headers=h["mgr"], json=body)
        assert r.status_code == 201 and r.json()["status"] == "pending" and r.json()["asked_by"] == "Mgr"
        cid = r.json()["id"]
        assert c.post("/api/feature3/consultations", headers=h["mgr"], json=body).status_code == 409   # one pending per plan
        # the agronomist sees it in the inbox; the manager sees it in priorities
        inbox = c.get(f"/api/expert/inbox?estate_id={e['id']}", headers=h["agr"])
        assert inbox.status_code == 200, inbox.text
        assert [x["id"] for x in inbox.json()["m3"]["items"]] == [cid]
        assert c.get(f"/api/expert/inbox?estate_id={e['id']}", headers=h["mgr"]).status_code == 403
        assert c.get(f"/api/manager/priorities?estate_id={e['id']}", headers=h["agr"]).status_code == 403
        # reply: only agronomist / admin, decision validated
        assert c.post(f"/api/feature3/consultations/{cid}/reply", headers=h["mgr"], json={"reply": "x"}).status_code == 403
        assert c.post(f"/api/feature3/consultations/{cid}/reply", headers=h["agr"], json={"reply": "x", "decision": "maybe"}).status_code == 422
        r = c.post(f"/api/feature3/consultations/{cid}/reply", headers=h["agr"],
                   json={"reply": "Yes - 3 rounds, 2 days apart, start Monday.", "decision": "confirmed"})
        assert r.status_code == 200 and r.json()["status"] == "answered" and r.json()["answered_by"] == "Agr"
        assert c.post(f"/api/feature3/consultations/{cid}/reply", headers=h["agr"], json={"reply": "again"}).status_code == 409
        listed = c.get(f"/api/feature3/consultations?estate_id={e['id']}&block_id={blk['id']}", headers=h["mgr"]).json()
        assert listed[0]["reply"].startswith("Yes") and listed[0]["decision"] == "confirmed"
        assert c.get(f"/api/expert/inbox?estate_id={e['id']}", headers=h["agr"]).json()["m3"]["items"] == []
        pr = c.get(f"/api/manager/priorities?estate_id={e['id']}", headers=h["mgr"]).json()
        assert pr["counts"]["answered"] == 1 and pr["consultations"][0]["id"] == cid
        # audit trail
        with app.state.sessionmaker() as db:
            from agrinexa.models import AuditLog
            acts = [a.action for a in db.query(AuditLog).all()]
        assert "ask_agronomist" in acts and "answer_consultation" in acts
        # dose confirmation is agronomist-only and persisted
        assert c.post("/api/feature3/consultations/confirm-dose", headers=h["mgr"], json={"estate_id": e["id"], "block_id": blk["id"]}).status_code == 403
        r = c.post("/api/feature3/consultations/confirm-dose", headers=h["agr"], json={"estate_id": e["id"], "block_id": blk["id"]})
        assert r.status_code == 201 and r.json()["solution_code"] == "fertiliser" and r.json()["status"] == "answered"


def test_expert_inbox_lists_m1_review_and_m4_verification(tmp_path):
    app = _app(tmp_path, FakeDetector(), FakeSex("female", 0.5))      # unsure male/female -> expert review
    with TestClient(app) as c:
        h = _login(c, app, [("adm", "admin"), ("mgr", "manager"), ("agr", "agronomist"), ("wk", "worker")])
        e, b = _estate(c, h["adm"])
        r = c.post("/api/feature1/observations", headers=h["wk"], data={"estate_id": e["id"], "block_id": b["B002"]["id"],
                   "observed_on": date.today().isoformat(), "palm_tag": "P-1"}, files={"file": ("a.jpg", jpg_bytes(), "image/jpeg")})
        oid = r.json()["id"]; app.state.worker.drain()
        inbox = c.get(f"/api/expert/inbox?estate_id={e['id']}", headers=h["agr"]).json()
        m1 = {x["observation_id"]: x for x in inbox["m1"]["items"]}
        assert oid in m1 and any("unsure" in x for x in m1[oid]["reasons"])
        # once reviewed it leaves the inbox
        c.put(f"/api/feature1/observations/{oid}/review", headers=h["agr"], json={"missed_inflorescences": 0})
        assert oid not in {x["observation_id"] for x in c.get(f"/api/expert/inbox?estate_id={e['id']}", headers=h["agr"]).json()["m1"]["items"]}
        # M4: a worker-completed task waits for verification
        uid = next(u["id"] for u in c.get("/api/users", headers=h["adm"]).json() if u["username"] == "wk")
        t = c.post("/api/feature4/tasks", headers=h["mgr"], json={"estate_id": e["id"], "block_id": b["B005"]["id"], "assigned_to": uid}).json()
        c.post(f"/api/feature4/tasks/{t['id']}/start", headers=h["wk"])
        rc = c.post(f"/api/feature4/tasks/{t['id']}/complete", headers=h["wk"], data={"outcome": "no_issue", "finding_notes": "All palms fine", "palms_checked": 10, "palms_affected": 0})
        assert rc.status_code == 200, rc.text
        inbox = c.get(f"/api/expert/inbox?estate_id={e['id']}", headers=h["agr"]).json()
        assert [x["id"] for x in inbox["m4"]["items"]] == [t["id"]] and inbox["m4"]["items"][0]["completed_by_me"] is False
        assert c.post(f"/api/feature4/tasks/{t['id']}/verify", headers=h["agr"], json={"decision": "accept"}).status_code == 200
        assert c.get(f"/api/expert/inbox?estate_id={e['id']}", headers=h["agr"]).json()["m4"]["items"] == []
        pr = c.get(f"/api/manager/priorities?estate_id={e['id']}", headers=h["mgr"]).json()
        assert set(pr) >= {"to_assign", "tasks", "reports", "consultations", "counts"}


# ---------------- 42-block M1 coverage ----------------
def test_fill_estate_covers_all_42_blocks_with_ai_results(tmp_path):
    app = _app(tmp_path, FakeDetector(), FakeSex("female", 0.9))
    with TestClient(app) as c:
        h = _login(c, app, [("adm", "admin")])
        est = c.post("/api/estates", json={"name": "Cover Estate", "data_class": "test"}, headers=h["adm"]).json()
        for i in range(1, 43):
            c.post(f"/api/estates/{est['id']}/blocks", json={"code": f"B{i:03d}"}, headers=h["adm"])
        photos = []
        for i in range(160):
            p = tmp_path / "samples" / f"s{i:03d}.jpg"; p.parent.mkdir(exist_ok=True); p.write_bytes(_jpg(100 + i))
            photos.append(SamplePhoto(p, (("female",), ("female", "male_dead"), ("male",))[i % 3]))
        sm, s = app.state.sessionmaker, app.state.settings
        rep = fill_estate(sm, s, app.state.worker.process, "Cover Estate", photos, min_sexed=2, max_per_block=3, log=lambda *_: None)
        assert rep["failed"] == 0 and not rep["short_of_photos"] and len(rep["blocks_filled"]) == 42
        with sm() as db:
            cov = coverage(db, est["id"], min_sexed=2)
            assert len(cov) == 42 and all(v["ok"] for v in cov.values())
            obs = db.query(Observation).all()
            assert all(o.status == "done" and o.palm_id and o.female_count is not None and o.data_class == "demo" for o in obs)
        # idempotent: a second run adds nothing
        assert fill_estate(sm, s, app.state.worker.process, "Cover Estate", photos, min_sexed=2, max_per_block=3, log=lambda *_: None)["added"] == 0
        # every block now has a recent capture, so M3 no longer asks for one anywhere
        sol = c.get(f"/api/feature3/solutions?estate_id={est['id']}", headers=h["adm"]).json()
        assert not any(d["code"] == "no_recent_capture" for bl in sol["blocks"] for d in bl["deficits"])
