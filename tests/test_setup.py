"""First-run setup: only possible while there are no users."""
from test_api import ROOT  # noqa: F401  (puts app/backend on sys.path)
from fastapi.testclient import TestClient  # noqa: E402

from agrinexa.config import Settings  # noqa: E402
from agrinexa.main import create_app  # noqa: E402
from test_api import FakeDetector  # noqa: E402


def test_first_admin_setup_once(tmp_path):
    s = Settings(data_dir=tmp_path / "d", db_url=f"sqlite:///{(tmp_path / 's.db').as_posix()}", load_model=False)
    app = create_app(s, detector=FakeDetector()); app.state.manual_worker = True
    with TestClient(app) as c:
        assert c.get("/api/setup/status").json() == {"needs_setup": True}
        assert c.post("/api/setup", json={"username": "boss", "password": "short"}).status_code == 422
        r = c.post("/api/setup", json={"username": "boss", "full_name": "Estate Manager", "password": "a-long-password"})
        assert r.status_code == 201 and r.json()["user"]["role"] == "admin"
        h = {"Authorization": f"Bearer {r.json()['token']}"}
        assert c.get("/api/auth/me", headers=h).json()["username"] == "boss"
        assert c.get("/api/setup/status").json() == {"needs_setup": False}
        # cannot be used again to create another admin
        assert c.post("/api/setup", json={"username": "intruder", "password": "another-long-pw"}).status_code == 409
        assert c.post("/api/auth/login", json={"username": "intruder", "password": "another-long-pw"}).status_code == 401
