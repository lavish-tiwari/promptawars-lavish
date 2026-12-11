"""Simulation engine, vehicle interpolation, WebSocket ConnectionManager, and state snapshot builder."""

import asyncio
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Sequence, Tuple

from fastapi import WebSocket
from sqlalchemy.orm import Session, joinedload

from app.config import get_settings
from app.db.database import SessionLocal
from app.db.models import (
    AgentLog,
    ApprovalRequest,
    Dispatch,
    HazardZone,
    ReliefOrder,
    ReliefSite,
    SimulationState,
    Vehicle,
    Warehouse,
    WeatherSnapshot,
)
from app.schemas.common import DispatchStatus, OrderStatus, VehicleStatus
from app.services.audit import record_agent_log
from app.services.inventory import consume_order_reservations, get_shortage_alerts
from app.services.priority import compute_priority_score
from app.utils.geo import (
    geojson_linestring_to_leaflet,
    geojson_polygon_to_leaflet,
    haversine_km,
)


class ConnectionManager:
    """Manages active WebSocket clients and broadcasts live updates."""

    def __init__(self) -> None:
        self.active_connections: List[WebSocket] = []

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self.active_connections.append(websocket)

    def disconnect(self, websocket: WebSocket) -> None:
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)

    async def broadcast_event(self, event_type: str, payload: Dict[str, Any]) -> None:
        if not self.active_connections:
            return
        message = {
            "event_type": event_type,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "payload": payload,
        }
        dead: List[WebSocket] = []
        for conn in list(self.active_connections):
            try:
                await conn.send_json(message)
            except Exception:
                dead.append(conn)
        for conn in dead:
            self.disconnect(conn)


ws_manager = ConnectionManager()


def _interpolate_lon_lat_along_line(
    coords: Sequence[Sequence[float]],
    fraction: float,
) -> Tuple[float, float]:
    """Return interpolated (lat, lon) along a GeoJSON LineString ([lon, lat]) at fraction in [0, 1]."""
    if not coords:
        return 17.3850, 78.4867
    if len(coords) == 1 or fraction <= 0.0:
        return float(coords[0][1]), float(coords[0][0])
    if fraction >= 1.0:
        return float(coords[-1][1]), float(coords[-1][0])

    seg_lengths: List[float] = []
    total_len = 0.0
    for i in range(len(coords) - 1):
        d = haversine_km(coords[i][1], coords[i][0], coords[i + 1][1], coords[i + 1][0])
        seg_lengths.append(d)
        total_len += d

    if total_len <= 1e-9:
        return float(coords[-1][1]), float(coords[-1][0])

    target = fraction * total_len
    accum = 0.0
    for i, seg_d in enumerate(seg_lengths):
        if accum + seg_d >= target or i == len(seg_lengths) - 1:
            local_t = (target - accum) / seg_d if seg_d > 1e-9 else 1.0
            local_t = max(0.0, min(1.0, local_t))
            lon = float(coords[i][0]) + local_t * (float(coords[i + 1][0]) - float(coords[i][0]))
            lat = float(coords[i][1]) + local_t * (float(coords[i + 1][1]) - float(coords[i][1]))
            return round(lat, 6), round(lon, 6)
        accum += seg_d
    return float(coords[-1][1]), float(coords[-1][0])


