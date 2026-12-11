"""4. Fleet Agent: tracks vehicle position, capacity, status, and fuel."""

from typing import Optional

from sqlalchemy.orm import Session

from app.schemas.agents import FleetSelectInput, FleetSelectOutput
from app.schemas.common import AgentName
from app.services.audit import record_agent_log
from app.services.fleet import mark_vehicle_broken_down, select_best_vehicle


class FleetAgent:
    """Deterministic fleet selector and vehicle health tracker."""

    name = AgentName.FLEET.value

    def run(self, db: Session, payload: FleetSelectInput, order_id: Optional[str] = None) -> FleetSelectOutput:
        out = select_best_vehicle(db, payload)
        record_agent_log(
            db,
            agent_name=self.name,
            action="select_vehicle",
            order_id=order_id,
            input_data=payload.model_dump(mode="json"),
            output_data=out.model_dump(mode="json"),
            reason=out.reason,
        )
        return out

    def report_breakdown(self, db: Session, vehicle_id: str, reason: str):
        veh = mark_vehicle_broken_down(db, vehicle_id)
        record_agent_log(
            db,
            agent_name=self.name,
            action="mark_broken_down",
            input_data={"vehicle_id": vehicle_id},
            output_data={"vehicle_id": vehicle_id, "status": veh.status if veh else "not_found"},
            reason=reason,
        )
        return veh
