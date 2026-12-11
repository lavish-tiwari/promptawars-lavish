"""Deterministic fleet selection and vehicle breakdown management."""

from typing import List, Optional

from sqlalchemy.orm import Session

from app.db.models import Vehicle
from app.schemas.agents import FleetSelectInput, FleetSelectOutput
from app.schemas.common import VehicleStatus


def select_best_vehicle(db: Session, req: FleetSelectInput) -> FleetSelectOutput:
    """Select the highest-suitability available vehicle for a warehouse & payload."""
    candidates = (
        db.query(Vehicle)
        .filter(
            Vehicle.status == VehicleStatus.AVAILABLE.value,
            Vehicle.fuel_pct >= 15.0,
        )
        .all()
    )
    excluded = set(req.exclude_vehicle_ids)
    candidates = [v for v in candidates if v.id not in excluded]

    # Prefer vehicles homed at the assigned warehouse with enough capacity
    viable = [v for v in candidates if v.capacity_units >= req.required_units]
    if not viable:
        # Fallback: largest available vehicle (supports partial/split check)
        viable = candidates

    if not viable:
        return FleetSelectOutput(
            found=False,
            reason="No available vehicles with sufficient fuel (>=15%).",
        )

    def _score(v: Vehicle) -> tuple:
        same_wh = 1 if v.home_warehouse_id == req.warehouse_id else 0
        fits_load = 1 if v.capacity_units >= req.required_units else 0
        med_match = 1 if (req.is_medical_or_rescue and v.vehicle_type in ("medical_van", "rescue_4x4")) else 0
        # Minimize excess capacity waste when load fits, prefer higher fuel
        waste_penalty = -(abs(v.capacity_units - req.required_units))
        return (same_wh, fits_load, med_match, v.fuel_pct, waste_penalty)

    best = max(viable, key=_score)
    if best.capacity_units < req.required_units:
        return FleetSelectOutput(
            found=False,
            reason=(
                f"Largest available vehicle {best.name} has capacity {best.capacity_units} "
                f"< required {req.required_units} units."
            ),
        )

    return FleetSelectOutput(
        found=True,
        vehicle_id=best.id,
        vehicle_name=best.name,
        capacity_units=best.capacity_units,
        fuel_pct=best.fuel_pct,
        reason=(
            f"Selected {best.name} ({best.vehicle_type}, cap {best.capacity_units}, "
            f"fuel {best.fuel_pct:.0f}%, depot {best.home_warehouse_id})."
        ),
    )


def mark_vehicle_broken_down(db: Session, vehicle_id: str) -> Optional[Vehicle]:
    """Mark a vehicle as broken_down and return it."""
    veh = db.get(Vehicle, vehicle_id)
    if veh is None:
        return None
    veh.status = VehicleStatus.BROKEN_DOWN.value
    db.flush()
    return veh
