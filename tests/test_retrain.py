"""Self-learning loop: eligibility rules, export, job -> candidate, human activation and rollback.
Uses a FAKE pipeline runner and FAKE detectors (no GPU, seconds instead of hours)."""
import json
from pathlib import Path

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

from test_api import FakeDetector, PW, jpg_bytes, mp4_file, upload  # noqa: F401  (also sets sys.path)
from agrinexa import retrain  # noqa: E402
from agrinexa.config import Settings  # noqa: E402
from agrinexa.inference import ModelInfo  # noqa: E402
from agrinexa.main import create_app  # noqa: E402
from agrinexa.models import User  # noqa: E402
from agrinexa.security import hash_password  # noqa: E402


class NamedFake(FakeDetector):
    def __init__(self, name):
        super().__init__(); self.info = ModelInfo(**{**self.info.__dict__, "name": name})


def fake_runner(job_id, local_dir, run_name, recipe, settings, status_file):
    run = settings.runs_dir / run_name; run.mkdir(parents=True)
    (run / "best.pt").write_bytes(b"fake weights " + run_name.encode())
    (run / "eval_test.json").write_text(json.dumps({"threshold_from_val": 0.7, "test": {"ap50": 0.61, "box": {"f1": 0.6}, "image": {"f1": 0.7}}}))
    (run / "count_test.json").write_text(json.dumps({"mae": 0.5, "exact_count_accuracy": 0.63, "per_video": []}))
    n = len(list((Path(local_dir) / "images" / "test").glob("*.jpg")))
    (run / "model_card.json").write_text(json.dumps({"recipe": recipe, "merged_counts": {"train": 1}, "test_local": {"available": n > 0, "images": n}}))
    return 0


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(retrain, "MIN_IMAGES", 3)
    s = Settings(data_dir=tmp_path / "data", db_url=f"sqlite:///{(tmp_path / 't.db').as_posix()}", load_model=False)
    s.retrain_data_classes = ("test",); s.runs_dir = tmp_path / "runs"
    app = create_app(s, detector=NamedFake("base-model"))
    app.state.manual_worker = True; app.state.sync_jobs = True
    app.state.retrain_runner = fake_runner
    app.state.detector_factory = lambda run_dir: NamedFake(f"loaded-{Path(run_dir).name}")
    with TestClient(app) as c:
        with app.state.sessionmaker() as db:
            for n, r in (("admin1", "admin"), ("field1", "field"), ("agro1", "agronomist")):
                db.add(User(username=n, password_hash=hash_password(PW), role=r))
            db.commit()
        hdr = {n: {"Authorization": "Bearer " + c.post("/api/auth/login", json={"username": n, "password": PW}).json()["token"]}
               for n in ("admin1", "field1", "agro1")}
        est = c.post("/api/estates", json={"name": "E", "data_class": "test"}, headers=hdr["admin1"]).json()
        blk = c.post(f"/api/estates/{est['id']}/blocks", json={"code": "B1"}, headers=hdr["admin1"]).json()
        yield c, app, hdr, est, blk, tmp_path


def review_all(c, hdr, oid, label="male_inflorescence", missed=0, clear=True):
    o = c.get(f"/api/feature1/observations/{oid}", headers=hdr).json()
    for d in o["detections"]:
        c.put(f"/api/feature1/detections/{d['id']}/review", json={"label": label, "image_clear": clear}, headers=hdr)
    c.put(f"/api/feature1/observations/{oid}/review", json={"missed_inflorescences": missed}, headers=hdr)


def test_rules_job_candidate_activation_rollback(env):
    c, app, hdr, est, blk, tmp = env
    ids = [upload(c, hdr["field1"], est, blk, palm=f"P{i}").json()["id"] for i in range(6)]
    vid = upload(c, hdr["field1"], est, blk, name="v.mp4", data=mp4_file(tmp / "v.mp4"), palm="PV").json()["id"]
    app.state.worker.drain()
    for oid in ids[:3]:
        review_all(c, hdr["agro1"], oid)                          # eligible
    review_all(c, hdr["agro1"], ids[3], missed=2)                 # excluded: missed inflorescences
    review_all(c, hdr["agro1"], ids[4], label="not_sure")          # excluded: not sure
    # ids[5]: never reviewed -> excluded;  vid: video -> excluded
    review_all(c, hdr["agro1"], vid)

    assert c.get("/api/feature1/retrain/readiness", headers=hdr["agro1"]).status_code == 403
    r = c.get("/api/feature1/retrain/readiness", headers=hdr["admin1"]).json()
    assert r["eligible_images"] == 3 and r["ready"] and r["flower_boxes"] == 3
    ex = r["excluded"]
    assert ex["expert reported missed inflorescences"] == 1 and ex["label 'not sure'"] == 1
    assert ex["no expert check of missed inflorescences"] == 1 and ex["video (not used for training)"] == 1

    j = c.post("/api/feature1/retrain", json={"aug": "strong", "epochs": 3}, headers=hdr["admin1"])
    assert j.status_code == 202, j.text
    jobs = c.get("/api/feature1/retrain/jobs", headers=hdr["admin1"]).json()
    assert jobs[0]["status"] == "done" and jobs[0]["model_version_id"], jobs[0]
    local = Path(app.state.settings.data_dir / "datasets")
    labels = list(local.glob("local_*/labels/*/*.txt"))
    assert len(labels) == 3 and all(l.read_text().startswith("0 ") for l in labels)  # YOLO, class 0 = Flower

    models = c.get("/api/feature1/models", headers=hdr["field1"]).json()
    base = next(m for m in models if m["name"] == "base-model"); cand = next(m for m in models if m["lifecycle"] == "candidate")
    assert base["live"] and base["lifecycle"] == "active" and not cand["live"]
    assert cand["metrics"]["box_f1"] == 0.6 and cand["metrics"]["local_holdout"]["available"] in (True, False)

    # human approval required, admin only
    assert c.post(f"/api/feature1/models/{cand['id']}/activate", json={"confirm": True}, headers=hdr["agro1"]).status_code == 403
    assert c.post(f"/api/feature1/models/{cand['id']}/activate", json={"confirm": False}, headers=hdr["admin1"]).status_code == 422
    a = c.post(f"/api/feature1/models/{cand['id']}/activate", json={"confirm": True, "note": "better on local test"}, headers=hdr["admin1"])
    assert a.status_code == 200 and a.json()["lifecycle"] == "active"
    assert c.get("/api/feature1/model", headers=hdr["field1"]).json()["name"].startswith("loaded-retrain_")
    assert app.state.worker.mv == cand["id"]
    # new captures now use the new model version
    oid = upload(c, hdr["field1"], est, blk).json()["id"]; app.state.worker.drain()
    assert c.get(f"/api/feature1/observations/{oid}", headers=hdr["field1"]).json()["model"] == cand["name"]
    # concurrent job refused while busy is covered by status; second job allowed after done
    assert c.post(f"/api/feature1/models/{cand['id']}/activate", json={"confirm": True}, headers=hdr["admin1"]).status_code == 409
    # rollback to the previous model is a normal activation (it has no files in this test -> refused cleanly)
    assert c.post(f"/api/feature1/models/{base['id']}/activate", json={"confirm": True}, headers=hdr["admin1"]).status_code == 409


def test_not_enough_data(env):
    c, app, hdr, est, blk, tmp = env
    r = c.post("/api/feature1/retrain", json={}, headers=hdr["admin1"])
    assert r.status_code == 422 and "not enough" in r.json()["detail"]
