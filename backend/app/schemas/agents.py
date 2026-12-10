"""Typed Input/Output contracts for all 7 specialized agents and LLM structured outputs."""

from typing import Dict, List, Optional

from pydantic import BaseModel, Field

from app.schemas.common import ApprovalTriggerType, SeverityLevel, SupplyType
from app.schemas.domain import ApprovalOption


# ==============================================================================
# LLM Structured Output Schemas (validated strictly; LLM never writes DB directly)
# ==============================================================================


class ParsedRequestLLM(BaseModel):
    """Schema forced on Gemini when parsing unstructured relief request text."""

    site_hint: Optional[str] = Field(
        default=None,
        description="Mentioned Hyderabad neighborhood, shelter, or hospital name if present.",
    )
    items_requested: Dict[SupplyType, int] = Field(
        default_factory=dict,
        description="Map of requested supply type to positive integer quantity.",
    )
    urgency: int = Field(
        default=3,
        ge=1,
        le=5,
        description="Urgency score from 1 (routine) to 5 (life-threatening emergency).",
    )
    people_affected: int = Field(
        default=20,
        ge=1,
        description="Estimated number of people needing aid.",
    )
    is_medical_or_rescue: bool = Field(
        default=False,
        description="True if request involves medicine, trauma, hospitals, or trapped/stranded rescue.",
    )
    summary: str = Field(
        default="",
        description="Concise 1-sentence summary of the parsed need.",
    )


class DecisionExplanationLLM(BaseModel):
    """Schema forced on Gemini when explaining a deterministic decision."""

    headline: str = Field(description="Short 5-10 word summary of the decision.")
    explanation: str = Field(description="Clear 1-2 sentence operational reason.")


class ConflictOptionsLLM(BaseModel):
    """Schema forced on Gemini when proposing options for constrained/conflicting cases."""

    summary: str = Field(description="Clear explanation of the constraint or conflict.")
    options: List[ApprovalOption] = Field(
        min_length=2,
        max_length=4,
        description="2 to 4 actionable options for the human operator.",
    )
    recommended_option_id: str = Field(description="ID of the recommended option.")


# ==============================================================================
# 1. Weather & Hazard Agent
# ==============================================================================


class WeatherHazardInput(BaseModel):
    force_refresh: bool = False
    inject_hazard_lat: Optional[float] = None
    inject_hazard_lon: Optional[float] = None
    inject_severity: Optional[SeverityLevel] = None
    inject_reason: Optional[str] = None
    inject_name: Optional[str] = None
    inject_radius_m: float = 650.0


class WeatherHazardOutput(BaseModel):
    precipitation_mm: float
    condition_label: str
    weather_stale: bool
    active_hazard_ids: List[str]
    high_severity_count: int
    medium_severity_count: int
    newly_created_hazard_id: Optional[str] = None
    reason: str


# ==============================================================================
# 2. Demand Agent
# ==============================================================================


class DemandInput(BaseModel):
    raw_text: Optional[str] = None
    site_id: Optional[str] = None
    items_requested: Optional[Dict[str, int]] = None
    urgency: Optional[int] = Field(default=None, ge=1, le=5)
    people_affected: Optional[int] = Field(default=None, ge=1)
    is_medical_or_rescue: Optional[bool] = None
    wait_minutes: float = 0.0


class DemandOutput(BaseModel):
    is_duplicate: bool = False
    duplicate_order_id: Optional[str] = None
    site_id: str
    items_requested: Dict[str, int]
    urgency: int
    people_affected: int
    vulnerability: float
    priority_score: float
    is_medical_or_rescue: bool
    used_llm: bool = False
    is_fallback: bool = False
    reason: str


# ==============================================================================
# 3. Inventory Agent
# ==============================================================================


class InventoryCheckInput(BaseModel):
    order_id: str
    items_requested: Dict[str, int]
    preferred_warehouse_id: Optional[str] = None
    allow_partial: bool = True


class WarehouseAllocation(BaseModel):
    warehouse_id: str
    allocated: Dict[str, int]
    shortages: Dict[str, int] = Field(default_factory=dict)
    partial: bool = False


class InventoryCheckOutput(BaseModel):
    success: bool
    partial_fulfilment: bool
    scarce_stock_conflict: bool
    allocations: List[WarehouseAllocation] = Field(default_factory=list)
    unfulfilled_items: Dict[str, int] = Field(default_factory=dict)
    low_stock_alerts: List[str] = Field(default_factory=list)
    reason: str


# ==============================================================================
# 4. Fleet Agent
# ==============================================================================


class FleetSelectInput(BaseModel):
    warehouse_id: str
    required_units: int
    is_medical_or_rescue: bool = False
    exclude_vehicle_ids: List[str] = Field(default_factory=list)


class FleetSelectOutput(BaseModel):
    found: bool
    vehicle_id: Optional[str] = None
    vehicle_name: Optional[str] = None
    capacity_units: Optional[int] = None
    fuel_pct: Optional[float] = None
    reason: str


# ==============================================================================
# 5. Routing Agent
# ==============================================================================


class RoutingInput(BaseModel):
    origin_lat: float
    origin_lon: float
    dest_lat: float
    dest_lon: float
    avoid_severities: List[SeverityLevel] = Field(
        default_factory=lambda: [SeverityLevel.HIGH, SeverityLevel.MEDIUM]
    )
    allow_medium_fallback: bool = False


class RoutingOutput(BaseModel):
    reachable: bool
    distance_km: float = 0.0
    eta_minutes: float = 0.0
    route_risk_score: float = 0.0
    max_hazard_severity_crossed: SeverityLevel = SeverityLevel.NONE
    avoided_hazard_ids: List[str] = Field(default_factory=list)
    route_geojson: Optional[dict] = None
    routing_source: str = "unreachable"
    routing_stale: bool = False
    requires_medium_approval: bool = False
    reason: str


# ==============================================================================
# 6. Dispatch Agent
# ==============================================================================


class DispatchPlanInput(BaseModel):
    order_id: str
    site_id: str
    items_requested: Dict[str, int]
    is_medical_or_rescue: bool = False
    allow_partial: bool = False


class DispatchPlanOutput(BaseModel):
    planned: bool
    dispatch_id: Optional[str] = None
    warehouse_id: Optional[str] = None
    vehicle_id: Optional[str] = None
    requires_approval: bool = False
    approval_trigger: Optional[ApprovalTriggerType] = None
    approval_reason: Optional[str] = None
    routing_output: Optional[RoutingOutput] = None
    reason: str


# ==============================================================================
# 7. Coordinator Agent
# ==============================================================================


class CoordinatorInput(BaseModel):
    trigger: str  # new_order | hazard_change | vehicle_breakdown | approval_resolved | demand_surge
    order_id: Optional[str] = None
    raw_text: Optional[str] = None
    structured_order: Optional[DemandInput] = None
    broken_vehicle_id: Optional[str] = None
    hazard_id: Optional[str] = None


class CoordinatorOutput(BaseModel):
    trigger: str
    handled_order_ids: List[str] = Field(default_factory=list)
    dispatched_ids: List[str] = Field(default_factory=list)
    approval_ids: List[str] = Field(default_factory=list)
    rerouted_dispatch_ids: List[str] = Field(default_factory=list)
    escalated_order_ids: List[str] = Field(default_factory=list)
    summary: str
    used_llm: bool = False
    is_fallback: bool = False