def step_simulation(db: Session, ticks: int = 1) -> Dict[str, Any]:
    """Advance simulated clock, waiting order priorities, and moving vehicles."""
    sim = db.get(SimulationState, 1)
    if sim is None:
        return {"tick_count": 0, "delivered_orders": []}

    delivered_orders: List[str] = []
    speed = max(0.25, min(10.0, float(sim.speed or 1.0)))
    # Each tick simulates 0.75 * speed minutes of flood logistics time so routes finish cleanly in ~15-30 ticks
    sim_minutes_per_tick = 0.75 * speed

    for _ in range(max(1, ticks)):
        sim.tick_count += 1
        base_time = sim.sim_time
        if base_time.tzinfo is None:
            base_time = base_time.replace(tzinfo=timezone.utc)
        sim.sim_time = base_time + timedelta(minutes=sim_minutes_per_tick)

        # 1. Age waiting orders and update deterministic priority score
        waiting_orders = (
            db.query(ReliefOrder)
            .filter(
                ReliefOrder.status.in_(
                    [
                        OrderStatus.PENDING.value,
                        OrderStatus.PARSED.value,
                        OrderStatus.AWAITING_APPROVAL.value,
                        OrderStatus.UNREACHABLE.value,
                    ]
                )
            )
            .all()
        )
        for ord_row in waiting_orders:
            ord_row.wait_minutes += sim_minutes_per_tick
            ord_row.priority_score = compute_priority_score(
                urgency=ord_row.urgency,
                people_affected=ord_row.people_affected,
                vulnerability=ord_row.vulnerability,
                wait_minutes=ord_row.wait_minutes,
                is_medical_or_rescue=ord_row.is_medical_or_rescue,
            )

        # 2. Move en-route dispatches along their safe GeoJSON LineString
        en_route = (
            db.query(Dispatch)
            .filter(Dispatch.status == DispatchStatus.EN_ROUTE.value)
            .all()
        )
        for dsp in en_route:
            veh = db.get(Vehicle, dsp.vehicle_id)
            order = db.get(ReliefOrder, dsp.order_id)
            if veh is None or veh.status == VehicleStatus.BROKEN_DOWN.value:
                continue

            eta = max(1.0, float(dsp.eta_minutes or 10.0))
            step_pct = (sim_minutes_per_tick / eta) * 100.0
            dsp.progress_pct = min(100.0, round(dsp.progress_pct + step_pct, 2))
            dsp.remaining_minutes = max(0.0, round(eta * (1.0 - dsp.progress_pct / 100.0), 1))

            coords = (dsp.route_geojson or {}).get("coordinates", [])
            new_lat, new_lon = _interpolate_lon_lat_along_line(coords, dsp.progress_pct / 100.0)
            veh.current_lat = new_lat
            veh.current_lon = new_lon
            veh.fuel_pct = max(5.0, round(veh.fuel_pct - 0.15 * speed, 2))

            if dsp.progress_pct >= 100.0:
                dsp.status = DispatchStatus.DELIVERED.value
                dsp.remaining_minutes = 0.0
                veh.status = VehicleStatus.AVAILABLE.value
                veh.active_dispatch_id = None

                if order is not None:
                    consume_order_reservations(db, order.id)
                    order.status = (
                        OrderStatus.PARTIALLY_DELIVERED.value
                        if order.partial_fulfilment
                        else OrderStatus.DELIVERED.value
                    )
                    delivered_orders.append(order.id)
                    record_agent_log(
                        db,
                        agent_name="CoordinatorAgent",
                        action="delivery_completed",
                        order_id=order.id,
                        input_data={"dispatch_id": dsp.id, "vehicle_id": veh.id},
                        output_data={"order_status": order.status, "warehouse_id": dsp.warehouse_id},
                        reason=(
                            f"Vehicle {veh.name} delivered relief supplies for {order.id}; "
                            f"inventory reservation finalized and vehicle returned to available pool."
                        ),
                    )

    db.flush()
    return {
        "tick_count": sim.tick_count,
        "delivered_orders": delivered_orders,
    }


