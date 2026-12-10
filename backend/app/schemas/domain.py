"""Pydantic domain schemas for API serialization and validation."""

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field


class InventoryItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    warehouse_id: str
    supply_type: str
    unit: str
    quantity_available: int
    quantity_reserved: int
    low_stock_threshold: int
    is_low_stock: bool = False
    is_simulated: bool = True
    updated_at: Optional[datetime] = None


class WarehouseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    zone_name: str
    lat: float
    lon: float
    status: str
    is_simulated: bool = True
    inventory_items: List[InventoryItemOut] = Field(default_factory=list)


class ReliefSiteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    site_type: str
    area: str
    lat: float
    lon: float
    capacity: int
    current_occupancy: int
    vulnerability_score: float
    is_simulated: bool = True


class VehicleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    vehicle_type: str
    home_warehouse_id: str
    current_lat: float
    current_lon: float
    capacity_units: int
    fuel_pct: float
    speed_kmh: float
    status: str
    active_dispatch_id: Optional[str] = None
    is_simulated: bool = True


class HazardZoneOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    severity: str
    reason: str
    source: str
    is_estimated: bool = True
    is_simulated: bool = True
    active: bool = True
    polygon_geojson: Dict[str, Any]
    leaflet_rings: List[List[List[float]]] = Field(default_factory=list)
    center_lat: float
    center_lon: float
    radius_m: float
    created_at: datetime
    updated_at: Optional[datetime] = None


class WeatherSnapshotOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    location_name: str
    lat: float
    lon: float
    temperature_c: float
    precipitation_mm: float
    rain_mm: float
    wind_speed_kmh: float
    weather_code: int
    condition_label: str
    source: str
    is_stale: bool
    is_simulated: bool
    fetched_at: datetime


class ReliefOrderCreateRequest(BaseModel):
    """API payload for submitting either free-text or structured relief requests."""

    raw_text: Optional[str] = Field(default=None, description="Unstructured emergency text request")
    site_id: Optional[str] = None
    items_requested: Optional[Dict[str, int]] = None
    urgency: Optional[int] = Field(default=None, ge=1, le=5)
    people_affected: Optional[int] = Field(default=None, ge=1)
    is_medical_or_rescue: Optional[bool] = None


class ReliefOrderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    site_id: str
    raw_request_text: Optional[str] = None
    request_hash: Optional[str] = None
    items_requested: Dict[str, int]
    items_allocated: Dict[str, int]
    urgency: int
    people_affected: int
    vulnerability: float
    wait_minutes: float
    priority_score: float
    status: str
    is_medical_or_rescue: bool
    partial_fulfilment: bool
    requires_approval: bool
    approval_reason: Optional[str] = None
    assigned_warehouse_id: Optional[str] = None
    assigned_vehicle_id: Optional[str] = None
    notes: Optional[str] = None
    is_simulated: bool = True
    created_at: datetime
    updated_at: Optional[datetime] = None


class DispatchOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    order_id: str
    warehouse_id: str
    vehicle_id: str
    status: str
    route_geojson: Dict[str, Any]
    leaflet_path: List[List[float]] = Field(default_factory=list)
    distance_km: float
    eta_minutes: float
    remaining_minutes: float
    progress_pct: float
    route_risk_score: float
    max_hazard_severity_crossed: str
    avoided_hazard_ids: List[str]
    routing_source: str
    routing_stale: bool
    created_at: datetime
    updated_at: Optional[datetime] = None


class ApprovalOption(BaseModel):
    id: str
    label: str
    description: str
    action: str
    metadata: Dict[str, Any] = Field(default_factory=dict)


class ApprovalRequestOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    order_id: str
    dispatch_id: Optional[str] = None
    trigger_type: str
    title: str
    summary: str
    options: List[ApprovalOption]
    recommended_option_id: Optional[str] = None
    status: str
    chosen_option_id: Optional[str] = None
    human_note: Optional[str] = None
    created_at: datetime
    resolved_at: Optional[datetime] = None


class ApprovalDecisionRequest(BaseModel):
    decision: str = Field(..., pattern="^(approve|reject)$")
    chosen_option_id: Optional[str] = None
    human_note: Optional[str] = None


class AgentLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    timestamp: datetime
    agent_name: str
    action: str
    order_id: Optional[str] = None
    input_json: Dict[str, Any]
    output_json: Dict[str, Any]
    reason: str
    used_llm: bool
    is_fallback: bool


class SimulationStateOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    status: str
    speed: float
    tick_count: int
    sim_time: datetime
    weather_stale: bool
    routing_stale: bool
    last_weather_poll: Optional[datetime] = None
    last_ors_call: Optional[datetime] = None
