"""FastAPI REST & WebSocket endpoints for the Hyderabad Flood Relief platform."""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.agents.coordinator_agent import CoordinatorAgent
from app.db.database import get_db
from app.db.models import (
    ApprovalRequest,
    Dispatch,
    ReliefOrder,
    SimulationState,
    Vehicle,
    Warehouse,
)
from app.schemas.agents import DemandInput, WeatherHazardInput
from app.schemas.common import DispatchStatus, OrderStatus, SeverityLevel, VehicleStatus
from app.schemas.domain import ApprovalDecisionRequest, ReliefOrderCreateRequest
from app.seed.seed_hyderabad import seed_database
from app.services.audit import record_agent_log
from app.services.inventory import release_order_reservations
from app.services.simulation import build_state_snapshot, step_simulation, ws_manager

router = APIRouter()
coordinator = CoordinatorAgent()


class SpeedUpdateRequest(BaseModel):
    speed: float = Field(..., ge=0.25, le=10.0)


class InjectFloodRequest(BaseModel):
    lat: Optional[float] = None
    lon: Optional[float] = None
    severity: SeverityLevel = SeverityLevel.HIGH
    radius_m: float = Field(default=700.0, ge=150.0, le=5000.0)
    name: Optional[str] = None
    reason: Optional[str] = None


class BreakVehicleRequest(BaseModel):
    vehicle_id: Optional[str] = None


def _ensure_seeded(db: Session) -> None:
    """Guarantee baseline seed exists (critical on ephemeral /tmp cold starts)."""
    if db.query(Warehouse).count() == 0:
        seed_database(db, reset=False)


@router.get("/api/state")
def get_full_state(db: Session = Depends(get_db)) -> dict:
    _ensure_seeded(db)
    return build_state_snapshot(db)


@router.post("/api/orders")
async def create_order(payload: ReliefOrderCreateRequest, db: Session = Depends(get_db)) -> dict:
    _ensure_seeded(db)
    if not payload.raw_text and not payload.items_requested:
        raise HTTPException(status_code=400, detail="Provide raw_text or items_requested.")

    result = coordinator.submit_order(
        db,
        DemandInput(
            raw_text=payload.raw_text,
            site_id=payload.site_id,
            items_requested=payload.items_requested,
            urgency=payload.urgency,
            people_affected=payload.people_affected,
            is_medical_or_rescue=payload.is_medical_or_rescue,
        ),
    )
    db.commit()
    snapshot = build_state_snapshot(db)
    await ws_manager.broadcast_event("state_snapshot", snapshot)
    return {"result": result.model_dump(mode="json"), "state": snapshot}


