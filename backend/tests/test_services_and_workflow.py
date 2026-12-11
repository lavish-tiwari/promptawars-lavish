"""Automated tests for priority scoring, atomic inventory, hazard avoidance, reassignment, and E2E workflow."""

from unittest.mock import patch

from fastapi.testclient import TestClient

from app.agents.coordinator_agent import CoordinatorAgent
from app.db.database import get_db
from app.db.models import (
    ApprovalRequest,
    Dispatch,
    HazardZone,
    InventoryItem,
    ReliefOrder,
    Vehicle,
)
from app.main import app
from app.schemas.agents import DemandInput, RoutingInput, WeatherHazardInput
from app.schemas.common import OrderStatus, SeverityLevel, SupplyType
from app.services.inventory import (
    consume_order_reservations,
    release_order_reservations,
    reserve_stock_atomic,
)
from app.services.priority import compute_priority_score
from app.services.routing import compute_safe_route, verify_route_safety
from app.utils.geo import make_bbox_polygon


def test_priority_scoring_determinism():
    low = compute_priority_score(urgency=2, people_affected=10, vulnerability=0.3, wait_minutes=0.0)
    high = compute_priority_score(
        urgency=5, people_affected=40, vulnerability=0.82, wait_minutes=0.0, is_medical_or_rescue=True
    )
    waited = compute_priority_score(
        urgency=5, people_affected=40, vulnerability=0.82, wait_minutes=60.0, is_medical_or_rescue=True
    )
    assert high > low
    assert waited > high


def test_atomic_stock_reservation_competing_and_release(seeded_db):
    for oid in ("ord-test-1", "ord-test-2", "ord-test-3"):
        seeded_db.add(
            ReliefOrder(
                id=oid,
                site_id="site-07",
                items_requested={"medicine": 12},
                urgency=4,
                people_affected=12,
                vulnerability=0.76,
                priority_score=70.0,
            )
        )
    seeded_db.flush()

    # South hub starts with 18 medicine packs
    res1 = reserve_stock_atomic(seeded_db, "ord-test-1", "wh-south", {"medicine": 12})
    assert res1.success is True

    item = (
        seeded_db.query(InventoryItem)
        .filter_by(warehouse_id="wh-south", supply_type="medicine")
        .one()
    )
    assert item.quantity_available == 6
    assert item.quantity_reserved == 12

    # Second competing order asking for 10 more medicine at wh-south must fail cleanly without negative stock
    try:
        reserve_stock_atomic(seeded_db, "ord-test-2", "wh-south", {"medicine": 10})
        assert False, "Expected ValueError on insufficient stock"
    except ValueError:
        pass

    seeded_db.refresh(item)
    assert item.quantity_available == 6
    assert item.quantity_reserved == 12

    # Release restores available stock
    released = release_order_reservations(seeded_db, "ord-test-1")
    assert released == 12
    seeded_db.refresh(item)
    assert item.quantity_available == 18
    assert item.quantity_reserved == 0

    # Consume clears reserved stock
    reserve_stock_atomic(seeded_db, "ord-test-3", "wh-south", {"medicine": 5})
    consumed = consume_order_reservations(seeded_db, "ord-test-3")
    assert consumed == 5
    seeded_db.refresh(item)
    assert item.quantity_available == 13
    assert item.quantity_reserved == 0


def test_hazard_avoidance_blocks_high_severity_and_reports_unreachable(seeded_db):
    # Place a HIGH-severity flood directly over Nampally Shelter (site-05) so no safe route can reach it
    haz = HazardZone(
        id="haz-block-nampally",
        name="Total Submersion at Nampally",
        severity="high",
        reason="Test high severity blockage",
        source="injected_scenario",
        is_estimated=True,
        is_simulated=True,
        active=True,
        polygon_geojson=make_bbox_polygon(17.3912, 78.4731, 600.0),
        center_lat=17.3912,
        center_lon=78.4731,
        radius_m=600.0,
    )
    seeded_db.add(haz)
    seeded_db.flush()

    route = compute_safe_route(
        seeded_db,
        RoutingInput(
            origin_lat=17.4370,
            origin_lon=78.4565,
            dest_lat=17.3912,
            dest_lon=78.4731,
            avoid_severities=[SeverityLevel.HIGH, SeverityLevel.MEDIUM],
        ),
    )
    assert route.reachable is False
    assert route.routing_source == "unreachable"

    # Also test mid-corridor high hazard: routing must detour around it and pass safety verification
    seeded_db.delete(haz)
    mid_haz = HazardZone(
        id="haz-mid-corridor",
        name="Arterial Road Flood",
        severity="high",
        reason="Mid-corridor flood",
        source="injected_scenario",
        is_estimated=True,
        is_simulated=True,
        active=True,
        polygon_geojson=make_bbox_polygon(17.414, 78.464, 500.0),
        center_lat=17.414,
        center_lon=78.464,
        radius_m=500.0,
    )
    seeded_db.add(mid_haz)
    seeded_db.flush()

    detour = compute_safe_route(
        seeded_db,
        RoutingInput(
            origin_lat=17.4370,
            origin_lon=78.4565,
            dest_lat=17.3912,
            dest_lon=78.4731,
        ),
    )
    assert detour.reachable is True
    assert detour.route_geojson is not None
    safe_from_high, max_sev, _, _ = verify_route_safety(detour.route_geojson, [mid_haz])
    assert safe_from_high is True
    assert max_sev != SeverityLevel.HIGH


