"""Pollination condition guidance + Excel/CSV reports."""
from datetime import date, timedelta

from test_api import env, upload  # noqa: F401
from test_census import mk_tag  # noqa: E402

D = date.today() - timedelta(days=5)


def visit(c, hdr, tag_id, stage="anthesis", sp=None, wv=None):
    body = {"visit_date": D.isoformat(), "stage": stage}
    if sp is not None:
        body.update(spikelets_sampled=sp, weevils_counted=wv)
    assert c.post(f"/api/feature1/census/tags/{tag_id}/visits", headers=hdr, json=body).status_code == 201


def test_conditions_not_assessed_until_thresholds_set(env):  # noqa: F811
    c, app, hdr, est, blk, _ = env
    blk2 = c.post(f"/api/estates/{est['id']}/blocks", json={"code": "T02"}, headers=hdr["admin1"]).json()
    m = mk_tag(c, hdr["field1"], est, blk, "M1", "male", first=D - timedelta(days=1)).json(); visit(c, hdr["field1"], m["id"], sp=4, wv=20)
    m2 = mk_tag(c, hdr["field1"], est, blk2, "M9", "male", first=D - timedelta(days=1)).json(); visit(c, hdr["field1"], m2["id"], sp=5, wv=100)
    f = mk_tag(c, hdr["field1"], est, blk, "F1", "female", first=D - timedelta(days=1)).json()
    c.put(f"/api/feature1/census/tags/{f['id']}/bunch", headers=hdr["field1"],
          json={"harvest_date": D.isoformat(), "fertile_fruits": 600, "parthenocarpic_fruits": 400})

    r = c.get("/api/feature1/conditions", params={"estate_id": est["id"]}, headers=hdr["field1"]).json()
    b = {x["code"]: x for x in r["blocks"]}
    assert b["T01"]["factors"]["weevils_per_spikelet"]["value"] == 5.0 and b["T02"]["factors"]["weevils_per_spikelet"]["value"] == 20.0
    assert b["T01"]["factors"]["fruit_set_pct"]["value"] == 60.0 and b["T01"]["factors"]["male_at_anthesis"]["value"] == 1
    assert b["T01"]["factors"]["female_sex_ratio_pct"]["value"] == 50.0 and b["T01"]["factors"]["female_sex_ratio_pct"]["status"] == "context"
    assert b["T01"]["factors"]["weevils_per_spikelet"]["status"] == "not_assessed"           # no invented threshold
    assert b["T01"]["overall"] == "not_assessed" and r["thresholds_meta"]["set"] is False
    assert b["T01"]["factors"]["weevils_per_spikelet"]["estate_median"] == 12.5                # relative view always works
    assert b["T01"]["factors"]["weevils_per_spikelet"]["vs_median_pct"] == -60
    assert "Not a prediction" in r["wording"]

    # only agronomist/admin can set thresholds; order validated
    th = {"weevils_watch": 10, "weevils_risk": 3, "fruit_set_watch": 70, "fruit_set_risk": 50, "source_note": "estate agronomist 2026"}
    assert c.put("/api/feature1/conditions/thresholds", json=th, headers=hdr["field1"]).status_code == 403
    assert c.put("/api/feature1/conditions/thresholds", json={**th, "weevils_risk": 15}, headers=hdr["agro1"]).status_code == 422
    assert c.put("/api/feature1/conditions/thresholds", json=th, headers=hdr["agro1"]).status_code == 200
    r = c.get("/api/feature1/conditions", params={"estate_id": est["id"]}, headers=hdr["field1"]).json()
    b = {x["code"]: x for x in r["blocks"]}
    assert b["T01"]["factors"]["weevils_per_spikelet"]["status"] == "watch"   # 5 < 10, not < 3
    assert b["T01"]["factors"]["fruit_set_pct"]["status"] == "watch"          # 60 < 70, not < 50
    assert b["T02"]["factors"]["weevils_per_spikelet"]["status"] == "ok" and b["T01"]["overall"] == "watch"
    assert b["T02"]["factors"]["fruit_set_pct"]["status"] == "no_data"


def test_csv_reports(env):  # noqa: F811
    c, app, hdr, est, blk, _ = env
    upload(c, hdr["field1"], est, blk); app.state.worker.drain()
    r = c.get("/api/feature1/reports/blocks.csv", params={"estate_id": est["id"]}, headers=hdr["field1"])
    assert r.status_code == 200 and r.text.startswith("﻿estate,") and "T01" in r.text
    assert r.text.splitlines()[0].endswith("female_sex_ratio_pct")
    row = r.text.splitlines()[1].split(",")
    assert row[2] == "T01" and row[5] == "1" and row[6] == "1"
    r = c.get("/api/feature1/reports/captures.csv", params={"estate_id": est["id"]}, headers=hdr["field1"])
    assert r.status_code == 200 and r.text.count("\n") == 2 and "fake-detector-v0" in r.text
    assert c.get("/api/feature1/reports/blocks.csv", params={"estate_id": 999}, headers=hdr["field1"]).status_code == 404
    assert c.get("/api/feature1/reports/blocks.csv", params={"estate_id": est["id"]}).status_code == 401
