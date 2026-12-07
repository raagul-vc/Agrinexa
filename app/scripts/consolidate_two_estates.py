"""One-off, idempotent consolidation of the AgriNexa database to the 2-estate setup (Estate 1 + Estate 2).

What it does (inside ONE transaction, after a timestamped backup next to the DB):
  * Moves the Module 1 sample captures (D1 images/videos run through the evaluated best.pt detector) and their
    palms / census tags / visits / bunch records from "Demo Estate" onto the first blocks of "Estate 1"
    (B001..B004). Observations keep data_class="demo" and their notes are prefixed with a provenance line,
    so they are never mistaken for Estate 1 field captures, never used for retraining (retrain also filters on
    the observation's own data_class) and never joined to the T1 monthly yields.
  * Deletes the Demo Estate's cached daily weather (it belonged to the demo coordinates).
  * Removes "Demo Estate" and "Estate 3" (PHC Lokutu soil/fertiliser stub without any yield data) with all of
    their rows. Their sources stay on disk; Estate 3 can be re-imported explicitly via POST /api/feature2/import-phc-lokutu.

Usage:  python app/scripts/consolidate_two_estates.py --db C:/AgriNexaData/agrinexa.db [--no-backup]
"""
import argparse
import shutil
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

PROVENANCE = "[Sample D1 media analysed by best.pt; moved from Demo Estate - not an Estate 1 field capture] "
TAG_PROVENANCE = "[Sample census entry moved from Demo Estate] "
BLOCK_MAP ={"BLK-A1": "B001", "BLK-A2": "B002", "BLK-B1": "B003", "BLK-B2": "B004"}
ESTATE_TABLES = ("m2_block_yields", "m2_leaf_samples", "m2_soil_samples", "m2_weather_monthly", "m2_treatments",
                 "m2_feedback", "m2_cohort_annual", "m3_scenarios", "m4_reports", "m4_tasks", "m5_edge_nodes",
                 "weather_daily")


def _one(c, sql, *a):
    r = c.execute(sql, a).fetchone()
    return r[0] if r else None


def counts(c) -> dict:
    out = {}
    for (eid, name) in c.execute("select id, name from estates order by id").fetchall():
        row = {"blocks": _one(c, "select count(*) from blocks where estate_id=?", eid)}
        for t in ESTATE_TABLES + ("f1_observations",):
            row[t] = _one(c, f"select count(*) from {t} where estate_id=?", eid)
        row["palms"] = _one(c, "select count(*) from palms p join blocks b on b.id=p.block_id where b.estate_id=?", eid)
        row["f1_inflorescence_tags"] = _one(c, "select count(*) from f1_inflorescence_tags t join palms p on p.id=t.palm_id "
                                               "join blocks b on b.id=p.block_id where b.estate_id=?", eid)
        out[name] = row
    return out


def consolidate(db_path: Path, backup: bool = True) -> dict:
    if backup:
        dst = db_path.with_name(f"{db_path.stem}.backup-{datetime.now():%Y%m%d-%H%M%S}-pre-2estate{db_path.suffix}")
        src = sqlite3.connect(db_path); bk = sqlite3.connect(dst)
        src.backup(bk); bk.close(); src.close()
        print(f"backup: {dst}")
    c = sqlite3.connect(db_path)
    c.execute("pragma foreign_keys=OFF")
    log = []
    try:
        c.execute("begin")
        e1 = _one(c, "select id from estates where name='Estate 1'")
        demo = _one(c, "select id from estates where name='Demo Estate'")
        if demo is not None:
            if e1 is None:
                raise SystemExit("Estate 1 is missing - import T1 first; nothing changed")
            for old, new in BLOCK_MAP.items():
                ob = _one(c, "select id from blocks where estate_id=? and code=?", demo, old)
                nb = _one(c, "select id from blocks where estate_id=? and code=?", e1, new)
                if ob is None:
                    continue
                if nb is None:
                    raise SystemExit(f"Estate 1 block {new} missing; nothing changed")
                n_p = c.execute("update palms set block_id=? where block_id=?", (nb, ob)).rowcount
                n_o = c.execute("update f1_observations set estate_id=?, block_id=?, data_class='demo', "
                                "notes=? || coalesce(notes,'') where block_id=? and notes not like '[Sample D1 media%'",
                                (e1, nb, PROVENANCE, ob)).rowcount
                c.execute("update f1_observations set estate_id=?, block_id=? where block_id=?", (e1, nb, ob))
                c.execute("update f1_inflorescence_tags set notes=? || coalesce(notes,'') where notes not like '[Sample census%' "
                          "and palm_id in (select id from palms where block_id=?)", (TAG_PROVENANCE, nb))
                log.append(f"{old} -> Estate 1 / {new}: {n_p} palms, {n_o} observations")
            left = _one(c, "select count(*) from f1_observations where estate_id=?", demo)
            if left:
                raise SystemExit(f"{left} Demo Estate observations not on a mapped block; nothing changed")
        for name in ("Demo Estate", "Estate 3"):
            eid = _one(c, "select id from estates where name=?", name)
            if eid is None:
                continue
            removed = {}
            for t in ESTATE_TABLES:
                removed[t] = c.execute(f"delete from {t} where estate_id=?", (eid,)).rowcount
            # anything still hanging off this estate's blocks (palms are moved above for the demo estate)
            blocks = [r[0] for r in c.execute("select id from blocks where estate_id=?", (eid,))]
            if blocks:
                q = ",".join("?" * len(blocks))
                if _one(c, f"select count(*) from f1_observations where block_id in ({q})", *blocks):
                    raise SystemExit(f"{name} still has observations; nothing changed")
                tags = f"select t.id from f1_inflorescence_tags t join palms p on p.id=t.palm_id where p.block_id in ({q})"
                for t in ("f1_inflorescence_visits", "f1_bunch_analyses"):
                    c.execute(f"delete from {t} where tag_id in ({tags})", blocks)
                c.execute(f"delete from f1_inflorescence_tags where id in ({tags})", blocks)
                removed["palms"] = c.execute(f"delete from palms where block_id in ({q})", blocks).rowcount
            removed["blocks"] = c.execute("delete from blocks where estate_id=?", (eid,)).rowcount
            c.execute("delete from estates where id=?", (eid,))
            log.append(f"removed {name}: " + ", ".join(f"{k}={v}" for k, v in removed.items() if v))
        bad = c.execute("pragma foreign_key_check").fetchall()
        if bad:
            raise SystemExit(f"foreign key check failed: {bad[:5]}; nothing changed")
        c.execute("commit")
    except BaseException:
        c.execute("rollback")
        raise
    finally:
        res = counts(c)
        c.close()
    for line in log:
        print(line)
    return res


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--no-backup", action="store_true")
    a = ap.parse_args()
    for est, row in consolidate(Path(a.db), backup=not a.no_backup).items():
        print(est, {k: v for k, v in row.items() if v})
