"""Pytest fixtures providing isolated temporary SQLite databases."""

import pytest
from sqlalchemy.orm import sessionmaker

from app.db.database import Base, create_db_engine, init_db
from app.seed.seed_hyderabad import seed_database


@pytest.fixture()
def db_session(tmp_path):
    """Yield an isolated SQLite session with WAL + BEGIN IMMEDIATE + FK enabled."""
    db_file = tmp_path / "test_flood_relief.db"
    engine = create_db_engine(f"sqlite:///{db_file.as_posix()}")
    init_db(engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    with TestingSession() as session:
        yield session

    Base.metadata.drop_all(bind=engine)
    engine.dispose()


@pytest.fixture()
def seeded_db(db_session):
    """Yield a temporary SQLite session populated with the Hyderabad scenario."""
    seed_database(db_session, reset=True)
    return db_session
