"""6. Dispatch Agent: matches orders to warehouses, vehicles, and safe routes."""

import uuid
from datetime import datetime, timezone
from typing import Dict, Optional

from sqlalchemy.orm import Session

from app.agents.fleet_agent import FleetAgent
from app.agents.routing_agent import RoutingAgent
from app.db.models import Dispatch, ReliefOrder, ReliefSite, Vehicle, Warehouse
from app.schemas.agents import (
    DispatchPlanInput,
    DispatchPlanOutput,
    FleetSelectInput,
    RoutingInput,
)
from app.schemas.common import (
    AgentName,
    ApprovalTriggerType,
    DispatchStatus,
    OrderStatus,
    SeverityLevel,
    VehicleStatus,
)
from app.services.audit import record_agent_log


class DispatchAgent:
    """Deterministic matcher pairing reserved orders with vehicles and verified safe routes."""

    name = AgentName.DISPATCH.value

    def __init__(self) -> None:
        self.fleet_agent = FleetAgent()
        self.routing_agent = RoutingAgent()

    def plan_dispatch(
        self,
        db: Session,
        order: ReliefOrder,
        warehouse_id: str,
        items_allocated: Dict[str, int],
        allow_medium_route: bool = False,
        exclude_vehicle_ids: Optional[list[str]] = None,
    ) -> DispatchPlanOutput:
        site = db.get(ReliefSite, order.site_id)
        wh = db.get(Warehouse, warehouse_id)
        if site is None or wh is None:
            return DispatchPlanOutput(
                planned=False,
                reason="Missing warehouse or relief site for dispatch planning.",
            )

        required_units = max(1, sum(int(v) for v in items_allocated.values()))
        fleet_out = self.fleet_agent.run(
            db,
            FleetSelectInput(
                warehouse_id=warehouse_id,
                required_units=required_units,
                is_medical_or_rescue=order.is_medical_or_rescue,
                exclude_vehicle_ids=exclude_vehicle_ids or [],
            ),
            order_id=order.id,
        )

        if not fleet_out.found or not fleet_out.vehicle_id:
            return DispatchPlanOutput(
                planned=False,
                warehouse_id=warehouse_id,
                requires_approval=order.is_medical_or_rescue,
                approval_trigger=(
                    ApprovalTriggerType.UNSERVABLE_MEDICAL_RESCUE
                    if order.is_medical_or_rescue
                    else None
                ),
                approval_reason=fleet_out.reason,
                reason=f"Cannot dispatch {order.id}: {fleet_out.reason}",
            )

        vehicle = db.get(Vehicle, fleet_out.vehicle_id)
        origin_lat = vehicle.current_lat if vehicle else wh.lat
        origin_lon = vehicle.current_lon if vehicle else wh.lon

        # First attempt strict avoidance of both HIGH and MEDIUM hazards
        route_out = self.routing_agent.run(
            db,
            RoutingInput(
                origin_lat=origin_lat,
                origin_lon=origin_lon,
                dest_lat=site.lat,
                dest_lon=site.lon,
                avoid_severities=[SeverityLevel.HIGH, SeverityLevel.MEDIUM],
                allow_medium_fallback=False,
            ),
            order_id=order.id,
        )

        # If blocked only by medium zones, check whether a medium-crossing path exists for approval
        if not route_out.reachable and not allow_medium_route:
            med_route = self.routing_agent.run(
                db,
                RoutingInput(
                    origin_lat=origin_lat,
                    origin_lon=origin_lon,
                    dest_lat=site.lat,
                    dest_lon=site.lon,
                    avoid_severities=[SeverityLevel.HIGH],
                    allow_medium_fallback=True,
                ),
                order_id=order.id,
            )
            if med_route.reachable and med_route.max_hazard_severity_crossed == SeverityLevel.MEDIUM:
                return DispatchPlanOutput(
                    planned=False,
                    warehouse_id=warehouse_id,
                    vehicle_id=fleet_out.vehicle_id,
                    requires_approval=True,
                    approval_trigger=ApprovalTriggerType.MEDIUM_HAZARD_REROUTE,
                    approval_reason=(
                        f"Safe bypass around medium-severity hazard unavailable; route through "
                        f"medium hazard ({med_route.distance_km} km, {med_route.eta_minutes} min) "
                        f"requires human approval."
                    ),
                    routing_output=med_route,
                    reason="Medium-severity route requires human approval before dispatch.",
                )

        if not route_out.reachable and allow_medium_route:
            route_out = self.routing_agent.run(
                db,
                RoutingInput(
                    origin_lat=origin_lat,
                    origin_lon=origin_lon,
                    dest_lat=site.lat,
                    dest_lon=site.lon,
                    avoid_severities=[SeverityLevel.HIGH],
                    allow_medium_fallback=True,
                ),
                order_id=order.id,
            )

        if not route_out.reachable or not route_out.route_geojson:
            return DispatchPlanOutput(
                planned=False,
                warehouse_id=warehouse_id,
                vehicle_id=fleet_out.vehicle_id,
                requires_approval=order.is_medical_or_rescue,
                approval_trigger=(
                    ApprovalTriggerType.UNSERVABLE_MEDICAL_RESCUE
                    if order.is_medical_or_rescue
                    else None
                ),
                approval_reason=route_out.reason,
                routing_output=route_out,
                reason=f"Route unreachable for {order.id}: {route_out.reason}",
            )

        # High-risk route check (e.g. risk_score >= 0.7 even without high polygon)
        if route_out.route_risk_score >= 0.7 and not allow_medium_route:
            return DispatchPlanOutput(
                planned=False,
                warehouse_id=warehouse_id,
                vehicle_id=fleet_out.vehicle_id,
                requires_approval=True,
                approval_trigger=ApprovalTriggerType.HIGH_RISK_ROUTE,
                approval_reason=f"Route risk score {route_out.route_risk_score:.2f} exceeds auto-dispatch threshold.",
                routing_output=route_out,
                reason="High-risk route requires human approval.",
            )

        # Create active dispatch
        now = datetime.now(timezone.utc)
        dispatch_id = f"dsp-{uuid.uuid4().hex[:8]}"
        dispatch = Dispatch(
            id=dispatch_id,
            order_id=order.id,
            warehouse_id=warehouse_id,
            vehicle_id=fleet_out.vehicle_id,
            status=DispatchStatus.EN_ROUTE.value,
            route_geojson=route_out.route_geojson,
            distance_km=route_out.distance_km,
            eta_minutes=route_out.eta_minutes,
            remaining_minutes=route_out.eta_minutes,
            progress_pct=0.0,
            route_risk_score=route_out.route_risk_score,
            max_hazard_severity_crossed=route_out.max_hazard_severity_crossed.value,
            avoided_hazard_ids=route_out.avoided_hazard_ids,
            routing_source=route_out.routing_source,
            routing_stale=route_out.routing_stale,
            created_at=now,
        )
        db.add(dispatch)

        if vehicle is not None:
            vehicle.status = VehicleStatus.EN_ROUTE.value
            vehicle.active_dispatch_id = dispatch_id

        order.assigned_warehouse_id = warehouse_id
        order.assigned_vehicle_id = fleet_out.vehicle_id
        order.status = OrderStatus.IN_TRANSIT.value
        order.requires_approval = False
        db.flush()

        out = DispatchPlanOutput(
            planned=True,
            dispatch_id=dispatch_id,
            warehouse_id=warehouse_id,
            vehicle_id=fleet_out.vehicle_id,
            requires_approval=False,
            routing_output=route_out,
            reason=(
                f"Auto-dispatched {fleet_out.vehicle_name} from {warehouse_id} to {site.name} "
                f"({route_out.distance_km} km, ETA {route_out.eta_minutes} min)."
            ),
        )
        record_agent_log(
            db,
            agent_name=self.name,
            action="dispatch_created",
            order_id=order.id,
            input_data=DispatchPlanInput(
                order_id=order.id,
                site_id=order.site_id,
                items_requested=items_allocated,
                is_medical_or_rescue=order.is_medical_or_rescue,
            ).model_dump(mode="json"),
            output_data={
                "dispatch_id": dispatch_id,
                "warehouse_id": warehouse_id,
                "vehicle_id": fleet_out.vehicle_id,
                "distance_km": route_out.distance_km,
                "eta_minutes": route_out.eta_minutes,
            },
            reason=out.reason,
        )
        return out
