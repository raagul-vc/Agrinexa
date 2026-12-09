"""API tests for the platform core + Feature 1. Uses a FAKE detector and synthetic test images
(data_class='test') - no plantation data, no GPU. Run: C:/AgriNexaData/venv/Scripts/python.exe -I -m pytest tests -q
"""
import io, os, sys
from datetime import date, timedelta
from pathlib import Path

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app" / "backend"))
from fastapi.testclient import TestClient  # noqa: E402

from agrinexa.config import Settings  # noqa: E402
from agrinexa.inference import ModelInfo  # noqa: E402
from agrinexa.main import create_app  # noqa: E402
from agrinexa.models import User  # noqa: E402
from agrinexa.security import hash_password  # noqa: E402

PW = "correct-horse-1"


class FakeDetector:
    """Returns one high-score box in the centre and one low-score box on every image."""
    def __init__(self):
        self.info = ModelInfo(name="fake-detector-v0", checkpoint_sha256="0" * 64,
                              settings={"image_score_threshold": 0.75, "video_stride": 2,
                                        "tracker": {"score_thr": 0.5, "iou_thr": 0.3, "min_hits": 2, "max_gap": 2}},
                              metrics={"source": "fake"}, limitations=["test"])

    def detect(self, images):
        out = []
        for im in images:
            h, w = im.shape[:2]
            out.append((np.array([[w * .3, h * .3, w * .7, h * .7], [0, 0, 20, 20]], np.float32), np.array([0.9, 0.3], np.float32)))
        return out


