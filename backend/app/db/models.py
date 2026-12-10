"""SQLAlchemy 2.0 ORM models for the Hyderabad Flood Relief Platform."""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.database import Base


def utcnow() -> datetime:
    """Return timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class Warehouse(Base):
    __tablename__ = "warehouses"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    zone_name: Mapped[str] = mapped_column(String(120), nullable=False)
    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lon: Mapped[float] = mapped_column(Float, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="active", nullable=False)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    inventory_items: Mapped[List["InventoryItem"]] = relationship(
        back_populates="warehouse", cascade="all, delete-orphan"
    )
    vehicles: Mapped[List["Vehicle"]] = relationship(back_populates="home_warehouse")


class InventoryItem(Base):
    __tablename__ = "inventory_items"
    __table_args__ = (
        UniqueConstraint("warehouse_id", "supply_type", name="uq_warehouse_supply"),
        CheckConstraint("quantity_available >= 0", name="ck_inventory_available_non_negative"),
        CheckConstraint("quantity_reserved >= 0", name="ck_inventory_reserved_non_negative"),
        CheckConstraint("low_stock_threshold >= 0", name="ck_inventory_threshold_non_negative"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    warehouse_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("warehouses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    supply_type: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    unit: Mapped[str] = mapped_column(String(32), nullable=False)
    quantity_available: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity_reserved: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    low_stock_threshold: Mapped[int] = mapped_column(Integer, default=50, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    warehouse: Mapped["Warehouse"] = relationship(back_populates="inventory_items")


class StockReservation(Base):
    __tablename__ = "stock_reservations"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_reservation_qty_positive"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("relief_orders.id", ondelete="CASCADE"), nullable=False, index=True
    )
    warehouse_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("warehouses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    supply_type: Mapped[str] = mapped_column(String(48), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="reserved", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class ReliefSite(Base):
    __tablename__ = "relief_sites"
    __table_args__ = (
        CheckConstraint("capacity > 0", name="ck_site_capacity_positive"),
        CheckConstraint("current_occupancy >= 0", name="ck_site_occupancy_non_negative"),
        CheckConstraint("vulnerability_score >= 0.0 AND vulnerability_score <= 1.0", name="ck_site_vuln_range"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    site_type: Mapped[str] = mapped_column(String(32), nullable=False)  # shelter | hospital
    area: Mapped[str] = mapped_column(String(120), nullable=False)
    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lon: Mapped[float] = mapped_column(Float, nullable=False)
    capacity: Mapped[int] = mapped_column(Integer, nullable=False)
    current_occupancy: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    vulnerability_score: Mapped[float] = mapped_column(Float, default=0.5, nullable=False)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class Vehicle(Base):
    __tablename__ = "vehicles"
    __table_args__ = (
        CheckConstraint("capacity_units > 0", name="ck_vehicle_capacity_positive"),
        CheckConstraint("fuel_pct >= 0.0 AND fuel_pct <= 100.0", name="ck_vehicle_fuel_range"),
        CheckConstraint("speed_kmh > 0.0", name="ck_vehicle_speed_positive"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    vehicle_type: Mapped[str] = mapped_column(String(48), nullable=False)
    home_warehouse_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False
    )
    current_lat: Mapped[float] = mapped_column(Float, nullable=False)
    current_lon: Mapped[float] = mapped_column(Float, nullable=False)
    capacity_units: Mapped[int] = mapped_column(Integer, nullable=False)
    fuel_pct: Mapped[float] = mapped_column(Float, default=100.0, nullable=False)
    speed_kmh: Mapped[float] = mapped_column(Float, default=35.0, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="available", nullable=False, index=True)
    active_dispatch_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    home_warehouse: Mapped["Warehouse"] = relationship(back_populates="vehicles")


class HazardZone(Base):
    __tablename__ = "hazard_zones"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False, index=True)  # low | medium | high
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(String(48), nullable=False)  # weather_estimate | injected_scenario | manual
    is_estimated: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    polygon_geojson: Mapped[Dict[str, Any]] = mapped_column(JSON, nullable=False)
    center_lat: Mapped[float] = mapped_column(Float, nullable=False)
    center_lon: Mapped[float] = mapped_column(Float, nullable=False)
    radius_m: Mapped[float] = mapped_column(Float, default=500.0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class WeatherSnapshot(Base):
    __tablename__ = "weather_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    location_name: Mapped[str] = mapped_column(String(120), nullable=False)
    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lon: Mapped[float] = mapped_column(Float, nullable=False)
    temperature_c: Mapped[float] = mapped_column(Float, nullable=False)
    precipitation_mm: Mapped[float] = mapped_column(Float, nullable=False)
    rain_mm: Mapped[float] = mapped_column(Float, nullable=False)
    wind_speed_kmh: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    weather_code: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    condition_label: Mapped[str] = mapped_column(String(120), nullable=False)
    source: Mapped[str] = mapped_column(String(48), nullable=False)  # open_meteo | cached_fallback | simulated_seed
    is_stale: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class ReliefOrder(Base):
    __tablename__ = "relief_orders"
    __table_args__ = (
        CheckConstraint("urgency >= 1 AND urgency <= 5", name="ck_order_urgency_range"),
        CheckConstraint("people_affected >= 1", name="ck_order_people_positive"),
        CheckConstraint("vulnerability >= 0.0 AND vulnerability <= 1.0", name="ck_order_vuln_range"),
        CheckConstraint("wait_minutes >= 0.0", name="ck_order_wait_non_negative"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    site_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("relief_sites.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    raw_request_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    request_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    items_requested: Mapped[Dict[str, int]] = mapped_column(JSON, nullable=False)
    items_allocated: Mapped[Dict[str, int]] = mapped_column(JSON, default=dict, nullable=False)
    urgency: Mapped[int] = mapped_column(Integer, nullable=False)
    people_affected: Mapped[int] = mapped_column(Integer, nullable=False)
    vulnerability: Mapped[float] = mapped_column(Float, default=0.5, nullable=False)
    wait_minutes: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    priority_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False, index=True)
    is_medical_or_rescue: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    partial_fulfilment: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    requires_approval: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    approval_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    assigned_warehouse_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    assigned_vehicle_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    site: Mapped["ReliefSite"] = relationship()


class Dispatch(Base):
    __tablename__ = "dispatches"
    __table_args__ = (
        CheckConstraint("distance_km >= 0.0", name="ck_dispatch_distance_non_negative"),
        CheckConstraint("eta_minutes >= 0.0", name="ck_dispatch_eta_non_negative"),
        CheckConstraint("progress_pct >= 0.0 AND progress_pct <= 100.0", name="ck_dispatch_progress_range"),
        CheckConstraint("route_risk_score >= 0.0 AND route_risk_score <= 1.0", name="ck_dispatch_risk_range"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    order_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("relief_orders.id", ondelete="CASCADE"), nullable=False, index=True
    )
    warehouse_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False
    )
    vehicle_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("vehicles.id", ondelete="RESTRICT"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(32), default="planned", nullable=False, index=True)
    route_geojson: Mapped[Dict[str, Any]] = mapped_column(JSON, nullable=False)
    distance_km: Mapped[float] = mapped_column(Float, nullable=False)
    eta_minutes: Mapped[float] = mapped_column(Float, nullable=False)
    remaining_minutes: Mapped[float] = mapped_column(Float, nullable=False)
    progress_pct: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    route_risk_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    max_hazard_severity_crossed: Mapped[str] = mapped_column(String(16), default="none", nullable=False)
    avoided_hazard_ids: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    routing_source: Mapped[str] = mapped_column(String(48), nullable=False)
    routing_stale: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class RouteCache(Base):
    __tablename__ = "route_cache"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    cache_key: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    origin_lon: Mapped[float] = mapped_column(Float, nullable=False)
    origin_lat: Mapped[float] = mapped_column(Float, nullable=False)
    dest_lon: Mapped[float] = mapped_column(Float, nullable=False)
    dest_lat: Mapped[float] = mapped_column(Float, nullable=False)
    avoid_signature: Mapped[str] = mapped_column(String(128), nullable=False)
    route_geojson: Mapped[Dict[str, Any]] = mapped_column(JSON, nullable=False)
    distance_km: Mapped[float] = mapped_column(Float, nullable=False)
    eta_minutes: Mapped[float] = mapped_column(Float, nullable=False)
    source: Mapped[str] = mapped_column(String(48), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ApprovalRequest(Base):
    __tablename__ = "approval_requests"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    order_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("relief_orders.id", ondelete="CASCADE"), nullable=False, index=True
    )
    dispatch_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    trigger_type: Mapped[str] = mapped_column(String(48), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    options: Mapped[List[Dict[str, Any]]] = mapped_column(JSON, nullable=False)
    recommended_option_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False, index=True)
    chosen_option_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    human_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class AgentLog(Base):
    __tablename__ = "agent_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)
    agent_name: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    order_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    input_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    output_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    used_llm: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_fallback: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class SimulationState(Base):
    __tablename__ = "simulation_state"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    status: Mapped[str] = mapped_column(String(24), default="paused", nullable=False)
    speed: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    tick_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    sim_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    weather_stale: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    routing_stale: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    last_weather_poll: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_ors_call: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
