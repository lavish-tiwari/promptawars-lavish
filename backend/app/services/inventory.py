"""Deterministic atomic stock management and shortage detection."""

from typing import Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from app.db.models import InventoryItem, ReliefOrder, ReliefSite, StockReservation, Warehouse
from app.schemas.agents import InventoryCheckOutput, WarehouseAllocation
from app.schemas.common import OrderStatus
from app.utils.geo import haversine_km


def get_shortage_alerts(db: Session) -> List[Dict]:
    """Return all inventory items at or below their low_stock_threshold."""
    items = (
        db.query(InventoryItem)
        .filter(InventoryItem.quantity_available <= InventoryItem.low_stock_threshold)
        .order_by(InventoryItem.warehouse_id, InventoryItem.supply_type)
        .all()
    )
    alerts: List[Dict] = []
    for item in items:
        alerts.append(
            {
                "warehouse_id": item.warehouse_id,
                "supply_type": item.supply_type,
                "quantity_available": item.quantity_available,
                "quantity_reserved": item.quantity_reserved,
                "low_stock_threshold": item.low_stock_threshold,
                "severity": "critical" if item.quantity_available == 0 else "low",
            }
        )
    return alerts


def _other_open_demand(db: Session, exclude_order_id: str) -> Dict[str, int]:
    """Sum supply quantities requested by other open un-dispatched orders."""
    open_statuses = {
        OrderStatus.PENDING.value,
        OrderStatus.PARSED.value,
        OrderStatus.AWAITING_APPROVAL.value,
    }
    others = (
        db.query(ReliefOrder)
        .filter(
            ReliefOrder.id != exclude_order_id,
            ReliefOrder.status.in_(open_statuses),
        )
        .all()
    )
    demand: Dict[str, int] = {}
    for ord_row in others:
        for sup, qty in (ord_row.items_requested or {}).items():
            demand[sup] = demand.get(sup, 0) + int(qty)
    return demand


def rank_warehouses_for_site(db: Session, site: ReliefSite) -> List[Warehouse]:
    """Order active warehouses by straight-line proximity to the relief site."""
    warehouses = db.query(Warehouse).filter(Warehouse.status == "active").all()
    return sorted(
        warehouses,
        key=lambda wh: haversine_km(wh.lat, wh.lon, site.lat, site.lon),
    )


def evaluate_warehouse_stock(
    db: Session,
    warehouse_id: str,
    items_requested: Dict[str, int],
    exclude_order_id: str,
) -> Tuple[Dict[str, int], Dict[str, int], bool]:
    """Evaluate available stock at a single warehouse without mutating DB.

    Returns: (allocatable_map, shortage_map, competing_scarce_flag)
    """
    inv_rows = (
        db.query(InventoryItem)
        .filter(InventoryItem.warehouse_id == warehouse_id)
        .all()
    )
    inv_by_type = {row.supply_type: row for row in inv_rows}
    competing_demand = _other_open_demand(db, exclude_order_id)

    allocatable: Dict[str, int] = {}
    shortages: Dict[str, int] = {}
    scarce_conflict = False

    for supply_type, req_qty in items_requested.items():
        req_qty = int(req_qty)
        if req_qty <= 0:
            continue
        row = inv_by_type.get(supply_type)
        avail = row.quantity_available if row else 0
        threshold = row.low_stock_threshold if row else 0

        take = min(avail, req_qty)
        if take > 0:
            allocatable[supply_type] = take
        if take < req_qty:
            shortages[supply_type] = req_qty - take
            scarce_conflict = True
        elif row is not None:
            remaining_after = avail - take
            # Two orders competing for scarce stock or dipping below safety threshold
            if competing_demand.get(supply_type, 0) > remaining_after or remaining_after < threshold:
                if competing_demand.get(supply_type, 0) > 0 or remaining_after == 0:
                    scarce_conflict = True

    return allocatable, shortages, scarce_conflict


