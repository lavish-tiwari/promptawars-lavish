"""7. Coordinator Agent: LangGraph StateGraph workflow orchestrating all 6 specialist agents."""

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, TypedDict

from langgraph.graph import END, START, StateGraph
from sqlalchemy.orm import Session

from app.agents.demand_agent import DemandAgent
from app.agents.dispatch_agent import DispatchAgent
from app.agents.fleet_agent import FleetAgent
from app.agents.inventory_agent import InventoryAgent
from app.agents.routing_agent import RoutingAgent
from app.agents.weather_hazard_agent import WeatherHazardAgent
from app.db.models import (
    ApprovalRequest,
    Dispatch,
    HazardZone,
    ReliefOrder,
    ReliefSite,
    Vehicle,
    Warehouse,
)
from app.schemas.agents import (
    CoordinatorOutput,
    DemandInput,
    DemandOutput,
    DispatchPlanOutput,
    FleetSelectInput,
    InventoryCheckInput,
    InventoryCheckOutput,
    RoutingInput,
    WeatherHazardInput,
)
from app.schemas.common import (
    AgentName,
    ApprovalStatus,
    ApprovalTriggerType,
    DispatchStatus,
    OrderStatus,
    SeverityLevel,
    VehicleStatus,
)
from app.services.audit import record_agent_log
from app.services.inventory import (
    rank_warehouses_for_site,
    release_order_reservations,
    reserve_stock_atomic,
)
from app.services.llm_client import GeminiAssistant
from app.services.routing import verify_route_safety


class OrderWorkflowState(TypedDict, total=False):
    db: Session
    demand_input: DemandInput
    raw_text: Optional[str]
    demand_out: DemandOutput
    order_id: str
    inventory_out: InventoryCheckOutput
    dispatch_out: DispatchPlanOutput
    approval_id: Optional[str]
    terminal_status: str
    summary: str
    used_llm: bool
    is_fallback: bool


