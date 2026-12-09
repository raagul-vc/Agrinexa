"""Admin command line.

  create-user <username> <role> [--full-name ...]   password from env AGRINEXA_NEW_PASSWORD or a hidden prompt
  add-estate <name> [--region ..] [--country ..] [--lat ..] [--lon ..] [--demo]
  add-block <estate name> <block code> [--planting-year ..] [--area-ha ..]
  list

Run from the project root:
  C:/AgriNexaData/venv/Scripts/python.exe -I app/scripts/manage.py create-user admin admin
"""
import argparse, getpass, os, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from sqlalchemy import select  # noqa: E402

from agrinexa.config import Settings  # noqa: E402
from agrinexa.db import Base, make_engine, make_sessionmaker  # noqa: E402
from agrinexa.deps import audit  # noqa: E402
from agrinexa.models import ROLE_ALIASES, ROLES, Block, Estate, User, normalise_role  # noqa: E402
from agrinexa.security import hash_password  # noqa: E402


def main():
    ap = argparse.ArgumentParser(); sub = ap.add_subparsers(dest="cmd", required=True)
    u = sub.add_parser("create-user"); u.add_argument("username"); u.add_argument("role", choices=ROLES + tuple(ROLE_ALIASES), type=str.lower); u.add_argument("--full-name", default="")
    e = sub.add_parser("add-estate"); e.add_argument("name"); e.add_argument("--region", default=""); e.add_argument("--country", default="")
    e.add_argument("--lat", type=float); e.add_argument("--lon", type=float)
    e.add_argument("--demo", action="store_true", help="mark as DEMO data (not a real estate)")
    b = sub.add_parser("add-block"); b.add_argument("estate"); b.add_argument("code")
    b.add_argument("--planting-year", type=int); b.add_argument("--area-ha", type=float)
    sub.add_parser("list")
    a = ap.parse_args()

    s = Settings(); s.data_dir.mkdir(parents=True, exist_ok=True)
    eng = make_engine(s.db_url); Base.metadata.create_all(eng); sm = make_sessionmaker(eng)
    with sm() as db:
        if a.cmd == "create-user":
            if db.scalar(select(User).where(User.username == a.username)):
                sys.exit(f"user {a.username} already exists")
            pw = os.getenv("AGRINEXA_NEW_PASSWORD") or getpass.getpass("Password (min 10 chars): ")
            usr = User(username=a.username, full_name=a.full_name, password_hash=hash_password(pw), role=normalise_role(a.role))
            db.add(usr); db.flush(); audit(db, None, "create_user_cli", "user", usr.id, role=a.role)
            print(f"created {a.role} user '{a.username}'")
        elif a.cmd == "add-estate":
            est = Estate(name=a.name, region=a.region, country=a.country, latitude=a.lat, longitude=a.lon,
                         data_class="demo" if a.demo else "real")
            db.add(est); db.flush(); print(f"estate {est.id} '{a.name}' ({est.data_class})")
        elif a.cmd == "add-block":
            est = db.scalar(select(Estate).where(Estate.name == a.estate))
            if est is None:
                sys.exit(f"estate '{a.estate}' not found")
            blk = Block(estate_id=est.id, code=a.code, planting_year=a.planting_year, area_ha=a.area_ha)
            db.add(blk); db.flush(); print(f"block {blk.id} '{a.code}' in '{est.name}'")
        else:
            for usr in db.scalars(select(User)):
                print("user", usr.username, usr.role, "active" if usr.active else "disabled")
            for est in db.scalars(select(Estate)):
                print("estate", est.name, est.data_class, [x.code for x in est.blocks])
        db.commit()


if __name__ == "__main__":
    main()
