"""Tests for FastAPI entrypoint, root Vercel server.py import, and Vercel /tmp DB path."""

import importlib.util
from pathlib import Path

from fastapi.testclient import TestClient

from app.db.database import _effective_database_url, get_settings
from app.main import app


def test_fastapi_root_and_health_with_seeded_db(seeded_db):
    from app.db.database import get_db

    def _override_get_db():
        yield seeded_db

    app.dependency_overrides[get_db] = _override_get_db
    try:
        with TestClient(app) as client:
            root_resp = client.get("/")
            assert root_resp.status_code == 200

            for path in ("/health", "/api/health"):
                health_resp = client.get(path)
                assert health_resp.status_code == 200
                body = health_resp.json()
                assert body["status"] == "healthy"
                assert body["warehouses"] == 3
                assert body["vehicles"] == 8
                assert body["relief_sites"] == 12
                assert body["active_hazards"] == 2
                assert body["is_simulated"] is True

            state_resp = client.get("/api/state")
            assert state_resp.status_code == 200
            state = state_resp.json()
            assert len(state["warehouses"]) == 3
            assert len(state["vehicles"]) == 8
            assert len(state["relief_sites"]) == 12
    finally:
        app.dependency_overrides.clear()


def test_root_vercel_server_module_loads_app():
    repo_root = Path(__file__).resolve().parents[2]
    server_path = repo_root / "server.py"
    assert server_path.exists()

    spec = importlib.util.spec_from_file_location("vercel_server", server_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.app.title == get_settings().app_name


def test_vercel_env_maps_relative_sqlite_to_tmp(monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    assert _effective_database_url("sqlite:///./data/flood_relief.db") == "sqlite:////tmp/flood_relief.db"
    assert _effective_database_url("sqlite:///:memory:") == "sqlite:///:memory:"
    monkeypatch.delenv("VERCEL", raising=False)
    assert _effective_database_url("sqlite:///./data/flood_relief.db") == "sqlite:///./data/flood_relief.db"
