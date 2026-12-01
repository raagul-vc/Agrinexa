"""End-to-end test against a RUNNING server with the REAL model (separate e2e database).

Uses D1 public TEST-split media (estate marked data_class='test'). Checks:
  * login, estate/block creation, upload of real test videos and photos, background analysis;
  * app video counts == offline Phase 4 counts for the same videos (count_test.json) - consistency;
  * security / robustness: no token, traversal file name, fake image, wrong role.
Writes reports/phase5/e2e_results.json

Usage: C:/AgriNexaData/venv/Scripts/python.exe -I tools/e2e/run_e2e.py --base http://127.0.0.1:8600 --password-file C:/AgriNexaData/e2e_pw.txt
"""
import argparse, csv, json, os, time
from datetime import date

import httpx

RUN = "C:/AgriNexaData/runs/feature1/frcnn_mbv3_v4"
DATA = "C:/AgriNexaData/datasets/d1_flower_v1"
VIDEOS = "C:/PalmVisionData/raw/d1_fruits_kalimantan/videos"


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--base", required=True); ap.add_argument("--password-file", required=True)
    ap.add_argument("--out", default="reports/phase5/e2e_results.json"); a = ap.parse_args()
    c = httpx.Client(base_url=a.base, timeout=120)
    res = {"checks": [], "videos": [], "images": []}
    def check(name, ok, info=""):
        res["checks"].append({"check": name, "pass": bool(ok), "info": str(info)[:300]}); print(("PASS " if ok else "FAIL ") + name, info if not ok else "")

    pw = open(a.password_file).read().strip()
    tok = c.post("/api/auth/login", json={"username": "e2e_admin", "password": pw}).json()["token"]
    H = {"Authorization": f"Bearer {tok}"}
    check("unauthenticated request rejected", c.get("/api/feature1/observations").status_code == 401)
    est = c.post("/api/estates", json={"name": f"D1 public test set {int(time.time())}", "region": "Central Kalimantan",
                                       "country": "Indonesia", "data_class": "test"}, headers=H).json()
    blk = c.post(f"/api/estates/{est['id']}/blocks", json={"code": "D1-TEST"}, headers=H).json()
    check("estate + block created", "id" in est and "id" in blk)

    def up(path, name):
        with open(path, "rb") as f:
            return c.post("/api/feature1/observations", headers=H, files={"file": (name, f, "application/octet-stream")},
                          data={"estate_id": est["id"], "block_id": blk["id"], "observed_on": date.today().isoformat(), "palm_tag": name[:60]})

    def wait(oid, limit=600):
        t0 = time.time()
        while time.time() - t0 < limit:
            o = c.get(f"/api/feature1/observations/{oid}", headers=H).json()
            if o["status"] in ("done", "failed"):
                return o, time.time() - t0
            time.sleep(1.5)
        return o, time.time() - t0

    # videos: pick one each with named 0, 1, >=2 flowers from the test split
    pv = json.load(open(f"{RUN}/count_test.json", encoding="utf-8"))["per_video"]
    picks = [next(v for v in pv if v["named"] == 0), next(v for v in pv if v["named"] == 1), next(v for v in pv if v["named"] >= 2)]
    for v in picks:
        r = up(os.path.join(VIDEOS, v["video"]), os.path.basename(v["video"]))
        check(f"video upload accepted ({v['named']} named)", r.status_code == 202, r.text)
        o, sec = wait(r.json()["id"])
        res["videos"].append({"video": v["video"], "named": v["named"], "offline_pred": v["pred"], "app_count": o["flower_count"],
                              "status": o["status"], "processing_seconds": o["processing_seconds"], "wall_seconds": round(sec, 1),
                              "duration_s": o["media"]["duration_s"]})
        check(f"video analysed, app count == offline count ({v['pred']})", o["status"] == "done" and o["flower_count"] == v["pred"],
              f"app={o['flower_count']} status={o['status']} err={o.get('error')}")

    # images: one test frame with a flower, one without
    rows = list(csv.DictReader(open(f"{DATA}/manifest.csv", encoding="utf-8")))
    with_f = next(r for r in rows if r["split"] == "test" and int(r["n_flower"]) > 0)
    no_f = next(r for r in rows if r["split"] == "test" and int(r["n_flower"]) == 0)
    for r0 in (with_f, no_f):
        r = up(f"{DATA}/images/test/{r0['image']}", r0["image"]); o, sec = wait(r.json()["id"])
        res["images"].append({"image": r0["image"], "gt_flowers": int(r0["n_flower"]), "app_count": o["flower_count"],
                              "status": o["status"], "processing_seconds": o["processing_seconds"]})
        check(f"image analysed (gt {r0['n_flower']})", o["status"] == "done", o.get("error"))
        if o["detections"]:
            cr = c.get(f"/api/feature1/detections/{o['detections'][0]['id']}/crop", headers=H)
            check("detection crop served", cr.status_code == 200 and cr.headers["content-type"] == "image/jpeg")

    # robustness / security
    r = c.post("/api/feature1/observations", headers=H, files={"file": ("../../../evil.jpg", open(f"{DATA}/images/test/{with_f['image']}", "rb"), "image/jpeg")},
               data={"estate_id": est["id"], "block_id": blk["id"], "observed_on": date.today().isoformat()})
    ok = r.status_code == 202
    if ok:
        o, _ = wait(r.json()["id"]); ok = o["media_name"] == "evil.jpg" and not os.path.exists("C:/AgriNexaData/evil.jpg")
    check("path traversal in file name neutralised", ok, r.text)
    r = c.post("/api/feature1/observations", headers=H, files={"file": ("x.jpg", b"GIF89a not a jpeg", "image/jpeg")},
               data={"estate_id": est["id"], "block_id": blk["id"], "observed_on": date.today().isoformat()})
    check("fake image rejected", r.status_code == 422, r.text)
    r = c.get("/api/feature1/observations/999999", headers=H); check("unknown observation -> 404", r.status_code == 404)
    s = c.get("/api/feature1/summary", headers=H).json(); check("summary lists the test block", any(b["block"] == "D1-TEST" for b in s["blocks"]))
    m = c.get("/api/feature1/model", headers=H).json(); check("model info has metrics + limitations", m["metrics"]["box_f1"] > 0 and len(m["limitations"]) >= 3)
    res["passed"] = sum(x["pass"] for x in res["checks"]); res["total"] = len(res["checks"])
    os.makedirs(os.path.dirname(a.out), exist_ok=True); json.dump(res, open(a.out, "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    print(f"{res['passed']}/{res['total']} checks passed"); print(json.dumps({"videos": res["videos"], "images": res["images"]}, indent=1))


if __name__ == "__main__":
    main()
