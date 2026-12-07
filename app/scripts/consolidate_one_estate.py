"""One-off, idempotent consolidation of AgriNexa DB down to Estate 1 only (full-fledged Modules 1–5 estate).

Takes a timestamped SQLite backup first, deletes Estate 2 (if present) and all of its child rows
inside a single transaction, and runs PRAGMA foreign_key_check before committing.
"""
import argparse
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

from consolidate_two_estates import ESTATE_TABLES, _one, counts


def consolidate_one(db_path: Path, backup: bool = True) -> dict:
    if backup:
        dst = db_path.with_name(f"{db_path.stem}.backup-{datetime.now():%Y%m%d-%H%M%S}-pre-1estate{db_path.suffix}")
        src = sqlite3.connect(db_path)
        bk = sqlite3.connect(dst)
        src.backup(bk)
        bk.close()
        src.close()
        print(f"backup: {dst}")

    c = sqlite3.connect(db_path)
    c.execute("pragma foreign_keys=OFF")
    try:
        c.execute("begin")
        if _one(c, "select id from estates where name='Estate 1'") is None:
            raise SystemExit("Estate 1 is missing; nothing changed")
        for eid, name in c.execute("select id, name from estates where name != 'Estate 1' order by id").fetchall():
            removed = {}
            for t in ESTATE_TABLES:
                removed[t] = c.execute(f"delete from {t} where estate_id=?", (eid,)).rowcount
            blocks = [r[0] for r in c.execute("select id from blocks where estate_id=?", (eid,))]
            if blocks:
                q = ",".join("?" * len(blocks))
                removed["f1_observations"] = c.execute(f"delete from f1_observations where estate_id=? or block_id in ({q})", (eid, *blocks)).rowcount
                tags = f"select t.id from f1_inflorescence_tags t join palms p on p.id=t.palm_id where p.block_id in ({q})"
                for t in ("f1_inflorescence_visits", "f1_bunch_analyses"):
                    c.execute(f"delete from {t} where tag_id in ({tags})", blocks)
                c.execute(f"delete from f1_inflorescence_tags where id in ({tags})", blocks)
                removed["palms"] = c.execute(f"delete from palms where block_id in ({q})", blocks).rowcount
            removed["blocks"] = c.execute("delete from blocks where estate_id=?", (eid,)).rowcount
            c.execute("delete from estates where id=?", (eid,))
            print(f"removed {name}: " + ", ".join(f"{k}={v}" for k, v in removed.items() if v))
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
    return res


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--no-backup", action="store_true")
    a = ap.parse_args()
    for est, row in consolidate_one(Path(a.db), backup=not a.no_backup).items():
        print(est, {k: v for k, v in row.items() if v})
