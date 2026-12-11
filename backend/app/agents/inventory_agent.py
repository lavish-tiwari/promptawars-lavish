"""3. Inventory Agent: tracks stock, reserves & releases items atomically, flags shortages."""

from sqlalchemy.orm import Session

from app.db.models import ReliefSite
from app.schemas.agents import InventoryCheckInput, InventoryCheckOutput, WarehouseAllocation
from app.schemas.common import AgentName
from app.services.audit import record_agent_log
from app.services.inventory import (
    evaluate_warehouse_stock,
    get_shortage_alerts,
    rank_warehouses_for_site,
    release_order_reservations,
    reserve_stock_atomic,
)


class InventoryAgent:
    """Deterministic inventory checker and transactional reservation agent."""

    name = AgentName.INVENTORY.value

    def check_and_reserve(
        self,
        db: Session,
        payload: InventoryCheckInput,
        site: ReliefSite,
    ) -> InventoryCheckOutput:
        ranked_warehouses = rank_warehouses_for_site(db, site)
        if payload.preferred_warehouse_id:
            ranked_warehouses = sorted(
                ranked_warehouses,
                key=lambda w: 0 if w.id == payload.preferred_warehouse_id else 1,
            )

        best_wh = None
        best_alloc = {}
        best_shortages = {}
        best_scarce = False

        # First pass: look for a warehouse that can satisfy 100% of items without scarce-stock conflict
        for wh in ranked_warehouses:
            alloc, shortages, scarce = evaluate_warehouse_stock(
                db, wh.id, payload.items_requested, exclude_order_id=payload.order_id
            )
            if not shortages and not scarce:
                res = reserve_stock_atomic(db, payload.order_id, wh.id, alloc)
                alerts = [f"{a['warehouse_id']}:{a['supply_type']}={a['quantity_available']}" for a in get_shortage_alerts(db)]
                res.low_stock_alerts = alerts
                record_agent_log(
                    db,
                    agent_name=self.name,
                    action="reserve_stock",
                    order_id=payload.order_id,
                    input_data=payload.model_dump(mode="json"),
                    output_data=res.model_dump(mode="json"),
                    reason=res.reason,
                )
                return res
            if best_wh is None or (sum(alloc.values()) > sum(best_alloc.values())):
                best_wh = wh
                best_alloc = alloc
                best_shortages = shortages
                best_scarce = scarce

        # If we found a warehouse with full stock but scarce-stock conflict (e.g. competing orders
        # or dipping below threshold), escalate to Approval Inbox BEFORE locking if not explicitly allowed!
        if best_wh is not None and not best_shortages and best_scarce:
            out = InventoryCheckOutput(
                success=False,
                partial_fulfilment=False,
                scarce_stock_conflict=True,
                allocations=[
                    WarehouseAllocation(
                        warehouse_id=best_wh.id,
                        allocated=best_alloc,
                        shortages={},
                        partial=False,
                    )
                ],
                low_stock_alerts=[
                    f"{a['warehouse_id']}:{a['supply_type']}={a['quantity_available']}"
                    for a in get_shortage_alerts(db)
                ],
                reason=(
                    f"Scarce-stock conflict at {best_wh.id}: fulfilling {best_alloc} competes with open "
                    f"demand or drops stock below threshold. Requires human approval."
                ),
            )
            record_agent_log(
                db,
                agent_name=self.name,
                action="flag_scarce_conflict",
                order_id=payload.order_id,
                input_data=payload.model_dump(mode="json"),
                output_data=out.model_dump(mode="json"),
                reason=out.reason,
            )
            return out

        # Partial fulfilment path
        if best_wh is not None and best_alloc and payload.allow_partial:
            res = reserve_stock_atomic(db, payload.order_id, best_wh.id, best_alloc)
            res.partial_fulfilment = bool(best_shortages)
            res.unfulfilled_items = best_shortages
            res.allocations[0].shortages = best_shortages
            res.allocations[0].partial = True
            res.reason = f"Partial reservation at {best_wh.id}: allocated {best_alloc}, missing {best_shortages}."
            record_agent_log(
                db,
                agent_name=self.name,
                action="reserve_partial_stock",
                order_id=payload.order_id,
                input_data=payload.model_dump(mode="json"),
                output_data=res.model_dump(mode="json"),
                reason=res.reason,
            )
            return res

        # Insufficient / zero stock at preferred or best depot
        out = InventoryCheckOutput(
            success=False,
            partial_fulfilment=bool(best_alloc),
            scarce_stock_conflict=True,
            allocations=[
                WarehouseAllocation(
                    warehouse_id=best_wh.id,
                    allocated=best_alloc,
                    shortages=best_shortages,
                    partial=bool(best_shortages),
                )
            ]
            if best_wh
            else [],
            unfulfilled_items=best_shortages or payload.items_requested,
            low_stock_alerts=[
                f"{a['warehouse_id']}:{a['supply_type']}={a['quantity_available']}"
                for a in get_shortage_alerts(db)
            ],
            reason=(
                f"Insufficient stock at {best_wh.id if best_wh else 'all depots'}: "
                f"available {best_alloc}, missing {best_shortages or payload.items_requested}."
            ),
        )
        record_agent_log(
            db,
            agent_name=self.name,
            action="flag_shortage",
            order_id=payload.order_id,
            input_data=payload.model_dump(mode="json"),
            output_data=out.model_dump(mode="json"),
            reason=out.reason,
        )
        return out

    def release(self, db: Session, order_id: str, reason: str) -> int:
        released = release_order_reservations(db, order_id)
        record_agent_log(
            db,
            agent_name=self.name,
            action="release_stock",
            order_id=order_id,
            input_data={"order_id": order_id},
            output_data={"released_units": released},
            reason=reason,
        )
        return released
