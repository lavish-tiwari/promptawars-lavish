"""5. Routing Agent: computes hazard-avoiding routes and enforces safety boundaries."""

from typing import Optional

from sqlalchemy.orm import Session

from app.schemas.agents import RoutingInput, RoutingOutput
from app.schemas.common import AgentName
from app.services.audit import record_agent_log
from app.services.routing import compute_safe_route


class RoutingAgent:
    """Computes safe delivery routes via OpenRouteService or cached/local fallback."""

    name = AgentName.ROUTING.value

    def run(self, db: Session, payload: RoutingInput, order_id: Optional[str] = None) -> RoutingOutput:
        out = compute_safe_route(db, payload)
        # Keep log payload compact by omitting raw coordinate arrays from log summary
        compact = out.model_dump(mode="json", exclude={"route_geojson"})
        compact["waypoint_count"] = len((out.route_geojson or {}).get("coordinates", []))

        record_agent_log(
            db,
            agent_name=self.name,
            action="compute_safe_route",
            order_id=order_id,
            input_data=payload.model_dump(mode="json"),
            output_data=compact,
            reason=out.reason,
        )
        return out