def jpg_bytes(w=320, h=480):
    img = np.full((h, w, 3), 120, np.uint8); cv2.circle(img, (w // 2, h // 2), 60, (40, 200, 40), -1)
    return cv2.imencode(".jpg", img)[1].tobytes()


def mp4_file(path, frames=12):
    vw = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 10, (160, 240))
    for _ in range(frames):
        vw.write(np.full((240, 160, 3), 90, np.uint8))
    vw.release()
    return path.read_bytes()


@pytest.fixture()
def env(tmp_path):
    s = Settings(data_dir=tmp_path / "data", db_url=f"sqlite:///{(tmp_path / 'test.db').as_posix()}", load_model=False)
    app = create_app(s, detector=FakeDetector())
    app.state.manual_worker = True  # process synchronously via worker.drain()
    with TestClient(app) as c:
        with app.state.sessionmaker() as db:
            for name, role in (("admin1", "admin"), ("field1", "field"), ("agro1", "agronomist")):
                db.add(User(username=name, password_hash=hash_password(PW), role=role))
            db.commit()
        tok = {n: c.post("/api/auth/login", json={"username": n, "password": PW}).json()["token"] for n in ("admin1", "field1", "agro1")}
        hdr = {n: {"Authorization": f"Bearer {t}"} for n, t in tok.items()}
        est = c.post("/api/estates", json={"name": "Test Estate", "data_class": "test"}, headers=hdr["admin1"]).json()
        blk = c.post(f"/api/estates/{est['id']}/blocks", json={"code": "T01"}, headers=hdr["admin1"]).json()
        yield c, app, hdr, est, blk, tmp_path


def upload(c, hdr, est, blk, name="a.jpg", data=None, when=None, palm="P-1"):
    return c.post("/api/feature1/observations", headers=hdr,
                  files={"file": (name, data if data is not None else jpg_bytes(), "application/octet-stream")},
                  data={"estate_id": est["id"], "block_id": blk["id"], "observed_on": (when or date.today()).isoformat(), "palm_tag": palm})


def test_health_and_auth(env):
    c, app, hdr, *_ = env
    assert c.get("/api/health").json()["model"] == "fake-detector-v0"
    assert c.post("/api/auth/login", json={"username": "admin1", "password": "wrong-password"}).status_code == 401
    assert c.get("/api/estates").status_code == 401
    assert c.get("/api/estates", headers={"Authorization": "Bearer nonsense"}).status_code == 401
    assert c.get("/api/auth/me", headers=hdr["field1"]).json()["role"] == "worker"
    assert c.post("/api/auth/logout", headers=hdr["agro1"]).status_code == 200
    assert c.get("/api/auth/me", headers=hdr["agro1"]).status_code == 401


def test_roles_enforced(env):
    c, app, hdr, est, blk, _ = env
    assert c.post("/api/estates", json={"name": "X"}, headers=hdr["field1"]).status_code == 403
    assert upload(c, hdr["agro1"], est, blk).status_code == 403          # agronomist cannot upload
    assert c.get("/api/feature1/review-queue", headers=hdr["field1"]).status_code == 403
    assert c.get("/api/feature1/export/reviews.csv", headers=hdr["field1"]).status_code == 403
    assert c.post("/api/users", json={"username": "x1", "password": "short", "role": "field"}, headers=hdr["admin1"]).status_code == 422
    assert c.post("/api/estates", json={"name": "Test Estate"}, headers=hdr["admin1"]).status_code == 409


def test_image_upload_detect_and_review(env):
    c, app, hdr, est, blk, tmp = env
    r = upload(c, hdr["field1"], est, blk); assert r.status_code == 202, r.text
    oid = r.json()["id"]
    assert c.get(f"/api/feature1/observations/{oid}", headers=hdr["field1"]).json()["status"] == "queued"
    app.state.worker.drain()
    o = c.get(f"/api/feature1/observations/{oid}", headers=hdr["field1"]).json()
    assert o["status"] == "done" and o["flower_count"] == 1          # low-score box filtered by threshold
    assert o["data_class"] == "test" and o["palm"] == "P-1" and o["model"] == "fake-detector-v0"
    det = o["detections"][0]; assert det["score"] == pytest.approx(0.9)
    crop = c.get(f"/api/feature1/detections/{det['id']}/crop", headers=hdr["agro1"])
    assert crop.status_code == 200 and cv2.imdecode(np.frombuffer(crop.content, np.uint8), 1) is not None
    assert c.get(f"/api/feature1/observations/{oid}/media", headers=hdr["field1"]).status_code == 200
    # review
    q = c.get("/api/feature1/review-queue", headers=hdr["agro1"]).json(); assert q["remaining"] == 1
    assert c.put(f"/api/feature1/detections/{det['id']}/review", json={"label": "banana"}, headers=hdr["agro1"]).status_code == 422
    assert c.put(f"/api/feature1/detections/{det['id']}/review", json={"label": "male_inflorescence", "stage": "anthesis"},
                 headers=hdr["agro1"]).status_code == 200
    assert c.put(f"/api/feature1/detections/{det['id']}/review", json={"label": "female_inflorescence"},  # update, not duplicate
                 headers=hdr["agro1"]).status_code == 200
    assert c.get("/api/feature1/review-queue", headers=hdr["agro1"]).json()["remaining"] == 0
    assert c.put(f"/api/feature1/observations/{oid}/review", json={"missed_inflorescences": 2, "verified_count": 3},
                 headers=hdr["agro1"]).status_code == 200
    o = c.get(f"/api/feature1/observations/{oid}", headers=hdr["agro1"]).json()
    assert o["detections"][0]["my_review"]["label"] == "female_inflorescence" and o["detections"][0]["review_count"] == 1
    assert o["observation_reviews"][0]["verified_count"] == 3
    csv_text = c.get("/api/feature1/export/reviews.csv", headers=hdr["admin1"]).text
    assert "female_inflorescence" in csv_text and csv_text.count("\n") == 2
    # reprocessing would discard expert work -> refused
    assert c.post(f"/api/feature1/observations/{oid}/reprocess", headers=hdr["admin1"]).status_code == 409
    s = c.get("/api/feature1/summary", headers=hdr["field1"]).json()
    assert s["blocks"][0]["flowering_structures"] == 1 and s["detections_reviewed"] == 1


def test_dashboard_and_thumbnail(env):
    c, app, hdr, est, blk, tmp = env
    ids = [upload(c, hdr["field1"], est, blk, palm=f"P-{i}").json()["id"] for i in range(3)]
    app.state.worker.drain()
    t = c.get(f"/api/feature1/observations/{ids[0]}/thumb", headers=hdr["field1"])
    assert t.status_code == 200 and t.headers["content-type"] == "image/jpeg"
    (app.state.settings.crop_dir / str(ids[1]) / "thumb.jpg").unlink()          # older data without a thumbnail
    assert c.get(f"/api/feature1/observations/{ids[1]}/thumb", headers=hdr["field1"]).status_code == 200
    d = c.get("/api/feature1/dashboard", params={"estate_id": est["id"]}, headers=hdr["field1"]).json()
    k = d["kpis"]
    assert (k["observations"], k["flowering_structures"], k["palms_observed"], k["blocks_covered"], k["pending_reviews"]) == (3, 3, 3, 1, 3)
    assert d["by_block"][0]["mean_per_observation"] == 1.0 and sum(w["observations"] for w in d["weekly"]) == 3
    assert len(d["recent"]) == 3 and d["data_classes"] == ["test"] and d["census"]["female_tags"] == 0
    assert c.get("/api/feature1/observations", params={"palm": "P-1"}, headers=hdr["field1"]).json()[0]["palm"] == "P-1"
    assert c.get("/api/feature1/dashboard", params={"estate_id": 9999}, headers=hdr["field1"]).json()["kpis"]["observations"] == 0


def test_block_summary_includes_empty_blocks(env):
    c, app, hdr, est, blk, tmp = env
    empty = c.post(f"/api/estates/{est['id']}/blocks", json={"code": "T02"}, headers=hdr["admin1"]).json()
    upload(c, hdr["field1"], est, blk); upload(c, hdr["field1"], est, blk, palm="P-2"); app.state.worker.drain()
    s = c.get("/api/feature1/block-summary", params={"estate_id": est["id"]}, headers=hdr["field1"]).json()
    by = {r["code"]: r for r in s["blocks"]}
    assert set(by) == {"T01", "T02"} and s["layout"] == "schematic"
    assert (by["T01"]["observations"], by["T01"]["inflorescences"], by["T01"]["per_observation"], by["T01"]["pending_reviews"]) == (2, 2, 1.0, 2)
    assert by["T01"]["palms_observed"] == 2 and len(by["T01"]["latest_observation_ids"]) == 2
    assert by["T02"]["observations"] == 0 and by["T02"]["inflorescences"] is None and by["T02"]["fruit_set_pct"] is None  # no data != zero
    assert c.get("/api/feature1/block-summary", params={"estate_id": 999}, headers=hdr["field1"]).status_code == 404
    old = c.get("/api/feature1/block-summary", params={"estate_id": est["id"], "days": 1}, headers=hdr["field1"]).json()
    assert {r["code"]: r["observations"] for r in old["blocks"]}["T01"] == 2


def test_video_upload(env):
    c, app, hdr, est, blk, tmp = env
    r = upload(c, hdr["field1"], est, blk, name="tree.mp4", data=mp4_file(tmp / "v.mp4"))
    assert r.status_code == 202, r.text
    app.state.worker.drain()
    o = c.get(f"/api/feature1/observations/{r.json()['id']}", headers=hdr["field1"]).json()
    assert o["status"] == "done" and o["media_kind"] == "video" and o["flower_count"] == 1, o
    assert o["detections"][0]["track_hits"] >= 2


@pytest.mark.parametrize("name,data,msg", [
    ("notes.txt", b"hello", "unsupported file type"),
    ("broken.jpg", b"\xff\xd8not really a jpeg", "not a readable image"),
    ("empty.jpg", b"", "empty"),
    ("fake.mp4", b"\x00" * 2000, "not a readable video"),
])
def test_invalid_uploads_rejected(env, name, data, msg):
    c, app, hdr, est, blk, tmp = env
    r = upload(c, hdr["field1"], est, blk, name=name, data=data)
    assert r.status_code == 422 and msg in r.json()["detail"]
    assert not any((tmp / "data" / "media").rglob("*.*"))  # rejected files are not kept


def test_context_validation(env):
    c, app, hdr, est, blk, tmp = env
    other = c.post("/api/estates", json={"name": "Other", "data_class": "test"}, headers=hdr["admin1"]).json()
    assert upload(c, hdr["field1"], other, blk).status_code == 422                       # block not in estate
    assert upload(c, hdr["field1"], est, blk, when=date.today() + timedelta(days=2)).status_code == 422
    assert c.post("/api/estates", json={"name": "Bad", "data_class": "fake"}, headers=hdr["admin1"]).status_code == 422
    assert c.post(f"/api/estates/{est['id']}/blocks", json={"code": "T01"}, headers=hdr["admin1"]).status_code == 409


def test_failed_processing_is_recorded(env):
    c, app, hdr, est, blk, tmp = env
    r = upload(c, hdr["field1"], est, blk); oid = r.json()["id"]
    app.state.worker.detector.detect = lambda images: (_ for _ in ()).throw(RuntimeError("GPU exploded"))
    app.state.worker.drain()
    o = c.get(f"/api/feature1/observations/{oid}", headers=hdr["field1"]).json()
    assert o["status"] == "failed" and "GPU exploded" in o["error"]


def test_patch_user_and_self_guard(env):
    c, app, hdr, *_ = env
    users = c.get("/api/users", headers=hdr["admin1"]).json()
    me = next(u for u in users if u["username"] == "admin1")
    field = next(u for u in users if u["username"] == "field1")
    assert c.patch(f"/api/users/{me['id']}", json={"active": False}, headers=hdr["admin1"]).status_code == 409
    assert c.patch(f"/api/users/{field['id']}", json={"active": False}, headers=hdr["admin1"]).json()["active"] is False
    assert c.get("/api/auth/me", headers=hdr["field1"]).status_code == 401
    assert c.patch(f"/api/users/{field['id']}", json={"active": True, "role": "agronomist"}, headers=hdr["admin1"]).json()["role"] == "agronomist"
    assert c.patch(f"/api/users/{field['id']}", json={"active": False}, headers=hdr["agro1"]).status_code == 403


class FakeSexClassifier:
    info = {"name": "fake-sex-v0", "status": "beta", "classes": ["female", "male", "male_dead", "other"],
            "metrics": {"source": "fake"}, "limitations": ["test"]}

    def classify(self, img):
        assert img is not None and img.ndim == 3
        return {"top": "female", "top_prob": 0.8, "probs": {"female": 0.8, "male": 0.1, "male_dead": 0.05, "other": 0.05},
                "sex": "female", "male_prob": 0.15, "female_prob": 0.8}


def test_sex_classifier_endpoints(tmp_path):
    s = Settings(data_dir=tmp_path / "data", db_url=f"sqlite:///{(tmp_path / 'test.db').as_posix()}", load_model=False)
    app = create_app(s, detector=FakeDetector())
    app.state.manual_worker = True
    with TestClient(app) as c:
        with app.state.sessionmaker() as db:
            db.add(User(username="admin1", password_hash=hash_password(PW), role="admin")); db.commit()
        hdr = {"Authorization": f"Bearer {c.post('/api/auth/login', json={'username': 'admin1', 'password': PW}).json()['token']}"}
        # not loaded -> 503, never a made-up answer
        assert c.get("/api/feature1/sex-model", headers=hdr).status_code == 503
        assert c.post("/api/feature1/sex-classify", headers=hdr, files={"file": ("a.jpg", jpg_bytes(), "image/jpeg")}).status_code == 503
        app.state.sex_classifier = FakeSexClassifier()
        assert c.get("/api/feature1/sex-model").status_code == 401
        assert c.get("/api/feature1/sex-model", headers=hdr).json()["status"] == "beta"
        r = c.post("/api/feature1/sex-classify", headers=hdr, files={"file": ("a.jpg", jpg_bytes(), "image/jpeg")})
        assert r.status_code == 200 and r.json()["sex"] == "female" and r.json()["model"] == "fake-sex-v0"
        assert c.post("/api/feature1/sex-classify", headers=hdr, files={"file": ("a.jpg", b"not an image", "image/jpeg")}).status_code == 400
        est = c.post("/api/estates", json={"name": "Test Estate", "data_class": "test"}, headers=hdr).json()
        blk = c.post(f"/api/estates/{est['id']}/blocks", json={"code": "T01"}, headers=hdr).json()
        obs = upload(c, hdr, est, blk).json()
        app.state.worker.drain()
        det = c.get(f"/api/feature1/observations/{obs['id']}", headers=hdr).json()["detections"][0]
        r = c.get(f"/api/feature1/detections/{det['id']}/sex", headers=hdr)
        assert r.status_code == 200 and r.json()["detection_id"] == det["id"] and r.json()["status"] == "beta"
        ro = c.get(f"/api/feature1/observations/{obs['id']}/sex", headers=hdr)
        assert ro.status_code == 200 and ro.json()["observation_id"] == obs["id"] and ro.json()["sex"] == "female"
        assert c.get("/api/feature1/detections/999999/sex", headers=hdr).status_code == 404


def test_login_enforces_selected_portal_role(env):
    """The sign-in page sends the chosen portal; a mismatch is refused (403) without issuing a session."""
    c, app, hdr, est, blk, _ = env
    from agrinexa.models import AuditLog, SessionToken
    with app.state.sessionmaker() as db:
        before = db.query(SessionToken).count()
    # matching portal (legacy stored "field" == Worker) and omitted portal both sign in
    r = c.post("/api/auth/login", json={"username": "field1", "password": PW, "portal_role": "worker"})
    assert r.status_code == 200 and r.json()["user"]["role"] == "worker" and r.json()["token"]
    assert c.post("/api/auth/login", json={"username": "agro1", "password": PW, "portal_role": "agronomist"}).status_code == 200
    assert c.post("/api/auth/login", json={"username": "admin1", "password": PW}).status_code == 200
    with app.state.sessionmaker() as db:
        after_ok = db.query(SessionToken).count()
    assert after_ok == before + 3
    # a worker choosing the Admin portal is refused with a clear message and no token
    r = c.post("/api/auth/login", json={"username": "field1", "password": PW, "portal_role": "admin"})
    assert r.status_code == 403 and "token" not in r.json()
    assert r.json()["detail"] == "This account is registered as Worker, not Admin. Select the Worker portal to sign in."
    r = c.post("/api/auth/login", json={"username": "agro1", "password": PW, "portal_role": "manager"})
    assert r.status_code == 403 and "registered as Agronomist, not Manager" in r.json()["detail"]
    assert c.post("/api/auth/login", json={"username": "admin1", "password": PW, "portal_role": "boss"}).status_code == 403
    # wrong password is still 401 (the portal check never reveals a role before the password is verified)
    assert c.post("/api/auth/login", json={"username": "field1", "password": "wrong-password", "portal_role": "admin"}).status_code == 401
    with app.state.sessionmaker() as db:
        assert db.query(SessionToken).count() == after_ok
        assert db.query(AuditLog).filter(AuditLog.action == "login_portal_mismatch").count() == 3