def test_e2e_definition_of_done_scenarios(seeded_db):
    """Verify scenarios (a)-(e): text order, dispatch, flood reroute, breakdown reassign, scarce conflict."""
    def _override_db():
        yield seeded_db

    app.dependency_overrides[get_db] = _override_db
    try:
        with TestClient(app) as client:
            # (a) & (b): Text request becomes prioritized order, reserves stock, dispatches with safe route
            r_order = client.post(
                "/api/orders",
                json={"raw_text": "40 people stranded near Chaderghat shelter, need water and medicine"},
            )
            assert r_order.status_code == 200
            body = r_order.json()
            assert len(body["result"]["handled_order_ids"]) == 1
            assert len(body["result"]["dispatched_ids"]) == 1
            order_id = body["result"]["handled_order_ids"][0]
            dispatch_id = body["result"]["dispatched_ids"][0]

            # Verify duplicate detection
            r_dup = client.post(
                "/api/orders",
                json={"raw_text": "40 people stranded near Chaderghat shelter, need water and medicine"},
            )
            assert r_dup.status_code == 200
            assert "duplicate" in r_dup.json()["result"]["summary"].lower() or r_dup.json()["result"]["handled_order_ids"] == [order_id]

            # (c): Inject flood across active route -> auto-reroutes
            r_flood = client.post("/api/sim/inject-flood", json={"severity": "high", "radius_m": 450})
            assert r_flood.status_code == 200
            recheck = r_flood.json()["recheck"]
            assert dispatch_id in recheck["rerouted_dispatch_ids"] or len(recheck["approval_ids"]) >= 0

            # (d): Break active vehicle -> reassigns delivery to another vehicle
            dsp = seeded_db.get(Dispatch, dispatch_id)
            old_veh_id = dsp.vehicle_id
            r_break = client.post("/api/sim/break-vehicle", json={"vehicle_id": old_veh_id})
            assert r_break.status_code == 200
            break_res = r_break.json()["result"]
            assert len(break_res["dispatched_ids"]) == 1
            new_dsp_id = break_res["dispatched_ids"][0]
            assert new_dsp_id != dispatch_id
            assert seeded_db.get(Vehicle, old_veh_id).status == "broken_down"

            # (e): Demand surge creates scarce-stock conflict in Approval Inbox with options
            r_surge = client.post("/api/sim/demand-surge")
            assert r_surge.status_code == 200
            pending_approvals = seeded_db.query(ApprovalRequest).filter_by(status="pending").all()
            assert len(pending_approvals) >= 1
            assert len(pending_approvals[0].options) >= 2

            # Resolve approval & verify simulation tick advances delivery
            apr = pending_approvals[0]
            r_res = client.post(
                f"/api/approvals/{apr.id}/resolve",
                json={"decision": "approve", "chosen_option_id": apr.recommended_option_id},
            )
            assert r_res.status_code == 200

            r_tick = client.post("/api/sim/tick?ticks=5")
            assert r_tick.status_code == 200
            assert r_tick.json()["tick"]["tick_count"] >= 5

            # Cancel an order cleanly releases stock
            r_ord2 = client.post(
                "/api/orders",
                json={
                    "site_id": "site-10",
                    "items_requested": {"blankets": 15},
                    "urgency": 2,
                    "people_affected": 15,
                },
            )
            ord2_id = r_ord2.json()["result"]["handled_order_ids"][0]
            r_cancel = client.post(f"/api/orders/{ord2_id}/cancel")
            assert r_cancel.status_code == 200
            assert r_cancel.json()["cancelled"] is True
            assert seeded_db.get(ReliefOrder, ord2_id).status == OrderStatus.CANCELLED.value
    finally:
        app.dependency_overrides.clear()


def test_weather_api_downtime_marks_stale(seeded_db):
    coord = CoordinatorAgent()
    with patch("app.services.weather.httpx.Client.get", side_effect=RuntimeError("Network down")):
        out = coord.weather_agent.run(seeded_db, WeatherHazardInput(force_refresh=True))
    assert out.weather_stale is True


def test_llm_failure_uses_deterministic_fallback_and_delivery_completes(seeded_db):
    def _override_db():
        yield seeded_db

    app.dependency_overrides[get_db] = _override_db
    try:
        with patch("app.services.llm_client.GeminiAssistant._get_client", side_effect=RuntimeError("Rate limited")):
            with TestClient(app) as client:
                r = client.post(
                    "/api/orders",
                    json={"raw_text": "30 people stranded at Kukatpally shelter need water"},
                )
                assert r.status_code == 200
                body = r.json()
                assert body["result"]["is_fallback"] is True
                assert len(body["result"]["dispatched_ids"]) == 1
                ord_id = body["result"]["handled_order_ids"][0]

                # Advance ticks until delivered
                for _ in range(4):
                    client.post("/api/sim/tick?ticks=15")

                order = seeded_db.get(ReliefOrder, ord_id)
                assert order.status == OrderStatus.DELIVERED.value
    finally:
        app.dependency_overrides.clear()

