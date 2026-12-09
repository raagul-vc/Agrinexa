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
    "users": {"team": "VARCHAR(32)"},
    "f1_observations": {"source": "VARCHAR(16) DEFAULT 'upload'", "device_id": "VARCHAR(64) DEFAULT ''",
                        "female_count": "INTEGER", "male_count": "INTEGER", "male_dead_count": "INTEGER",
                        "sex_model": "VARCHAR(80)"},
    "f1_detections": {"predicted_sex": "VARCHAR(12)", "predicted_sex_prob": "FLOAT", "whole_frame": "BOOLEAN DEFAULT 0"},
    "m4_tasks": {"solution_code": "VARCHAR(24) DEFAULT ''", "solution_detail": "TEXT DEFAULT ''",
                 "solution_executed": "VARCHAR(24)", "treatment_id": "INTEGER",
                 "team": "VARCHAR(32)"},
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
        # Idempotently create declared indexes on Module 2 tables that predate them (create_all skips
        # existing tables). Unique constraints are declared on the models and created with each table.
        for table in Base.metadata.sorted_tables:
            if table.name.startswith("m2_") and insp.has_table(table.name):
                for idx in table.indexes:
                    idx.create(conn, checkfirst=True)


def make_sessionmaker(engine):
    return sessionmaker(bind=engine, expire_on_commit=False)
