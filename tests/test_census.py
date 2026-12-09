"""Field census API tests (synthetic test entries, data_class='test')."""
from datetime import date, timedelta

import pytest
from test_api import env  # noqa: F401  (fixture)

D0 = date.today() - timedelta(days=200)


def mk_tag(c, hdr, est, blk, code, sex, palm="P-9", first=D0):
    return c.post("/api/feature1/census/tags", headers=hdr, json={"estate_id": est["id"], "block_id": blk["id"], "palm_tag": palm,
                                                                  "tag_code": code, "sex": sex, "first_seen": first.isoformat()})


def test_full_census_flow(env):  # noqa: F811
    c, app, hdr, est, blk, _ = env
    m = mk_tag(c, hdr["field1"], est, blk, "M1", "male"); assert m.status_code == 201, m.text
    f = mk_tag(c, hdr["field1"], est, blk, "F1", "female").json()
    assert mk_tag(c, hdr["field1"], est, blk, "F1", "female").status_code == 409          # duplicate code on same palm
    mid = m.json()["id"]
    r = c.post(f"/api/feature1/census/tags/{mid}/visits", headers=hdr["field1"],
               json={"visit_date": (D0 + timedelta(days=10)).isoformat(), "stage": "anthesis", "spikelets_sampled": 3, "weevils_counted": 45})
    assert r.status_code == 201 and r.json()["weevils_per_spikelet"] == 15.0
    # weevil counts on a female tag are refused; female anthesis visit without counts is fine
    assert c.post(f"/api/feature1/census/tags/{f['id']}/visits", headers=hdr["field1"],
                  json={"visit_date": (D0 + timedelta(days=10)).isoformat(), "stage": "anthesis", "spikelets_sampled": 3, "weevils_counted": 4}).status_code == 422
    assert c.post(f"/api/feature1/census/tags/{f['id']}/visits", headers=hdr["agro1"],
                  json={"visit_date": (D0 + timedelta(days=10)).isoformat(), "stage": "anthesis"}).status_code == 201
    # bunch analysis: female only; fruit set computed from raw counts
    assert c.put(f"/api/feature1/census/tags/{mid}/bunch", headers=hdr["field1"],
                 json={"harvest_date": (D0 + timedelta(days=170)).isoformat(), "fertile_fruits": 1, "parthenocarpic_fruits": 1}).status_code == 422
    b = c.put(f"/api/feature1/census/tags/{f['id']}/bunch", headers=hdr["field1"],
              json={"harvest_date": (D0 + timedelta(days=170)).isoformat(), "bunch_weight_kg": 18.5,
                    "fertile_fruits": 1200, "parthenocarpic_fruits": 250, "aborted_fruits": 50})
    assert b.status_code == 200 and b.json()["bunch"]["fruit_set_pct"] == 80.0 and b.json()["status"] == "harvested"
    assert c.patch(f"/api/feature1/census/tags/{f['id']}", headers=hdr["field1"], json={"sex": "male"}).status_code == 409
    s = c.get("/api/feature1/census/summary", headers=hdr["field1"]).json()
    row = s["blocks"][0]
    assert (row["male_tags"], row["female_tags"], row["visits"]) == (1, 1, 2)
    assert row["mean_weevils_per_spikelet"] == 15.0 and row["mean_fruit_set_pct"] == 80.0
    assert s["linked_female_records"] == 1 and s["fruit_set_prediction"]["available"] is False
    csv_text = c.get("/api/feature1/census/export.csv", headers=hdr["admin1"]).text
    assert "bunch_analysis" in csv_text and "80.0" in csv_text and csv_text.count("\n") == 4
    dash = c.get("/api/feature1/dashboard", params={"estate_id": est["id"]}, headers=hdr["field1"]).json()
    assert dash["census"]["sex_ratio_female_pct"] == 50.0
    bs = c.get("/api/feature1/block-summary", params={"estate_id": est["id"]}, headers=hdr["field1"]).json()
    assert bs["blocks"][0]["sex_ratio_female_pct"] == 50.0


@pytest.mark.parametrize("payload,msg", [
    ({"visit_date": (date.today() + timedelta(days=1)).isoformat(), "stage": "anthesis"}, "future"),
    ({"visit_date": (D0 - timedelta(days=1)).isoformat(), "stage": "anthesis"}, "before"),
    ({"visit_date": D0.isoformat(), "stage": "blooming"}, "stage must be"),
])
def test_visit_validation(env, payload, msg):  # noqa: F811
    c, app, hdr, est, blk, _ = env
    t = mk_tag(c, hdr["field1"], est, blk, "M2", "male").json()
    r = c.post(f"/api/feature1/census/tags/{t['id']}/visits", headers=hdr["field1"], json=payload)
    assert r.status_code == 422 and msg in r.text


def test_census_validation_and_roles(env):  # noqa: F811
    c, app, hdr, est, blk, _ = env
    assert mk_tag(c, hdr["field1"], est, blk, "X", "hermaphrodite").status_code == 422
    assert mk_tag(c, hdr["field1"], est, blk, "X", "male", first=date.today() + timedelta(days=3)).status_code == 422
    t = mk_tag(c, hdr["field1"], est, blk, "M3", "male").json()
    # only one of the two weevil fields
    assert c.post(f"/api/feature1/census/tags/{t['id']}/visits", headers=hdr["field1"],
                  json={"visit_date": D0.isoformat(), "stage": "anthesis", "weevils_counted": 4}).status_code == 422
    assert c.get("/api/feature1/census/export.csv", headers=hdr["field1"]).status_code == 403
    assert c.get("/api/feature1/census/tags").status_code == 401
    assert c.get(f"/api/feature1/census/tags?block_id={blk['id']}", headers=hdr["agro1"]).json()[0]["tag_code"] == "M3"
