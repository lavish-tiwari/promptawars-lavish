"""Shared enums, types, and constants across domain, API, and agents."""

from enum import Enum


class SupplyType(str, Enum):
    WATER = "water"
    FOOD_KITS = "food_kits"
    MEDICINE = "medicine"
    BLANKETS = "blankets"
    RESCUE_EQUIPMENT = "rescue_equipment"


SUPPLY_UNITS: dict[SupplyType, str] = {
    SupplyType.WATER: "cases (12L)",
    SupplyType.FOOD_KITS: "family kits",
    SupplyType.MEDICINE: "medical packs",
    SupplyType.BLANKETS: "blanket bundles",
    SupplyType.RESCUE_EQUIPMENT: "rescue sets",
}


class SeverityLevel(str, Enum):
    NONE = "none"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class HazardSource(str, Enum):
    WEATHER_ESTIMATE = "weather_estimate"
    INJECTED_SCENARIO = "injected_scenario"
    MANUAL = "manual"


class SiteType(str, Enum):
    SHELTER = "shelter"
    HOSPITAL = "hospital"


class VehicleType(str, Enum):
    HEAVY_TRUCK = "heavy_truck"
    CARGO_VAN = "cargo_van"
    MEDICAL_VAN = "medical_van"
    RESCUE_4X4 = "rescue_4x4"


class VehicleStatus(str, Enum):
    AVAILABLE = "available"
    ASSIGNED = "assigned"
    EN_ROUTE = "en_route"
    DELIVERING = "delivering"
    RETURNING = "returning"
    BROKEN_DOWN = "broken_down"


class OrderStatus(str, Enum):
    PENDING = "pending"
    PARSED = "parsed"
    RESERVED = "reserved"
    AWAITING_APPROVAL = "awaiting_approval"
    DISPATCHED = "dispatched"
    IN_TRANSIT = "in_transit"
    DELIVERED = "delivered"
    PARTIALLY_DELIVERED = "partially_delivered"
    UNREACHABLE = "unreachable"
    CANCELLED = "cancelled"
    FAILED = "failed"


class DispatchStatus(str, Enum):
    PLANNED = "planned"
    AWAITING_APPROVAL = "awaiting_approval"
    EN_ROUTE = "en_route"
    REROUTING = "rerouting"
    DELIVERED = "delivered"
    REASSIGNED = "reassigned"
    ABORTED = "aborted"
    CANCELLED = "cancelled"


class ApprovalTriggerType(str, Enum):
    HIGH_RISK_ROUTE = "high_risk_route"
    SCARCE_STOCK = "scarce_stock"
    UNSERVABLE_MEDICAL_RESCUE = "unservable_medical_rescue"
    MEDIUM_HAZARD_REROUTE = "medium_hazard_reroute"


class ApprovalStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    RESOLVED = "resolved"


class AgentName(str, Enum):
    WEATHER_HAZARD = "WeatherHazardAgent"
    DEMAND = "DemandAgent"
    INVENTORY = "InventoryAgent"
    FLEET = "FleetAgent"
    ROUTING = "RoutingAgent"
    DISPATCH = "DispatchAgent"
    COORDINATOR = "CoordinatorAgent"
