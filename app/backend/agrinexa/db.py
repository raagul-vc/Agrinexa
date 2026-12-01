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


def make_sessionmaker(engine):
    return sessionmaker(bind=engine, expire_on_commit=False)