def build_state_snapshot(db: Session) -> Dict[str, Any]:
    """Serialize complete operational state for REST hydration and WebSocket sync."""
    warehouses = (
        db.query(Warehouse)
        .options(joinedload(Warehouse.inventory_items))
        .order_by(Warehouse.id)
        .all()
    )
    vehicles = db.query(Vehicle).order_by(Vehicle.id).all()
    sites = db.query(ReliefSite).order_by(ReliefSite.id).all()
    orders = (
        db.query(ReliefOrder)
        .order_by(ReliefOrder.priority_score.desc(), ReliefOrder.created_at.desc())
        .all()
    )
    dispatches = db.query(Dispatch).order_by(Dispatch.created_at.desc()).all()
    hazards = db.query(HazardZone).filter(HazardZone.active.is_(True)).order_by(HazardZone.created_at.desc()).all()
    weather = (
        db.query(WeatherSnapshot)
        .order_by(WeatherSnapshot.fetched_at.desc(), WeatherSnapshot.id.desc())
        .first()
    )
    approvals = (
        db.query(ApprovalRequest)
        .order_by(ApprovalRequest.status.asc(), ApprovalRequest.created_at.desc())
        .limit(30)
        .all()
    )
    logs = (
        db.query(AgentLog)
        .order_by(AgentLog.timestamp.desc(), AgentLog.id.desc())
        .limit(80)
        .all()
    )
    sim = db.get(SimulationState, 1)

    wh_out = []
    for wh in warehouses:
        items_out = []
        for item in sorted(wh.inventory_items, key=lambda i: i.supply_type):
            items_out.append(
                {
                    "id": item.id,
                    "warehouse_id": item.warehouse_id,
                    "supply_type": item.supply_type,
                    "unit": item.unit,
                    "quantity_available": item.quantity_available,
                    "quantity_reserved": item.quantity_reserved,
                    "low_stock_threshold": item.low_stock_threshold,
                    "is_low_stock": item.quantity_available <= item.low_stock_threshold,
                    "is_simulated": item.is_simulated,
                    "updated_at": item.updated_at.isoformat() if item.updated_at else None,
                }
            )
        wh_out.append(
            {
                "id": wh.id,
                "name": wh.name,
                "zone_name": wh.zone_name,
                "lat": wh.lat,
                "lon": wh.lon,
                "status": wh.status,
                "is_simulated": wh.is_simulated,
                "inventory_items": items_out,
            }
        )

    hazards_out = []
    for h in hazards:
        hazards_out.append(
            {
                "id": h.id,
                "name": h.name,
                "severity": h.severity,
                "reason": h.reason,
                "source": h.source,
                "is_estimated": h.is_estimated,
                "is_simulated": h.is_simulated,
                "active": h.active,
                "polygon_geojson": h.polygon_geojson,
                "leaflet_rings": geojson_polygon_to_leaflet(h.polygon_geojson),
                "center_lat": h.center_lat,
                "center_lon": h.center_lon,
                "radius_m": h.radius_m,
                "created_at": h.created_at.isoformat(),
            }
        )

    dispatches_out = []
    for d in dispatches:
        dispatches_out.append(
            {
                "id": d.id,
                "order_id": d.order_id,
                "warehouse_id": d.warehouse_id,
                "vehicle_id": d.vehicle_id,
                "status": d.status,
                "route_geojson": d.route_geojson,
                "leaflet_path": geojson_linestring_to_leaflet(d.route_geojson),
                "distance_km": d.distance_km,
                "eta_minutes": d.eta_minutes,
                "remaining_minutes": d.remaining_minutes,
                "progress_pct": d.progress_pct,
                "route_risk_score": d.route_risk_score,
                "max_hazard_severity_crossed": d.max_hazard_severity_crossed,
                "avoided_hazard_ids": d.avoided_hazard_ids,
                "routing_source": d.routing_source,
                "routing_stale": d.routing_stale,
                "created_at": d.created_at.isoformat(),
            }
        )

    return {
        "warehouses": wh_out,
        "vehicles": [
            {
                "id": v.id,
                "name": v.name,
                "vehicle_type": v.vehicle_type,
                "home_warehouse_id": v.home_warehouse_id,
                "current_lat": v.current_lat,
                "current_lon": v.current_lon,
                "capacity_units": v.capacity_units,
                "fuel_pct": v.fuel_pct,
                "speed_kmh": v.speed_kmh,
                "status": v.status,
                "active_dispatch_id": v.active_dispatch_id,
                "is_simulated": v.is_simulated,
            }
            for v in vehicles
        ],
        "relief_sites": [
            {
                "id": s.id,
                "name": s.name,
                "site_type": s.site_type,
                "area": s.area,
                "lat": s.lat,
                "lon": s.lon,
                "capacity": s.capacity,
                "current_occupancy": s.current_occupancy,
                "vulnerability_score": s.vulnerability_score,
                "is_simulated": s.is_simulated,
            }
            for s in sites
        ],
        "orders": [
            {
                "id": o.id,
                "site_id": o.site_id,
                "raw_request_text": o.raw_request_text,
                "items_requested": o.items_requested,
                "items_allocated": o.items_allocated,
                "urgency": o.urgency,
                "people_affected": o.people_affected,
                "vulnerability": o.vulnerability,
                "wait_minutes": round(o.wait_minutes, 1),
                "priority_score": o.priority_score,
                "status": o.status,
                "is_medical_or_rescue": o.is_medical_or_rescue,
                "partial_fulfilment": o.partial_fulfilment,
                "requires_approval": o.requires_approval,
                "approval_reason": o.approval_reason,
                "assigned_warehouse_id": o.assigned_warehouse_id,
                "assigned_vehicle_id": o.assigned_vehicle_id,
                "notes": o.notes,
                "is_simulated": o.is_simulated,
                "created_at": o.created_at.isoformat(),
            }
            for o in orders
        ],
        "dispatches": dispatches_out,
        "hazards": hazards_out,
        "weather": (
            {
                "id": weather.id,
                "location_name": weather.location_name,
                "lat": weather.lat,
                "lon": weather.lon,
                "temperature_c": weather.temperature_c,
                "precipitation_mm": weather.precipitation_mm,
                "rain_mm": weather.rain_mm,
                "wind_speed_kmh": weather.wind_speed_kmh,
                "weather_code": weather.weather_code,
                "condition_label": weather.condition_label,
                "source": weather.source,
                "is_stale": weather.is_stale,
                "is_simulated": weather.is_simulated,
                "fetched_at": weather.fetched_at.isoformat(),
            }
            if weather
            else None
        ),
        "approvals": [
            {
                "id": a.id,
                "order_id": a.order_id,
                "dispatch_id": a.dispatch_id,
                "trigger_type": a.trigger_type,
                "title": a.title,
                "summary": a.summary,
                "options": a.options,
                "recommended_option_id": a.recommended_option_id,
                "status": a.status,
                "chosen_option_id": a.chosen_option_id,
                "human_note": a.human_note,
                "created_at": a.created_at.isoformat(),
                "resolved_at": a.resolved_at.isoformat() if a.resolved_at else None,
            }
            for a in approvals
        ],
        "agent_logs": [
            {
                "id": lg.id,
                "timestamp": lg.timestamp.isoformat(),
                "agent_name": lg.agent_name,
                "action": lg.action,
                "order_id": lg.order_id,
                "input_json": lg.input_json,
                "output_json": lg.output_json,
                "reason": lg.reason,
                "used_llm": lg.used_llm,
                "is_fallback": lg.is_fallback,
            }
            for lg in logs
        ],
        "shortage_alerts": get_shortage_alerts(db),
        "simulation": (
            {
                "status": sim.status,
                "speed": sim.speed,
                "tick_count": sim.tick_count,
                "sim_time": sim.sim_time.isoformat(),
                "weather_stale": sim.weather_stale,
                "routing_stale": sim.routing_stale,
                "last_weather_poll": sim.last_weather_poll.isoformat() if sim.last_weather_poll else None,
                "last_ors_call": sim.last_ors_call.isoformat() if sim.last_ors_call else None,
            }
            if sim
            else None
        ),
    }


class SimulationLoopManager:
    """Async background simulation ticker for persistent server deployments."""

    def __init__(self) -> None:
        self._task: Optional[asyncio.Task] = None
        self._running = False

    def start_background_loop(self) -> None:
        if self._task is None or self._task.done():
            self._running = True
            self._task = asyncio.create_task(self._loop())

    async def stop_background_loop(self) -> None:
        self._running = False
        if self._task is not None and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

    async def _loop(self) -> None:
        settings = get_settings()
        while self._running:
            try:
                await asyncio.sleep(settings.sim_tick_interval_seconds)
                if not ws_manager.active_connections:
                    # Check if sim is running even without WS clients
                    pass
                with SessionLocal() as db:
                    sim = db.get(SimulationState, 1)
                    if sim is not None and sim.status == "running":
                        step_simulation(db, ticks=1)
                        db.commit()
                        if ws_manager.active_connections:
                            snapshot = build_state_snapshot(db)
                            await ws_manager.broadcast_event("state_snapshot", snapshot)
            except asyncio.CancelledError:
                break
            except Exception:
                await asyncio.sleep(1.0)


sim_loop_manager = SimulationLoopManager()
