"""WebSocket live event schemas for dashboard updates."""

from datetime import datetime
from typing import Any, Dict, Literal

from pydantic import BaseModel


class WSEvent(BaseModel):
    event_type: Literal[
        "state_snapshot",
        "simulation_tick",
        "order_updated",
        "inventory_updated",
        "dispatch_updated",
        "hazard_updated",
        "approval_created",
        "approval_resolved",
        "agent_log",
        "weather_updated",
    ]
    timestamp: datetime
    payload: Dict[str, Any]
