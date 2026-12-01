"""Weather context tests with a FAKE fetcher (no network). Checks caching, archive/forecast choice, upgrade of
forecast rows, missing coordinates, switch-off and failure handling."""
from datetime import date, timedelta

from test_api import env  # noqa: F401  (also puts app/backend on sys.path - keep this import first)
from agrinexa import weather  # noqa: E402


class FakeFetch:
    def __init__(self):
        self.calls = []; self.fail = False

    def __call__(self, lat, lon, start, end, archive, api_key=""):
        self.calls.append((start, end, archive))
        if self.fail:
            raise weather.httpx.ConnectError("offline")
        n = (end - start).days + 1
        return [{"day": start + timedelta(days=i), "precipitation_mm": 10.0 if archive else 2.0, "temp_mean_c": 27.0,
                 "temp_max_c": 32.0, "rh_mean_pct": 85.0} for i in range(n)]


def test_weather_flow(env):  # noqa: F811
    c, app, hdr, est, blk, _ = env
    fake = FakeFetch(); app.state.weather_fetch = fake
    url = f"/api/weather/estates/{est['id']}"
    r = c.get(url, params={"end": date.today().isoformat()}, headers=hdr["field1"]).json()
    assert r["available"] is False and "no coordinates" in r["reason"] and fake.calls == []
    assert c.patch(f"/api/estates/{est['id']}", json={"latitude": 3.0}, headers=hdr["admin1"]).status_code == 422
    assert c.patch(f"/api/estates/{est['id']}", json={"latitude": 3.0, "longitude": 101.5}, headers=hdr["field1"]).status_code == 403
    assert c.patch(f"/api/estates/{est['id']}", json={"latitude": 3.0, "longitude": 101.5}, headers=hdr["admin1"]).status_code == 200

    # old window -> archive only, 7 days
    old = date.today() - timedelta(days=60)
    r = c.get(url, params={"end": old.isoformat()}, headers=hdr["field1"]).json()
    assert r["available"] and r["days_with_data"] == 7 and r["rain_total_mm"] == 70.0 and r["rainy_days_ge_1mm"] == 7
    assert fake.calls == [(old - timedelta(days=6), old, True)]
    c.get(url, params={"end": old.isoformat()}, headers=hdr["field1"])
    assert len(fake.calls) == 1                                            # served from cache

    # recent window -> archive part + forecast part
    fake.calls.clear()
    r = c.get(url, params={"end": date.today().isoformat(), "days": 10}, headers=hdr["field1"]).json()
    assert {a for _, _, a in fake.calls} == {True, False} and r["days_with_data"] == 10
    assert any(d["source"] == "open-meteo-forecast" for d in r["daily"])

    # a forecast row that is now old enough is upgraded to archive
    later = date.today() + timedelta(days=10)
    with app.state.sessionmaker() as db:
        from agrinexa.models import Estate
        e = db.get(Estate, est["id"])
        out = weather.get_window(db, e, date.today(), 10, app.state.settings, fetch=fake, today=later)
    assert all(d["source"] == "open-meteo-archive" for d in out["daily"])

    # future end date is clipped to today; days limit enforced
    r = c.get(url, params={"end": (date.today() + timedelta(days=5)).isoformat()}, headers=hdr["field1"]).json()
    assert r["end"] == date.today().isoformat()
    assert c.get(url, params={"end": old.isoformat(), "days": 90}, headers=hdr["field1"]).status_code == 422


def test_weather_offline_and_switched_off(env):  # noqa: F811
    c, app, hdr, est, blk, _ = env
    fake = FakeFetch(); fake.fail = True; app.state.weather_fetch = fake
    c.patch(f"/api/estates/{est['id']}", json={"latitude": 3.0, "longitude": 101.5}, headers=hdr["admin1"])
    r = c.get(f"/api/weather/estates/{est['id']}", params={"end": "2025-01-10"}, headers=hdr["field1"]).json()
    assert r["available"] is False and "could not be reached" in r["reason"]
    app.state.settings.weather_enabled = False
    r = c.get(f"/api/weather/estates/{est['id']}", params={"end": "2025-01-10"}, headers=hdr["field1"]).json()
    assert r["available"] is False and "switched off" in r["reason"]
    app.state.settings.weather_enabled = True
