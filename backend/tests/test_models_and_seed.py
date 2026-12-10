"""Tests for SQLAlchemy ORM models, SQLite constraints, and Hyderabad seed data."""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.db.models import (
    HazardZone,
    InventoryItem,
    ReliefSite,
    SimulationState,
    Vehicle,
    Warehouse,
    WeatherSnapshot,
)
from app.schemas.common import SupplyType
from app.seed.seed_hyderabad import seed_database


def test_seed_counts_and_simulated_flags(seeded_db):
    warehouses = seeded_db.query(Warehouse).all()
    vehicles = seeded_db.query(Vehicle).all()
    sites = seeded_db.query(ReliefSite).all()
    inventory = seeded_db.query(InventoryItem).all()
    hazards = seeded_db.query(HazardZone).all()
    sim = seeded_db.get(SimulationState, 1)
    weather = seeded_db.query(WeatherSnapshot).first()

    assert len(warehouses) == 3
    assert len(vehicles) == 8
    assert len(sites) == 12
    assert len(inventory) == 3 * len(SupplyType)
    assert len(hazards) == 2
    assert sim is not None
    assert sim.status == "paused"
    assert weather is not None and weather.is_stale is True

    # Verify hospital/shelter split and simulated labels
    hospitals = [s for s in sites if s.site_type == "hospital"]
    shelters = [s for s in sites if s.site_type == "shelter"]
    assert len(hospitals) == 3
    assert len(shelters) == 9

    assert all(w.is_simulated for w in warehouses)
    assert all(v.is_simulated for v in vehicles)
    assert all(s.is_simulated for s in sites)
    assert all(i.is_simulated for i in inventory)
    assert all(h.is_simulated and h.is_estimated for h in hazards)

    # Verify Hyderabad bounding box sanity (catches accidental lat/lon swap)
    for w in warehouses:
        assert 17.2 <= w.lat <= 17.6
        assert 78.3 <= w.lon <= 78.6
    for s in sites:
        assert 17.2 <= s.lat <= 17.6
        assert 78.3 <= s.lon <= 78.6


def test_seed_idempotency(seeded_db):
    result = seed_database(seeded_db, reset=False)
    assert result["seeded"] is False
    assert seeded_db.query(Warehouse).count() == 3
    assert seeded_db.query(Vehicle).count() == 8
    assert seeded_db.query(ReliefSite).count() == 12


def test_inventory_cannot_go_negative(seeded_db):
    item = (
        seeded_db.query(InventoryItem)
        .filter_by(warehouse_id="wh-south", supply_type=SupplyType.MEDICINE.value)
        .one()
    )
    item.quantity_available = -1
    with pytest.raises(IntegrityError):
        seeded_db.commit()
    seeded_db.rollback()


def test_sqlite_wal_and_foreign_keys_enabled(seeded_db):
    journal_mode = seeded_db.execute(text("PRAGMA journal_mode;")).scalar_one()
    fk_enabled = seeded_db.execute(text("PRAGMA foreign_keys;")).scalar_one()
    assert str(journal_mode).lower() == "wal"
    assert fk_enabled == 1
