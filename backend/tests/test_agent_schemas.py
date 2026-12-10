"""Tests for typed I/O contracts of all 7 agents and LLM structured outputs."""

import pytest
from pydantic import ValidationError

from app.schemas.agents import (
    ConflictOptionsLLM,
    CoordinatorInput,
    CoordinatorOutput,
    DecisionExplanationLLM,
    DemandInput,
    DemandOutput,
    DispatchPlanInput,
    DispatchPlanOutput,
    FleetSelectInput,
    FleetSelectOutput,
    InventoryCheckInput,
    InventoryCheckOutput,
    ParsedRequestLLM,
    RoutingInput,
    RoutingOutput,
    WeatherHazardInput,
    WeatherHazardOutput,
)
from app.schemas.common import ApprovalTriggerType, SeverityLevel, SupplyType
from app.schemas.domain import ApprovalOption


def test_llm_schemas_enforce_constraints():
    parsed = ParsedRequestLLM(
        site_hint="Chaderghat",
        items_requested={SupplyType.WATER: 40, SupplyType.MEDICINE: 20},
        urgency=5,
        people_affected=40,
        is_medical_or_rescue=True,
        summary="40 stranded people needing water and medicine near Chaderghat.",
    )
    assert parsed.urgency == 5
    assert parsed.items_requested[SupplyType.WATER] == 40

    with pytest.raises(ValidationError):
        ParsedRequestLLM(urgency=9, people_affected=10)

    with pytest.raises(ValidationError):
        ParsedRequestLLM(urgency=3, people_affected=0)

    explanation = DecisionExplanationLLM(
        headline="Dispatched Central Medical Van M-1",
        explanation="Closest available medical vehicle with safe hazard-free route.",
    )
    assert "Medical Van" in explanation.headline

    conflict = ConflictOptionsLLM(
        summary="South hub has only 18 medicine packs vs 30 requested.",
        options=[
            ApprovalOption(
                id="opt-partial",
                label="Partial Dispatch (18 packs) + Backorder",
                description="Send 18 available packs immediately and queue 12 from Central.",
                action="partial_fulfil",
            ),
            ApprovalOption(
                id="opt-reroute-central",
                label="Source All 30 from Central Depot",
                description="Use Central Depot stock with slightly longer ETA.",
                action="source_alternative_warehouse",
            ),
        ],
        recommended_option_id="opt-reroute-central",
    )
    assert len(conflict.options) == 2


def test_all_seven_agent_io_schemas():
    wh_in = WeatherHazardInput(force_refresh=True)
    wh_out = WeatherHazardOutput(
        precipitation_mm=12.4,
        condition_label="Rain",
        weather_stale=False,
        active_hazard_ids=["haz-musi-01"],
        high_severity_count=0,
        medium_severity_count=1,
        reason="Updated from Open-Meteo.",
    )
    assert wh_in.force_refresh and wh_out.medium_severity_count == 1

    dem_in = DemandInput(raw_text="40 people stranded near shelter, need water and medicine")
    dem_out = DemandOutput(
        site_id="site-04",
        items_requested={"water": 40, "medicine": 20},
        urgency=5,
        people_affected=40,
        vulnerability=0.82,
        priority_score=86.4,
        is_medical_or_rescue=True,
        reason="High urgency medical & water request.",
    )
    assert dem_in.raw_text and dem_out.priority_score > 80

    inv_in = InventoryCheckInput(order_id="ord-1", items_requested={"water": 40})
    inv_out = InventoryCheckOutput(
        success=True,
        partial_fulfilment=False,
        scarce_stock_conflict=False,
        reason="Reserved 40 water from wh-central.",
    )
    assert inv_in.allow_partial and inv_out.success

    flt_in = FleetSelectInput(warehouse_id="wh-central", required_units=40, is_medical_or_rescue=True)
    flt_out = FleetSelectOutput(
        found=True,
        vehicle_id="veh-02",
        vehicle_name="Central Medical Van M-1",
        capacity_units=120,
        fuel_pct=88.0,
        reason="Selected medical van.",
    )
    assert flt_in.is_medical_or_rescue and flt_out.found

    rte_in = RoutingInput(
        origin_lat=17.4370, origin_lon=78.4565, dest_lat=17.3820, dest_lon=78.4925
    )
    rte_out = RoutingOutput(
        reachable=True,
        distance_km=8.2,
        eta_minutes=15.5,
        route_risk_score=0.1,
        max_hazard_severity_crossed=SeverityLevel.NONE,
        routing_source="openrouteservice",
        reason="Safe route computed avoiding hazards.",
    )
    assert SeverityLevel.HIGH in rte_in.avoid_severities and rte_out.reachable

    dsp_in = DispatchPlanInput(
        order_id="ord-1", site_id="site-04", items_requested={"water": 40}
    )
    dsp_out = DispatchPlanOutput(
        planned=True,
        dispatch_id="dsp-1",
        warehouse_id="wh-central",
        vehicle_id="veh-02",
        requires_approval=False,
        approval_trigger=None,
        routing_output=rte_out,
        reason="Auto-dispatched low-risk order.",
    )
    assert dsp_in.order_id == "ord-1" and dsp_out.planned

    crd_in = CoordinatorInput(trigger="new_order", raw_text="need water")
    crd_out = CoordinatorOutput(
        trigger="new_order",
        handled_order_ids=["ord-1"],
        dispatched_ids=["dsp-1"],
        summary="Processed order ord-1 and dispatched veh-02.",
    )
    assert crd_in.trigger == "new_order" and len(crd_out.dispatched_ids) == 1
    assert ApprovalTriggerType.SCARCE_STOCK.value == "scarce_stock"