def reserve_stock_atomic(
    db: Session,
    order_id: str,
    warehouse_id: str,
    items_to_reserve: Dict[str, int],
) -> InventoryCheckOutput:
    """Atomically reserve requested quantities from a specific warehouse.

    Must execute inside a transaction (BEGIN IMMEDIATE configured on engine).
    Raises ValueError if negative or unavailable stock would result.
    """
    if not items_to_reserve:
        return InventoryCheckOutput(
            success=False,
            partial_fulfilment=False,
            scarce_stock_conflict=False,
            reason="No positive supply quantities requested.",
        )

    # Ensure we don't double-reserve the same order
    existing = (
        db.query(StockReservation)
        .filter(StockReservation.order_id == order_id, StockReservation.status == "reserved")
        .count()
    )
    if existing > 0:
        raise ValueError(f"Order {order_id} already has active stock reservations.")

    allocated: Dict[str, int] = {}
    shortages: Dict[str, int] = {}
    low_alerts: List[str] = []

    for supply_type, qty in items_to_reserve.items():
        qty = int(qty)
        if qty <= 0:
            continue
        item = (
            db.query(InventoryItem)
            .filter(
                InventoryItem.warehouse_id == warehouse_id,
                InventoryItem.supply_type == supply_type,
            )
            .one_or_none()
        )
        if item is None or item.quantity_available < qty:
            avail = item.quantity_available if item else 0
            shortages[supply_type] = qty - avail
            raise ValueError(
                f"Insufficient {supply_type} at {warehouse_id}: requested {qty}, available {avail}"
            )

        # Atomic arithmetic inside BEGIN IMMEDIATE transaction
        item.quantity_available -= qty
        item.quantity_reserved += qty
        assert item.quantity_available >= 0 and item.quantity_reserved >= 0

        db.add(
            StockReservation(
                order_id=order_id,
                warehouse_id=warehouse_id,
                supply_type=supply_type,
                quantity=qty,
                status="reserved",
            )
        )
        allocated[supply_type] = qty
        if item.quantity_available <= item.low_stock_threshold:
            low_alerts.append(f"{warehouse_id}:{supply_type}={item.quantity_available}")

    db.flush()
    return InventoryCheckOutput(
        success=True,
        partial_fulfilment=False,
        scarce_stock_conflict=len(low_alerts) > 0,
        allocations=[
            WarehouseAllocation(
                warehouse_id=warehouse_id,
                allocated=allocated,
                shortages=shortages,
                partial=False,
            )
        ],
        low_stock_alerts=low_alerts,
        reason=f"Reserved {allocated} from {warehouse_id}.",
    )


def release_order_reservations(db: Session, order_id: str) -> int:
    """Release all active reserved stock for an order back to quantity_available."""
    reservations = (
        db.query(StockReservation)
        .filter(StockReservation.order_id == order_id, StockReservation.status == "reserved")
        .all()
    )
    released_units = 0
    for res in reservations:
        item = (
            db.query(InventoryItem)
            .filter(
                InventoryItem.warehouse_id == res.warehouse_id,
                InventoryItem.supply_type == res.supply_type,
            )
            .one_or_none()
        )
        if item is not None:
            restore_qty = min(res.quantity, item.quantity_reserved)
            item.quantity_reserved -= restore_qty
            item.quantity_available += restore_qty
            released_units += restore_qty
        res.status = "released"
    db.flush()
    return released_units


def consume_order_reservations(db: Session, order_id: str) -> int:
    """Finalize reserved stock upon delivery completion."""
    reservations = (
        db.query(StockReservation)
        .filter(StockReservation.order_id == order_id, StockReservation.status == "reserved")
        .all()
    )
    consumed_units = 0
    for res in reservations:
        item = (
            db.query(InventoryItem)
            .filter(
                InventoryItem.warehouse_id == res.warehouse_id,
                InventoryItem.supply_type == res.supply_type,
            )
            .one_or_none()
        )
        if item is not None:
            deduct = min(res.quantity, item.quantity_reserved)
            item.quantity_reserved -= deduct
            consumed_units += deduct
        res.status = "consumed"
    db.flush()
    return consumed_units
