"""Back up the AgriNexa database and stored media into one dated folder.

* Database: SQLite online backup API (safe while the app is running).
* Media + crops: zipped (photos/videos are already compressed, so stored without recompression).
Keeps the newest --keep backups and deletes older ones from the backup folder only.

Usage (from the project root):
  C:/AgriNexaData/venv/Scripts/python.exe -I tools/backup.py                 # default C:/AgriNexaData -> C:/AgriNexaData/backups
  C:/AgriNexaData/venv/Scripts/python.exe -I tools/backup.py --data D:/x --out E:/backups --keep 14
"""
import argparse, os, shutil, sqlite3, sys, zipfile
from datetime import datetime
from pathlib import Path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=os.getenv("AGRINEXA_DATA_DIR", "C:/AgriNexaData"))
    ap.add_argument("--out", default=None); ap.add_argument("--keep", type=int, default=10)
    a = ap.parse_args()
    data = Path(a.data); out_root = Path(a.out) if a.out else data / "backups"
    db = data / "agrinexa.db"
    if not db.exists():
        sys.exit(f"no database at {db} - nothing to back up")
    dest = out_root / datetime.now().strftime("agrinexa_%Y%m%d_%H%M%S")
    dest.mkdir(parents=True)
    with sqlite3.connect(db) as src, sqlite3.connect(dest / "agrinexa.db") as dst:
        src.backup(dst)
    n = 0
    with zipfile.ZipFile(dest / "media_and_crops.zip", "w", compression=zipfile.ZIP_STORED) as z:
        for sub in ("media", "crops"):
            for p in (data / sub).rglob("*"):
                if p.is_file():
                    z.write(p, p.relative_to(data).as_posix()); n += 1
    with sqlite3.connect(dest / "agrinexa.db") as chk:
        ok = chk.execute("PRAGMA integrity_check").fetchone()[0]
    print(f"backup written: {dest}  (db integrity: {ok}, files: {n})")
    olds = sorted(p for p in out_root.glob("agrinexa_*") if p.is_dir())
    for p in olds[:-a.keep] if a.keep > 0 else []:
        shutil.rmtree(p); print("removed old backup", p.name)
    if ok != "ok":
        sys.exit(1)


if __name__ == "__main__":
    main()