@router.post("/api/orders/{order_id}/cancel")
async def cancel_order(order_id: str, db: Session = Depends(get_db)) -> dict:
    _ensure_seeded(db)
    order = db.get(ReliefOrder, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found.")
    if order.status in (OrderStatus.DELIVERED.value, OrderStatus.PARTIALLY_DELIVERED.value):
        raise HTTPException(status_code=400, detail="Delivered orders cannot be cancelled.")

    released = release_order_reservations(db, order.id)
    active_dsp = (
        db.query(Dispatch)
        .filter(
            Dispatch.order_id == order.id,
            Dispatch.status.in_([DispatchStatus.EN_ROUTE.value, DispatchStatus.PLANNED.value, DispatchStatus.AWAITING_APPROVAL.value]),
        )
        .first()
    )
    if active_dsp is not None:
        active_dsp.status = DispatchStatus.CANCELLED.value
        veh = db.get(Vehicle, active_dsp.vehicle_id)
        if veh is not None and veh.status != VehicleStatus.BROKEN_DOWN.value:
            veh.status = VehicleStatus.AVAILABLE.value
            veh.active_dispatch_id = None

    order.status = OrderStatus.CANCELLED.value
    order.requires_approval = False
    record_agent_log(
        db,
        agent_name="CoordinatorAgent",
        action="order_cancelled",
        order_id=order.id,
        input_data={"order_id": order.id},
        output_data={"released_units": released},
        reason=f"Order {order.id} cancelled; released {released} reserved units back to available stock.",
    )
    db.commit()
    snapshot = build_state_snapshot(db)
    await ws_manager.broadcast_event("state_snapshot", snapshot)
    return {"cancelled": True, "released_units": released, "state": snapshot}


@router.post("/api/approvals/{approval_id}/resolve")
async def resolve_approval(
    approval_id: str,
    payload: ApprovalDecisionRequest,
    db: Session = Depends(get_db),
) -> dict:
    _ensure_seeded(db)
    apr = db.get(ApprovalRequest, approval_id)
    if apr is None:
        raise HTTPException(status_code=404, detail="Approval request not found.")
    if apr.status != "pending":
        raise HTTPException(status_code=400, detail=f"Approval already {apr.status}.")

    result = coordinator.handle_approval_resolution(
        db,
        approval=apr,
        decision=payload.decision,
        chosen_option_id=payload.chosen_option_id,
        human_note=payload.human_note,
    )
    db.commit()
    snapshot = build_state_snapshot(db)
    await ws_manager.broadcast_event("state_snapshot", snapshot)
    return {"result": result.model_dump(mode="json"), "state": snapshot}


@router.post("/api/sim/start")
async def sim_start(db: Session = Depends(get_db)) -> dict:
    _ensure_seeded(db)
    sim = db.get(SimulationState, 1)
    sim.status = "running"
    db.commit()
    snapshot = build_state_snapshot(db)
    await ws_manager.broadcast_event("state_snapshot", snapshot)
    return snapshot


@router.post("/api/sim/pause")
async def sim_pause(db: Session = Depends(get_db)) -> dict:
    _ensure_seeded(db)
    sim = db.get(SimulationState, 1)
    sim.status = "paused"
    db.commit()
    snapshot = build_state_snapshot(db)
    await ws_manager.broadcast_event("state_snapshot", snapshot)
    return snapshot


@router.post("/api/sim/speed")
async def sim_speed(payload: SpeedUpdateRequest, db: Session = Depends(get_db)) -> dict:
    _ensure_seeded(db)
    sim = db.get(SimulationState, 1)
    sim.speed = payload.speed
    db.commit()
    snapshot = build_state_snapshot(db)
    await ws_manager.broadcast_event("state_snapshot", snapshot)
    return snapshot


@router.post("/api/sim/tick")
async def sim_tick(ticks: int = 1, db: Session = Depends(get_db)) -> dict:
    _ensure_seeded(db)
    sim = db.get(SimulationState, 1)
    if sim is not None and sim.status == "paused" and ticks == 1:
        # Allow explicit step-tick even if paused
        pass
    tick_res = step_simulation(db, ticks=max(1, min(ticks, 25)))
    db.commit()
    snapshot = build_state_snapshot(db)
    await ws_manager.broadcast_event("state_snapshot", snapshot)
    return {"tick": tick_res, "state": snapshot}


@router.post("/api/sim/reset")
async def sim_reset(db: Session = Depends(get_db)) -> dict:
    seed_database(db, reset=True)
    snapshot = build_state_snapshot(db)
    await ws_manager.broadcast_event("state_snapshot", snapshot)
    return snapshot


@router.post("/api/sim/inject-flood")
async def sim_inject_flood(payload: InjectFloodRequest, db: Session = Depends(get_db)) -> dict:
    _ensure_seeded(db)
    target_lat = payload.lat
    target_lon = payload.lon

    # If caller didn't specify coords, inject directly across the midpoint of an active route
    if target_lat is None or target_lon is None:
        active_dsp = (
            db.query(Dispatch)
            .filter(Dispatch.status == DispatchStatus.EN_ROUTE.value)
            .order_by(Dispatch.created_at.desc())
            .first()
        )
        if active_dsp and active_dsp.route_geojson:
            coords = active_dsp.route_geojson.get("coordinates", [])
            if coords:
                mid = coords[len(coords) // 2]
                target_lon, target_lat = float(mid[0]), float(mid[1])
        if target_lat is None or target_lon is None:
            # Default: Nampally–Begumpet arterial corridor
            target_lat, target_lon = 17.4080, 78.4680

    wh_out = coordinator.weather_agent.run(
        db,
        WeatherHazardInput(
            inject_hazard_lat=target_lat,
            inject_hazard_lon=target_lon,
            inject_severity=payload.severity,
            inject_radius_m=payload.radius_m,
            inject_name=payload.name or f"Injected Flash Flood ({payload.severity.value.upper()})",
            inject_reason=payload.reason or "Scenario-injected urban flash flood along active relief corridor.",
        ),
    )
    recheck = coordinator.handle_hazard_change(db, hazard_id=wh_out.newly_created_hazard_id)
    db.commit()
    snapshot = build_state_snapshot(db)
    await ws_manager.broadcast_event("state_snapshot", snapshot)
    return {
        "hazard": wh_out.model_dump(mode="json"),
        "recheck": recheck.model_dump(mode="json"),
        "state": snapshot,
    }


@router.post("/api/sim/break-vehicle")
async def sim_break_vehicle(payload: BreakVehicleRequest, db: Session = Depends(get_db)) -> dict:
    _ensure_seeded(db)
    target_veh_id = payload.vehicle_id
    if not target_veh_id:
        active_dsp = (
            db.query(Dispatch)
            .filter(Dispatch.status == DispatchStatus.EN_ROUTE.value)
            .order_by(Dispatch.created_at.desc())
            .first()
        )
        if active_dsp:
            target_veh_id = active_dsp.vehicle_id
        else:
            veh = db.query(Vehicle).filter(Vehicle.status == VehicleStatus.AVAILABLE.value).first()
            target_veh_id = veh.id if veh else None

    if not target_veh_id:
        raise HTTPException(status_code=400, detail="No active or available vehicle to break down.")

    res = coordinator.handle_vehicle_breakdown(db, target_veh_id)
    db.commit()
    snapshot = build_state_snapshot(db)
    await ws_manager.broadcast_event("state_snapshot", snapshot)
    return {"result": res.model_dump(mode="json"), "state": snapshot}


@router.post("/api/sim/demand-surge")
async def sim_demand_surge(db: Session = Depends(get_db)) -> dict:
    """Inject a realistic multi-order Hyderabad flood surge including a scarce-stock conflict."""
    _ensure_seeded(db)
    results = []
    surge_requests = [
        DemandInput(
            raw_text="65 families stranded near Charminar Old City Shelter, urgent food kits and water needed",
            site_id="site-06",
            items_requested={"water": 65, "food_kits": 40},
            urgency=4,
            people_affected=65,
            is_medical_or_rescue=False,
        ),
        DemandInput(
            raw_text="Major trauma surge at Osmania General Hospital: 125 medicine packs and 60 water cases needed urgently",
            site_id="site-01",
            items_requested={"medicine": 125, "water": 60},
            urgency=5,
            people_affected=125,
            is_medical_or_rescue=True,
        ),
        DemandInput(
            raw_text="50 residents waterlogged at Moosarambagh Bridge Camp need rescue equipment and blankets",
            site_id="site-11",
            items_requested={"rescue_equipment": 10, "blankets": 30},
            urgency=4,
            people_affected=50,
            is_medical_or_rescue=True,
        ),
    ]
    for req in surge_requests:
        results.append(coordinator.submit_order(db, req).model_dump(mode="json"))
    db.commit()
    snapshot = build_state_snapshot(db)
    await ws_manager.broadcast_event("state_snapshot", snapshot)
    return {"results": results, "state": snapshot}


@router.post("/api/weather/refresh")
async def refresh_weather(db: Session = Depends(get_db)) -> dict:
    _ensure_seeded(db)
    wh_out = coordinator.weather_agent.run(db, WeatherHazardInput(force_refresh=True))
    db.commit()
    snapshot = build_state_snapshot(db)
    await ws_manager.broadcast_event("state_snapshot", snapshot)
    return {"weather_hazard": wh_out.model_dump(mode="json"), "state": snapshot}


@router.websocket("/ws/live")
async def websocket_live(websocket: WebSocket, db: Session = Depends(get_db)) -> None:
    _ensure_seeded(db)
    await ws_manager.connect(websocket)
    try:
        await websocket.send_json(
            {
                "event_type": "state_snapshot",
                "payload": build_state_snapshot(db),
            }
        )
        while True:
            # Keep socket alive; respond to ping messages
            msg = await websocket.receive_text()
            if msg == "ping":
                await websocket.send_json({"event_type": "pong", "payload": {}})
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)
    except Exception:
        ws_manager.disconnect(websocket)
