"""SQLite + SQLAlchemy 2.0 engine setup with WAL mode and BEGIN IMMEDIATE transactions."""

import os
from contextlib import contextmanager
from pathlib import Path
from typing import Generator

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    """Base class for all SQLAlchemy ORM models."""


def _effective_database_url(database_url: str) -> str:
    """Use /tmp for relative SQLite files when running on Vercel's read-only FS."""
    if os.environ.get("VERCEL") == "1" and database_url.startswith("sqlite:///"):
        raw_path = database_url.removeprefix("sqlite:///")
        if raw_path not in ("", ":memory:") and not raw_path.startswith("/tmp"):
            filename = Path(raw_path).name or "flood_relief.db"
            return f"sqlite:////tmp/{filename}"
    return database_url


def _resolve_sqlite_dir(database_url: str) -> None:
    """Ensure parent directory exists for file-backed SQLite URLs."""
    if not database_url.startswith("sqlite:///"):
        return
    raw_path = database_url.removeprefix("sqlite:///")
    if raw_path in ("", ":memory:"):
        return
    db_path = Path(raw_path)
    if not db_path.is_absolute():
        backend_dir = Path(__file__).resolve().parents[2]
        db_path = backend_dir / db_path
    db_path.parent.mkdir(parents=True, exist_ok=True)


def create_db_engine(database_url: str | None = None) -> Engine:
    """Create a SQLAlchemy Engine configured for safe concurrent SQLite writes."""
    url = _effective_database_url(database_url or get_settings().database_url)
    _resolve_sqlite_dir(url)

    is_sqlite = url.startswith("sqlite")
    connect_args = {"check_same_thread": False} if is_sqlite else {}
    engine = create_engine(url, echo=False, future=True, connect_args=connect_args)

    if is_sqlite:
        @event.listens_for(engine, "connect")
        def _on_connect(dbapi_connection, _connection_record) -> None:
            # Disable sqlite3 implicit BEGIN so SQLAlchemy controls BEGIN IMMEDIATE
            dbapi_connection.isolation_level = None
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA journal_mode=WAL;")
            cursor.execute("PRAGMA foreign_keys=ON;")
            cursor.execute("PRAGMA busy_timeout=10000;")
            cursor.close()

        @event.listens_for(engine, "begin")
        def _on_begin(conn) -> None:
            conn.exec_driver_sql("BEGIN IMMEDIATE")

    return engine


engine = create_db_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def init_db(target_engine: Engine | None = None) -> None:
    """Create all database tables if they do not exist."""
    from app.db import models  # noqa: F401 — ensure all models are registered on Base.metadata

    Base.metadata.create_all(bind=target_engine or engine)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a scoped SQLAlchemy Session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def transaction_scope(session_factory=SessionLocal) -> Generator[Session, None, None]:
    """Context manager wrapping a single BEGIN IMMEDIATE transaction."""
    db = session_factory()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