class CoordinatorAgent:
    """Orchestrates end-to-end relief workflow via LangGraph and handles disruptions."""

    name = AgentName.COORDINATOR.value

    def __init__(self) -> None:
        self.llm = GeminiAssistant()
        self.weather_agent = WeatherHazardAgent()
        self.demand_agent = DemandAgent(self.llm)
        self.inventory_agent = InventoryAgent()
        self.fleet_agent = FleetAgent()
        self.routing_agent = RoutingAgent()
        self.dispatch_agent = DispatchAgent()
        self._order_graph = self._build_order_graph()

    def _build_order_graph(self):
        graph = StateGraph(OrderWorkflowState)
        graph.add_node("parse_and_prioritise", self._node_parse_and_prioritise)
        graph.add_node("reserve_stock", self._node_reserve_stock)
        graph.add_node("assign_and_route", self._node_assign_and_route)
        graph.add_node("escalate_to_approval", self._node_escalate_to_approval)
        graph.add_node("finalize_log", self._node_finalize_log)

        graph.add_edge(START, "parse_and_prioritise")
        graph.add_conditional_edges(
            "parse_and_prioritise",
            self._after_demand,
            {
                "duplicate": "finalize_log",
                "proceed": "reserve_stock",
            },
        )
        graph.add_conditional_edges(
            "reserve_stock",
            self._after_inventory,
            {
                "reserved": "assign_and_route",
                "conflict": "escalate_to_approval",
            },
        )
        graph.add_conditional_edges(
            "assign_and_route",
            self._after_dispatch,
            {
                "dispatched": "finalize_log",
                "needs_approval": "escalate_to_approval",
                "unreachable": "finalize_log",
            },
        )
        graph.add_edge("escalate_to_approval", "finalize_log")
        graph.add_edge("finalize_log", END)
        return graph.compile()

    # ------------------------------------------------------------------
    # LangGraph nodes & routing conditions
    # ------------------------------------------------------------------

    def _node_parse_and_prioritise(self, state: OrderWorkflowState) -> Dict[str, Any]:
        db = state["db"]
        demand_out = self.demand_agent.run(db, state["demand_input"])

        if demand_out.is_duplicate and demand_out.duplicate_order_id:
            return {
                "demand_out": demand_out,
                "order_id": demand_out.duplicate_order_id,
                "terminal_status": "duplicate",
                "summary": demand_out.reason,
                "used_llm": demand_out.used_llm,
                "is_fallback": demand_out.is_fallback,
            }

        order_id = f"ord-{uuid.uuid4().hex[:8]}"
        req_hash = self.demand_agent.compute_request_hash(demand_out.site_id, demand_out.items_requested)
        order = ReliefOrder(
            id=order_id,
            site_id=demand_out.site_id,
            raw_request_text=state.get("raw_text"),
            request_hash=req_hash,
            items_requested=demand_out.items_requested,
            items_allocated={},
            urgency=demand_out.urgency,
            people_affected=demand_out.people_affected,
            vulnerability=demand_out.vulnerability,
            wait_minutes=0.0,
            priority_score=demand_out.priority_score,
            status=OrderStatus.PARSED.value,
            is_medical_or_rescue=demand_out.is_medical_or_rescue,
            is_simulated=True,
        )
        db.add(order)
        db.flush()

        return {
            "demand_out": demand_out,
            "order_id": order_id,
            "used_llm": demand_out.used_llm,
            "is_fallback": demand_out.is_fallback,
        }

    @staticmethod
    def _after_demand(state: OrderWorkflowState) -> str:
        if state.get("terminal_status") == "duplicate":
            return "duplicate"
        return "proceed"

    def _node_reserve_stock(self, state: OrderWorkflowState) -> Dict[str, Any]:
        db = state["db"]
        order = db.get(ReliefOrder, state["order_id"])
        site = db.get(ReliefSite, order.site_id)
        inv_out = self.inventory_agent.check_and_reserve(
            db,
            InventoryCheckInput(
                order_id=order.id,
                items_requested=order.items_requested,
                allow_partial=False,
            ),
            site=site,
        )
        if inv_out.success and inv_out.allocations:
            order.items_allocated = inv_out.allocations[0].allocated
            order.assigned_warehouse_id = inv_out.allocations[0].warehouse_id
            order.partial_fulfilment = inv_out.partial_fulfilment
            order.status = OrderStatus.RESERVED.value
            db.flush()
        return {"inventory_out": inv_out}

    @staticmethod
    def _after_inventory(state: OrderWorkflowState) -> str:
        inv_out = state["inventory_out"]
        if inv_out.success:
            return "reserved"
        return "conflict"

    def _node_assign_and_route(self, state: OrderWorkflowState) -> Dict[str, Any]:
        db = state["db"]
        order = db.get(ReliefOrder, state["order_id"])
        inv_out = state["inventory_out"]
        alloc = inv_out.allocations[0]

        dsp_out = self.dispatch_agent.plan_dispatch(
            db,
            order=order,
            warehouse_id=alloc.warehouse_id,
            items_allocated=alloc.allocated,
            allow_medium_route=False,
        )

        # If first warehouse had no vehicle or blocked route, try alternative warehouses
        if not dsp_out.planned and not dsp_out.requires_approval:
            site = db.get(ReliefSite, order.site_id)
            for alt_wh in rank_warehouses_for_site(db, site):
                if alt_wh.id == alloc.warehouse_id:
                    continue
                # Release current reservation and test alternative warehouse
                self.inventory_agent.release(db, order.id, f"Trying alternative warehouse {alt_wh.id}")
                alt_inv = self.inventory_agent.check_and_reserve(
                    db,
                    InventoryCheckInput(
                        order_id=order.id,
                        items_requested=order.items_requested,
                        preferred_warehouse_id=alt_wh.id,
                        allow_partial=False,
                    ),
                    site=site,
                )
                if alt_inv.success and alt_inv.allocations:
                    alt_alloc = alt_inv.allocations[0]
                    alt_dsp = self.dispatch_agent.plan_dispatch(
                        db,
                        order=order,
                        warehouse_id=alt_alloc.warehouse_id,
                        items_allocated=alt_alloc.allocated,
                        allow_medium_route=False,
                    )
                    if alt_dsp.planned or alt_dsp.requires_approval:
                        order.items_allocated = alt_alloc.allocated
                        order.assigned_warehouse_id = alt_alloc.warehouse_id
                        return {"inventory_out": alt_inv, "dispatch_out": alt_dsp}

        if not dsp_out.planned and not dsp_out.requires_approval:
            # Release stock if unreachable so other orders aren't starved
            self.inventory_agent.release(db, order.id, "Released reservation after unreachable route.")
            order.items_allocated = {}
            order.status = OrderStatus.UNREACHABLE.value
            db.flush()
            return {
                "dispatch_out": dsp_out,
                "terminal_status": OrderStatus.UNREACHABLE.value,
                "summary": dsp_out.reason,
            }

        if dsp_out.planned:
            return {
                "dispatch_out": dsp_out,
                "terminal_status": OrderStatus.IN_TRANSIT.value,
                "summary": dsp_out.reason,
            }

        return {"dispatch_out": dsp_out}

    @staticmethod
    def _after_dispatch(state: OrderWorkflowState) -> str:
        dsp_out = state["dispatch_out"]
        if dsp_out.planned:
            return "dispatched"
        if dsp_out.requires_approval:
            return "needs_approval"
        return "unreachable"

    def _node_escalate_to_approval(self, state: OrderWorkflowState) -> Dict[str, Any]:
        db = state["db"]
        order = db.get(ReliefOrder, state["order_id"])
        inv_out = state.get("inventory_out")
        dsp_out = state.get("dispatch_out")

        # Determine trigger type and context
        if dsp_out is not None and dsp_out.approval_trigger is not None:
            trigger = dsp_out.approval_trigger
            context = dsp_out.approval_reason or dsp_out.reason
            # Release reserved stock until human approves risky/medium route
            if order.status == OrderStatus.RESERVED.value:
                self.inventory_agent.release(db, order.id, "Holding stock pending human route approval.")
                order.items_allocated = {}
        elif inv_out is not None and inv_out.scarce_stock_conflict:
            trigger = ApprovalTriggerType.SCARCE_STOCK
            context = inv_out.reason
        else:
            trigger = ApprovalTriggerType.UNSERVABLE_MEDICAL_RESCUE
            context = (dsp_out.reason if dsp_out else None) or (inv_out.reason if inv_out else "Constraint conflict.")

        # Check if an alternative warehouse has full stock available
        alt_wh_id: Optional[str] = None
        if trigger == ApprovalTriggerType.SCARCE_STOCK:
            site = db.get(ReliefSite, order.site_id)
            primary_wh = inv_out.allocations[0].warehouse_id if (inv_out and inv_out.allocations) else None
            for wh in rank_warehouses_for_site(db, site):
                if wh.id == primary_wh:
                    continue
                from app.services.inventory import evaluate_warehouse_stock

                alloc, shortages, _ = evaluate_warehouse_stock(db, wh.id, order.items_requested, order.id)
                if not shortages and alloc:
                    alt_wh_id = wh.id
                    break

        options_llm, used_llm, is_fallback = self.llm.propose_conflict_options(
            trigger_type=trigger.value,
            context_summary=context,
            available_alt_warehouse=alt_wh_id,
        )

        approval_id = f"apr-{uuid.uuid4().hex[:8]}"
        req = ApprovalRequest(
            id=approval_id,
            order_id=order.id,
            dispatch_id=dsp_out.dispatch_id if dsp_out else None,
            trigger_type=trigger.value,
            title=f"{trigger.value.replace('_', ' ').title()} — Order {order.id}",
            summary=options_llm.summary,
            options=[opt.model_dump(mode="json") for opt in options_llm.options],
            recommended_option_id=options_llm.recommended_option_id,
            status=ApprovalStatus.PENDING.value,
        )
        db.add(req)

        order.status = OrderStatus.AWAITING_APPROVAL.value
        order.requires_approval = True
        order.approval_reason = context
        db.flush()

        return {
            "approval_id": approval_id,
            "terminal_status": OrderStatus.AWAITING_APPROVAL.value,
            "summary": f"Escalated {order.id} to Approval Inbox ({trigger.value}).",
            "used_llm": state.get("used_llm", False) or used_llm,
            "is_fallback": state.get("is_fallback", False) or is_fallback,
        }

    def _node_finalize_log(self, state: OrderWorkflowState) -> Dict[str, Any]:
        db = state["db"]
        summary = state.get("summary") or "Order workflow completed."
        headline = f"Order {state.get('order_id', '')} -> {state.get('terminal_status', 'processed')}"
        expl, used_llm, is_fallback = self.llm.explain_decision(headline, summary)

        record_agent_log(
            db,
            agent_name=self.name,
            action="orchestrate_order",
            order_id=state.get("order_id"),
            input_data=state["demand_input"].model_dump(mode="json"),
            output_data={
                "order_id": state.get("order_id"),
                "status": state.get("terminal_status"),
                "approval_id": state.get("approval_id"),
                "headline": expl.headline,
            },
            reason=expl.explanation,
            used_llm=state.get("used_llm", False) or used_llm,
            is_fallback=state.get("is_fallback", False) or is_fallback,
        )
        return {
            "summary": expl.explanation,
            "used_llm": state.get("used_llm", False) or used_llm,
            "is_fallback": state.get("is_fallback", False) or is_fallback,
        }

    # ------------------------------------------------------------------
    # Public orchestration entrypoints
    # ------------------------------------------------------------------

    def submit_order(
        self,
        db: Session,
        demand_input: DemandInput,
    ) -> CoordinatorOutput:
        """Run the LangGraph order workflow from request -> dispatch or approval."""
        final_state = self._order_graph.invoke(
            {
                "db": db,
                "demand_input": demand_input,
                "raw_text": demand_input.raw_text,
            }
        )
        dsp_out: Optional[DispatchPlanOutput] = final_state.get("dispatch_out")
        approval_id = final_state.get("approval_id")
        order_id = final_state.get("order_id")

        return CoordinatorOutput(
            trigger="new_order",
            handled_order_ids=[order_id] if order_id else [],
            dispatched_ids=[dsp_out.dispatch_id] if (dsp_out and dsp_out.dispatch_id) else [],
            approval_ids=[approval_id] if approval_id else [],
            escalated_order_ids=[order_id] if final_state.get("terminal_status") == "unreachable" and order_id else [],
            summary=final_state.get("summary", "Order processed."),
            used_llm=final_state.get("used_llm", False),
            is_fallback=final_state.get("is_fallback", False),
        )

    def handle_hazard_change(self, db: Session, hazard_id: Optional[str] = None) -> CoordinatorOutput:
        """Re-check every active route and automatically re-plan affected dispatches."""
        active_hazards = db.query(HazardZone).filter(HazardZone.active.is_(True)).all()
        active_dispatches = (
            db.query(Dispatch)
            .filter(Dispatch.status.in_([DispatchStatus.EN_ROUTE.value, DispatchStatus.PLANNED.value]))
            .all()
        )

        rerouted_ids: List[str] = []
        approval_ids: List[str] = []
        escalated_orders: List[str] = []

        for dsp in active_dispatches:
            safe_from_high, max_sev, risk_score, crossed_ids = verify_route_safety(
                dsp.route_geojson, active_hazards
            )
            if safe_from_high and max_sev in (SeverityLevel.NONE, SeverityLevel.LOW):
                continue

            # Route is affected! Compute safe detour from vehicle's current position
            veh = db.get(Vehicle, dsp.vehicle_id)
            order = db.get(ReliefOrder, dsp.order_id)
            site = db.get(ReliefSite, order.site_id) if order else None
            if not veh or not order or not site:
                continue

            new_route = self.routing_agent.run(
                db,
                RoutingInput(
                    origin_lat=veh.current_lat,
                    origin_lon=veh.current_lon,
                    dest_lat=site.lat,
                    dest_lon=site.lon,
                    avoid_severities=[SeverityLevel.HIGH, SeverityLevel.MEDIUM],
                    allow_medium_fallback=False,
                ),
                order_id=order.id,
            )

            if new_route.reachable and new_route.route_geojson:
                dsp.route_geojson = new_route.route_geojson
                dsp.distance_km = new_route.distance_km
                dsp.eta_minutes = new_route.eta_minutes
                dsp.remaining_minutes = new_route.eta_minutes
                dsp.progress_pct = 0.0
                dsp.route_risk_score = new_route.route_risk_score
                dsp.max_hazard_severity_crossed = new_route.max_hazard_severity_crossed.value
                dsp.avoided_hazard_ids = new_route.avoided_hazard_ids
                dsp.routing_source = new_route.routing_source
                dsp.routing_stale = new_route.routing_stale
                rerouted_ids.append(dsp.id)

                record_agent_log(
                    db,
                    agent_name=self.name,
                    action="reroute_active_dispatch",
                    order_id=order.id,
                    input_data={"dispatch_id": dsp.id, "hazard_id": hazard_id, "crossed": crossed_ids},
                    output_data={
                        "new_distance_km": new_route.distance_km,
                        "new_eta_minutes": new_route.eta_minutes,
                        "source": new_route.routing_source,
                    },
                    reason=(
                        f"Hazard change detected on route {dsp.id} (crossed {crossed_ids}); "
                        f"automatically re-planned safe detour ({new_route.distance_km} km)."
                    ),
                )
            else:
                # Check if only medium-severity detour exists -> human approval
                med_route = self.routing_agent.run(
                    db,
                    RoutingInput(
                        origin_lat=veh.current_lat,
                        origin_lon=veh.current_lon,
                        dest_lat=site.lat,
                        dest_lon=site.lon,
                        avoid_severities=[SeverityLevel.HIGH],
                        allow_medium_fallback=True,
                    ),
                    order_id=order.id,
                )
                if med_route.reachable and med_route.max_hazard_severity_crossed == SeverityLevel.MEDIUM:
                    dsp.status = DispatchStatus.AWAITING_APPROVAL.value
                    order.status = OrderStatus.AWAITING_APPROVAL.value
                    order.requires_approval = True
                    order.approval_reason = f"Rerouting around {hazard_id} crosses medium-severity flood zone."
                    opts, _, _ = self.llm.propose_conflict_options(
                        "medium_hazard_reroute", order.approval_reason
                    )
                    apr_id = f"apr-{uuid.uuid4().hex[:8]}"
                    db.add(
                        ApprovalRequest(
                            id=apr_id,
                            order_id=order.id,
                            dispatch_id=dsp.id,
                            trigger_type=ApprovalTriggerType.MEDIUM_HAZARD_REROUTE.value,
                            title=f"Medium Hazard Reroute — {order.id}",
                            summary=opts.summary,
                            options=[o.model_dump(mode="json") for o in opts.options],
                            recommended_option_id=opts.recommended_option_id,
                            status=ApprovalStatus.PENDING.value,
                        )
                    )
                    approval_ids.append(apr_id)
                else:
                    # Completely unreachable without crossing HIGH hazard -> abort dispatch & escalate
                    dsp.status = DispatchStatus.ABORTED.value
                    veh.status = VehicleStatus.AVAILABLE.value
                    veh.active_dispatch_id = None
                    release_order_reservations(db, order.id)
                    order.items_allocated = {}
                    order.status = OrderStatus.UNREACHABLE.value
                    escalated_orders.append(order.id)

                    if order.is_medical_or_rescue:
                        opts, _, _ = self.llm.propose_conflict_options(
                            "unservable_medical_rescue",
                            f"Medical/rescue order {order.id} blocked by high-severity flood {hazard_id}.",
                        )
                        apr_id = f"apr-{uuid.uuid4().hex[:8]}"
                        db.add(
                            ApprovalRequest(
                                id=apr_id,
                                order_id=order.id,
                                trigger_type=ApprovalTriggerType.UNSERVABLE_MEDICAL_RESCUE.value,
                                title=f"Blocked Medical/Rescue Order — {order.id}",
                                summary=opts.summary,
                                options=[o.model_dump(mode="json") for o in opts.options],
                                recommended_option_id=opts.recommended_option_id,
                                status=ApprovalStatus.PENDING.value,
                            )
                        )
                        approval_ids.append(apr_id)

        db.flush()
        summary = (
            f"Hazard re-check complete: rerouted={len(rerouted_ids)}, "
            f"approvals={len(approval_ids)}, unreachable={len(escalated_orders)}."
        )
        record_agent_log(
            db,
            agent_name=self.name,
            action="hazard_recheck_complete",
            input_data={"hazard_id": hazard_id, "checked_dispatches": len(active_dispatches)},
            output_data={
                "rerouted": rerouted_ids,
                "approvals": approval_ids,
                "unreachable": escalated_orders,
            },
            reason=summary,
        )
        return CoordinatorOutput(
            trigger="hazard_change",
            rerouted_dispatch_ids=rerouted_ids,
            approval_ids=approval_ids,
            escalated_order_ids=escalated_orders,
            summary=summary,
        )

    def handle_vehicle_breakdown(self, db: Session, vehicle_id: str) -> CoordinatorOutput:
        """Mark a vehicle broken down and reassign its active delivery to another vehicle."""
        veh = self.fleet_agent.report_breakdown(
            db, vehicle_id, f"Vehicle {vehicle_id} suffered mechanical breakdown mid-delivery."
        )
        if veh is None:
            return CoordinatorOutput(
                trigger="vehicle_breakdown",
                summary=f"Vehicle {vehicle_id} not found.",
            )

        active_dsp = (
            db.query(Dispatch)
            .filter(
                Dispatch.vehicle_id == vehicle_id,
                Dispatch.status.in_([DispatchStatus.EN_ROUTE.value, DispatchStatus.PLANNED.value]),
            )
            .first()
        )
        if active_dsp is None:
            return CoordinatorOutput(
                trigger="vehicle_breakdown",
                summary=f"Vehicle {veh.name} marked broken_down (no active dispatch to reassign).",
            )

        order = db.get(ReliefOrder, active_dsp.order_id)
        active_dsp.status = DispatchStatus.REASSIGNED.value
        veh.active_dispatch_id = None
        db.flush()

        if order is None:
            return CoordinatorOutput(trigger="vehicle_breakdown", summary="Broken vehicle dispatch had no order.")

        # Reassign to another available vehicle (same warehouse first, or closest depot with stock/vehicle)
        dsp_out = self.dispatch_agent.plan_dispatch(
            db,
            order=order,
            warehouse_id=active_dsp.warehouse_id,
            items_allocated=order.items_allocated or order.items_requested,
            exclude_vehicle_ids=[vehicle_id],
        )

        # If primary warehouse has no spare vehicle, try moving reservation to another warehouse with vehicle
        if not dsp_out.planned and not dsp_out.requires_approval:
            site = db.get(ReliefSite, order.site_id)
            release_order_reservations(db, order.id)
            for alt_wh in rank_warehouses_for_site(db, site):
                if alt_wh.id == active_dsp.warehouse_id:
                    continue
                alt_inv = self.inventory_agent.check_and_reserve(
                    db,
                    InventoryCheckInput(
                        order_id=order.id,
                        items_requested=order.items_requested,
                        preferred_warehouse_id=alt_wh.id,
                        allow_partial=True,
                    ),
                    site=site,
                )
                if alt_inv.success and alt_inv.allocations:
                    alt_alloc = alt_inv.allocations[0]
                    alt_dsp = self.dispatch_agent.plan_dispatch(
                        db,
                        order=order,
                        warehouse_id=alt_alloc.warehouse_id,
                        items_allocated=alt_alloc.allocated,
                        exclude_vehicle_ids=[vehicle_id],
                    )
                    if alt_dsp.planned:
                        order.items_allocated = alt_alloc.allocated
                        order.assigned_warehouse_id = alt_alloc.warehouse_id
                        dsp_out = alt_dsp
                        break

        if dsp_out.planned and dsp_out.dispatch_id:
            summary = (
                f"Vehicle {veh.name} broke down; reassigned order {order.id} to "
                f"vehicle {dsp_out.vehicle_id} (dispatch {dsp_out.dispatch_id})."
            )
            record_agent_log(
                db,
                agent_name=self.name,
                action="reassign_after_breakdown",
                order_id=order.id,
                input_data={"broken_vehicle_id": vehicle_id, "old_dispatch_id": active_dsp.id},
                output_data={"new_dispatch_id": dsp_out.dispatch_id, "new_vehicle_id": dsp_out.vehicle_id},
                reason=summary,
            )
            return CoordinatorOutput(
                trigger="vehicle_breakdown",
                handled_order_ids=[order.id],
                dispatched_ids=[dsp_out.dispatch_id],
                summary=summary,
            )

        # Escalate if no replacement vehicle could be found
        order.status = OrderStatus.AWAITING_APPROVAL.value
        order.requires_approval = True
        order.approval_reason = f"Vehicle {veh.name} broke down and no safe replacement vehicle is available."
        opts, _, _ = self.llm.propose_conflict_options("unservable_medical_rescue", order.approval_reason)
        apr_id = f"apr-{uuid.uuid4().hex[:8]}"
        db.add(
            ApprovalRequest(
                id=apr_id,
                order_id=order.id,
                trigger_type=ApprovalTriggerType.UNSERVABLE_MEDICAL_RESCUE.value,
                title=f"Vehicle Breakdown Escalation — {order.id}",
                summary=opts.summary,
                options=[o.model_dump(mode="json") for o in opts.options],
                recommended_option_id=opts.recommended_option_id,
                status=ApprovalStatus.PENDING.value,
            )
        )
        db.flush()
        return CoordinatorOutput(
            trigger="vehicle_breakdown",
            handled_order_ids=[order.id],
            approval_ids=[apr_id],
            summary=order.approval_reason,
        )

    def handle_approval_resolution(
        self,
        db: Session,
        approval: ApprovalRequest,
        decision: str,
        chosen_option_id: Optional[str] = None,
        human_note: Optional[str] = None,
    ) -> CoordinatorOutput:
        """Execute human operator decision from the Approval Inbox."""
        now = datetime.now(timezone.utc)
        order = db.get(ReliefOrder, approval.order_id)
        approval.resolved_at = now
        approval.human_note = human_note
        approval.chosen_option_id = chosen_option_id or approval.recommended_option_id

        if decision == "reject" or order is None:
            approval.status = ApprovalStatus.REJECTED.value
            if order is not None:
                release_order_reservations(db, order.id)
                order.status = OrderStatus.CANCELLED.value
                order.requires_approval = False
            db.flush()
            record_agent_log(
                db,
                agent_name=self.name,
                action="approval_rejected",
                order_id=approval.order_id,
                input_data={"approval_id": approval.id, "human_note": human_note},
                output_data={"status": "cancelled"},
                reason="Human operator rejected approval request; order cancelled and stock released.",
            )
            return CoordinatorOutput(
                trigger="approval_resolved",
                handled_order_ids=[approval.order_id],
                summary=f"Approval {approval.id} rejected; order {approval.order_id} cancelled.",
            )

        # Approved: locate chosen option action
        chosen_opt = None
        for opt in approval.options:
            if opt.get("id") == approval.chosen_option_id:
                chosen_opt = opt
                break
        if chosen_opt is None and approval.options:
            chosen_opt = approval.options[0]

        action = (chosen_opt or {}).get("action", "partial_fulfil")
        approval.status = ApprovalStatus.APPROVED.value
        order.requires_approval = False

        dispatched_ids: List[str] = []
        site = db.get(ReliefSite, order.site_id)

        if action == "hold_order":
            order.status = OrderStatus.PENDING.value
            summary = f"Order {order.id} placed on hold per supervisor decision."
        elif action == "escalate_external":
            order.status = OrderStatus.UNREACHABLE.value
            order.notes = "Escalated to external NDRF / boat rescue staging."
            summary = f"Order {order.id} escalated to NDRF / external rescue."
        elif action == "allow_medium_route":
            # Resume existing dispatch or create one allowing medium-severity crossing
            if approval.dispatch_id:
                dsp = db.get(Dispatch, approval.dispatch_id)
                if dsp is not None:
                    veh = db.get(Vehicle, dsp.vehicle_id)
                    new_r = self.routing_agent.run(
                        db,
                        RoutingInput(
                            origin_lat=veh.current_lat,
                            origin_lon=veh.current_lon,
                            dest_lat=site.lat,
                            dest_lon=site.lon,
                            avoid_severities=[SeverityLevel.HIGH],
                            allow_medium_fallback=True,
                        ),
                        order_id=order.id,
                    )
                    if new_r.reachable and new_r.route_geojson:
                        dsp.route_geojson = new_r.route_geojson
                        dsp.distance_km = new_r.distance_km
                        dsp.eta_minutes = new_r.eta_minutes
                        dsp.remaining_minutes = new_r.eta_minutes
                        dsp.route_risk_score = new_r.route_risk_score
                        dsp.max_hazard_severity_crossed = new_r.max_hazard_severity_crossed.value
                        dsp.status = DispatchStatus.EN_ROUTE.value
                        order.status = OrderStatus.IN_TRANSIT.value
                        dispatched_ids.append(dsp.id)
            else:
                inv_out = self.inventory_agent.check_and_reserve(
                    db,
                    InventoryCheckInput(order_id=order.id, items_requested=order.items_requested, allow_partial=True),
                    site=site,
                )
                if inv_out.success and inv_out.allocations:
                    alloc = inv_out.allocations[0]
                    order.items_allocated = alloc.allocated
                    dsp_out = self.dispatch_agent.plan_dispatch(
                        db, order, alloc.warehouse_id, alloc.allocated, allow_medium_route=True
                    )
                    if dsp_out.dispatch_id:
                        dispatched_ids.append(dsp_out.dispatch_id)
            summary = f"Approved cautious medium-hazard transit for {order.id}."
        else:
            # partial_fulfil or source_alternative_warehouse
            pref_wh = (chosen_opt or {}).get("metadata", {}).get("warehouse_id")
            if not pref_wh and action == "source_alternative_warehouse":
                for wh in rank_warehouses_for_site(db, site):
                    from app.services.inventory import evaluate_warehouse_stock

                    alloc, shortages, _ = evaluate_warehouse_stock(db, wh.id, order.items_requested, order.id)
                    if not shortages and alloc:
                        pref_wh = wh.id
                        break

            # Reserve cleanly (allowing partial if partial_fulfil, or exact from chosen depot)
            from app.services.inventory import evaluate_warehouse_stock

            target_wh = pref_wh or rank_warehouses_for_site(db, site)[0].id
            alloc, shortages, _ = evaluate_warehouse_stock(db, target_wh, order.items_requested, order.id)
            if alloc:
                reserve_stock_atomic(db, order.id, target_wh, alloc)
                order.items_allocated = alloc
                order.assigned_warehouse_id = target_wh
                order.partial_fulfilment = bool(shortages)
                dsp_out = self.dispatch_agent.plan_dispatch(
                    db, order, target_wh, alloc, allow_medium_route=True
                )
                if dsp_out.dispatch_id:
                    dispatched_ids.append(dsp_out.dispatch_id)
                summary = f"Executed supervisor option '{action}' from {target_wh} for {order.id}."
            else:
                order.status = OrderStatus.PENDING.value
                summary = f"No stock at {target_wh}; order {order.id} returned to queue."

        db.flush()
        record_agent_log(
            db,
            agent_name=self.name,
            action="approval_executed",
            order_id=order.id,
            input_data={"approval_id": approval.id, "option": action},
            output_data={"order_status": order.status, "dispatched_ids": dispatched_ids},
            reason=summary,
        )
        return CoordinatorOutput(
            trigger="approval_resolved",
            handled_order_ids=[order.id],
            dispatched_ids=dispatched_ids,
            summary=summary,
        )
