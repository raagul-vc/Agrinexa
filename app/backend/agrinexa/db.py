"""Database engine / session handling (SQLAlchemy 2; SQLite in development, PostgreSQL-compatible schema)."""
from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker


class Base(DeclarativeBase):
    pass


def make_engine(url: str):
    kw = {"connect_args": {"check_same_thread": False}} if url.startswith("sqlite") else {}
    eng = create_engine(url, **kw)
    if url.startswith("sqlite"):
        @event.listens_for(eng, "connect")
        def _fk(conn, _):  # enforce foreign keys in SQLite
            conn.execute("PRAGMA foreign_keys=ON")
    return eng


MIGRATIONS = {  # table -> {column: DDL type/default}; additive only, never drops or rewrites data
    "model_versions": {"run_dir": "VARCHAR(512)", "lifecycle": "VARCHAR(12) DEFAULT 'active'", "activated_at": "DATETIME",
                       "activated_by": "INTEGER", "notes": "TEXT DEFAULT ''"},
}


def migrate(engine):
    """Add columns introduced after a database was created (create_all only creates missing tables)."""
    from sqlalchemy import inspect, text
    insp = inspect(engine)
    with engine.begin() as conn:
        for table, cols in MIGRATIONS.items():
            if not insp.has_table(table):
                continue
            have = {c["name"] for c in insp.get_columns(table)}
            for col, ddl in cols.items():
                if col not in have:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}"))


def make_sessionmaker(engine):
    return sessionmaker(bind=engine, expire_on_commit=False)
