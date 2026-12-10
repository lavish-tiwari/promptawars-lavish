"""Realistic Hyderabad urban flooding seed data.

Seeds:
- 3 warehouses (Central Begumpet, South Rajendranagar, West Madhapur)
- 15 inventory rows (5 supply categories x 3 warehouses)
- 8 vehicles distributed across warehouses
- 12 relief sites (3 hospitals + 9 flood shelters across Hyderabad)
- 2 initial estimated flood hazard zones
- 1 initial weather snapshot (marked simulated/seed until Open-Meteo poll runs)
- 1 singleton SimulationState row

All seeded entities explicitly carry is_simulated=True (and is_estimated=True on hazards).
"""

from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.db.database import SessionLocal, init_db
from app.db.models import (
    AgentLog,
    ApprovalRequest,
    Dispatch,
    HazardZone,
    InventoryItem,
    ReliefOrder,
    ReliefSite,
    RouteCache,
    SimulationState,
    StockReservation,
    Vehicle,
    Warehouse,
    WeatherSnapshot,
)
from app.schemas.common import SUPPLY_UNITS, SupplyType
from app.utils.geo import make_bbox_polygon


WAREHOUSES_SEED = [
    {
        "id": "wh-central",
        "name": "GHMC Central Relief Depot (Begumpet)",
        "zone_name": "Begumpet / Secunderabad",
        "lat": 17.4370,
        "lon": 78.4565,
        "status": "active",
        "is_simulated": True,
    },
    {
        "id": "wh-south",
        "name": "South Zone Logistics Hub (Rajendranagar)",
        "zone_name": "Rajendranagar / Old City South",
        "lat": 17.3118,
        "lon": 78.3899,
        "status": "active",
        "is_simulated": True,
    },
    {
        "id": "wh-west",
        "name": "West Corridor Aid Depot (Madhapur)",
        "zone_name": "Madhapur / HITEC Corridor",
        "lat": 17.4377,
        "lon": 78.3880,
        "status": "active",
        "is_simulated": True,
    },
]

# Deliberately varied stock levels so scarce-stock and partial-fulfilment
# scenarios can be demonstrated naturally.
INVENTORY_SEED = {
    "wh-central": {
        SupplyType.WATER: (320, 60),
        SupplyType.FOOD_KITS: (240, 50),
        SupplyType.MEDICINE: (110, 30),
        SupplyType.BLANKETS: (200, 40),
        SupplyType.RESCUE_EQUIPMENT: (45, 15),
    },
    "wh-south": {
        SupplyType.WATER: (180, 50),
        SupplyType.FOOD_KITS: (140, 40),
        SupplyType.MEDICINE: (18, 25),       # Intentionally below threshold (scarce!)
        SupplyType.BLANKETS: (120, 35),
        SupplyType.RESCUE_EQUIPMENT: (24, 10),
    },
    "wh-west": {
        SupplyType.WATER: (220, 50),
        SupplyType.FOOD_KITS: (170, 40),
        SupplyType.MEDICINE: (75, 25),
        SupplyType.BLANKETS: (150, 35),
        SupplyType.RESCUE_EQUIPMENT: (30, 10),
    },
}

VEHICLES_SEED = [
    {
        "id": "veh-01",
        "name": "GHMC Heavy Truck C-1",
        "vehicle_type": "heavy_truck",
        "home_warehouse_id": "wh-central",
        "current_lat": 17.4370,
        "current_lon": 78.4565,
        "capacity_units": 300,
        "fuel_pct": 92.0,
        "speed_kmh": 32.0,
        "status": "available",
        "is_simulated": True,
    },
    {
        "id": "veh-02",
        "name": "Central Medical Van M-1",
        "vehicle_type": "medical_van",
        "home_warehouse_id": "wh-central",
        "current_lat": 17.4370,
        "current_lon": 78.4565,
        "capacity_units": 120,
        "fuel_pct": 88.0,
        "speed_kmh": 40.0,
        "status": "available",
        "is_simulated": True,
    },
    {
        "id": "veh-03",
        "name": "Musi Rescue 4x4 R-1",
        "vehicle_type": "rescue_4x4",
        "home_warehouse_id": "wh-central",
        "current_lat": 17.4370,
        "current_lon": 78.4565,
        "capacity_units": 100,
        "fuel_pct": 95.0,
        "speed_kmh": 38.0,
        "status": "available",
        "is_simulated": True,
    },
    {
        "id": "veh-04",
        "name": "South Heavy Truck S-1",
        "vehicle_type": "heavy_truck",
        "home_warehouse_id": "wh-south",
        "current_lat": 17.3118,
        "current_lon": 78.3899,
        "capacity_units": 280,
        "fuel_pct": 85.0,
        "speed_kmh": 32.0,
        "status": "available",
        "is_simulated": True,
    },
    {
        "id": "veh-05",
        "name": "South Cargo Van S-2",
        "vehicle_type": "cargo_van",
        "home_warehouse_id": "wh-south",
        "current_lat": 17.3118,
        "current_lon": 78.3899,
        "capacity_units": 150,
        "fuel_pct": 90.0,
        "speed_kmh": 36.0,
        "status": "available",
        "is_simulated": True,
    },
    {
        "id": "veh-06",
        "name": "South Rescue 4x4 R-2",
        "vehicle_type": "rescue_4x4",
        "home_warehouse_id": "wh-south",
        "current_lat": 17.3118,
        "current_lon": 78.3899,
        "capacity_units": 100,
        "fuel_pct": 80.0,
        "speed_kmh": 38.0,
        "status": "available",
        "is_simulated": True,
    },
    {
        "id": "veh-07",
        "name": "West Cargo Van W-1",
        "vehicle_type": "cargo_van",
        "home_warehouse_id": "wh-west",
        "current_lat": 17.4377,
        "current_lon": 78.3880,
        "capacity_units": 160,
        "fuel_pct": 94.0,
        "speed_kmh": 36.0,
        "status": "available",
        "is_simulated": True,
    },
    {
        "id": "veh-08",
        "name": "West Medical Van M-2",
        "vehicle_type": "medical_van",
        "home_warehouse_id": "wh-west",
        "current_lat": 17.4377,
        "current_lon": 78.3880,
        "capacity_units": 120,
        "fuel_pct": 91.0,
        "speed_kmh": 40.0,
        "status": "available",
        "is_simulated": True,
    },
]

# 12 Relief Sites across Hyderabad (3 major hospitals + 9 civic flood shelters)
RELIEF_SITES_SEED = [
    {
        "id": "site-01",
        "name": "Osmania General Hospital",
        "site_type": "hospital",
        "area": "Afzal Gunj / Musi North Bank",
        "lat": 17.3723,
        "lon": 78.4738,
        "capacity": 850,
        "current_occupancy": 640,
        "vulnerability_score": 0.95,
        "is_simulated": True,
    },
    {
        "id": "site-02",
        "name": "Gandhi Hospital",
        "site_type": "hospital",
        "area": "Secunderabad",
        "lat": 17.4262,
        "lon": 78.5020,
        "capacity": 900,
        "current_occupancy": 610,
        "vulnerability_score": 0.92,
        "is_simulated": True,
    },
    {
        "id": "site-03",
        "name": "NIMS Hospital",
        "site_type": "hospital",
        "area": "Punjagutta",
        "lat": 17.4258,
        "lon": 78.4502,
        "capacity": 750,
        "current_occupancy": 540,
        "vulnerability_score": 0.90,
        "is_simulated": True,
    },
    {
        "id": "site-04",
        "name": "Chaderghat Musi Relief Camp",
        "site_type": "shelter",
        "area": "Chaderghat",
        "lat": 17.3820,
        "lon": 78.4925,
        "capacity": 350,
        "current_occupancy": 240,
        "vulnerability_score": 0.82,
        "is_simulated": True,
    },
    {
        "id": "site-05",
        "name": "Nampally Sarai Transit Shelter",
        "site_type": "shelter",
        "area": "Nampally",
        "lat": 17.3912,
        "lon": 78.4731,
        "capacity": 300,
        "current_occupancy": 165,
        "vulnerability_score": 0.68,
        "is_simulated": True,
    },
    {
        "id": "site-06",
        "name": "Charminar Old City Shelter",
        "site_type": "shelter",
        "area": "Charminar",
        "lat": 17.3616,
        "lon": 78.4746,
        "capacity": 400,
        "current_occupancy": 295,
        "vulnerability_score": 0.78,
        "is_simulated": True,
    },
    {
        "id": "site-07",
        "name": "Falaknuma Community Hall Camp",
        "site_type": "shelter",
        "area": "Falaknuma",
        "lat": 17.3310,
        "lon": 78.4675,
        "capacity": 280,
        "current_occupancy": 190,
        "vulnerability_score": 0.76,
        "is_simulated": True,
    },
    {
        "id": "site-08",
        "name": "Tolichowki Low-Lying Relief Camp",
        "site_type": "shelter",
        "area": "Tolichowki / Nadeem Colony",
        "lat": 17.4003,
        "lon": 78.4118,
        "capacity": 320,
        "current_occupancy": 260,
        "vulnerability_score": 0.85,
        "is_simulated": True,
    },
    {
        "id": "site-09",
        "name": "LB Nagar Civic Relief Center",
        "site_type": "shelter",
        "area": "LB Nagar",
        "lat": 17.3412,
        "lon": 78.5506,
        "capacity": 420,
        "current_occupancy": 210,
        "vulnerability_score": 0.62,
        "is_simulated": True,
    },
    {
        "id": "site-10",
        "name": "Kukatpally Municipal Shelter",
        "site_type": "shelter",
        "area": "Kukatpally",
        "lat": 17.4833,
        "lon": 78.4167,
        "capacity": 380,
        "current_occupancy": 175,
        "vulnerability_score": 0.58,
        "is_simulated": True,
    },
    {
        "id": "site-11",
        "name": "Moosarambagh Bridge Camp",
        "site_type": "shelter",
        "area": "Moosarambagh",
        "lat": 17.3715,
        "lon": 78.5145,
        "capacity": 260,
        "current_occupancy": 205,
        "vulnerability_score": 0.84,
        "is_simulated": True,
    },
    {
        "id": "site-12",
        "name": "Amberpet Flood Relief Camp",
        "site_type": "shelter",
        "area": "Amberpet",
        "lat": 17.3920,
        "lon": 78.5160,
        "capacity": 300,
        "current_occupancy": 180,
        "vulnerability_score": 0.72,
        "is_simulated": True,
    },
]

INITIAL_HAZARDS_SEED = [
    {
        "id": "haz-musi-01",
        "name": "Musi Basin Waterlogging Estimate (Chaderghat–Moosarambagh)",
        "severity": "medium",
        "reason": "Estimated floodwater pooling along low-lying Musi River corridor based on rainfall & drainage risk.",
        "source": "weather_estimate",
        "is_estimated": True,
        "is_simulated": True,
        "active": True,
        "center_lat": 17.3765,
        "center_lon": 78.5035,
        "radius_m": 600.0,
    },
    {
        "id": "haz-tolichowki-01",
        "name": "Nadeem Colony Runoff Estimate (Tolichowki)",
        "severity": "low",
        "reason": "Estimated minor surface waterlogging near Nadeem Colony / Tolichowki storm drain.",
        "source": "weather_estimate",
        "is_estimated": True,
        "is_simulated": True,
        "active": True,
        "center_lat": 17.3965,
        "center_lon": 78.4165,
        "radius_m": 450.0,
    },
]


def seed_database(db: Session, reset: bool = False) -> dict:
    """Populate the database with the Hyderabad flood scenario.

    If reset=True, clears operational and static tables before re-seeding.
    Otherwise, performs an idempotent check and seeds only if warehouses are empty.
    """
    now = datetime.now(timezone.utc)

    if reset:
        # Delete in dependency order
        db.query(AgentLog).delete()
        db.query(ApprovalRequest).delete()
        db.query(Dispatch).delete()
        db.query(StockReservation).delete()
        db.query(ReliefOrder).delete()
        db.query(RouteCache).delete()
        db.query(HazardZone).delete()
        db.query(WeatherSnapshot).delete()
        db.query(Vehicle).delete()
        db.query(InventoryItem).delete()
        db.query(ReliefSite).delete()
        db.query(Warehouse).delete()
        db.query(SimulationState).delete()
        db.flush()
    else:
        existing_wh = db.query(Warehouse).count()
        if existing_wh > 0:
            return {
                "seeded": False,
                "warehouses": existing_wh,
                "vehicles": db.query(Vehicle).count(),
                "relief_sites": db.query(ReliefSite).count(),
                "inventory_items": db.query(InventoryItem).count(),
                "hazards": db.query(HazardZone).count(),
            }

    # 1. Warehouses & Inventory
    for wh_data in WAREHOUSES_SEED:
        db.add(Warehouse(**wh_data))
    db.flush()

    inv_count = 0
    for wh_id, supplies in INVENTORY_SEED.items():
        for supply_type, (qty, threshold) in supplies.items():
            db.add(
                InventoryItem(
                    warehouse_id=wh_id,
                    supply_type=supply_type.value,
                    unit=SUPPLY_UNITS[supply_type],
                    quantity_available=qty,
                    quantity_reserved=0,
                    low_stock_threshold=threshold,
                    is_simulated=True,
                )
            )
            inv_count += 1

    # 2. Vehicles
    for veh_data in VEHICLES_SEED:
        db.add(Vehicle(**veh_data))

    # 3. Relief Sites
    for site_data in RELIEF_SITES_SEED:
        db.add(ReliefSite(**site_data))

    # 4. Initial Estimated Hazard Zones
    for haz in INITIAL_HAZARDS_SEED:
        poly = make_bbox_polygon(haz["center_lat"], haz["center_lon"], haz["radius_m"])
        db.add(
            HazardZone(
                id=haz["id"],
                name=haz["name"],
                severity=haz["severity"],
                reason=haz["reason"],
                source=haz["source"],
                is_estimated=haz["is_estimated"],
                is_simulated=haz["is_simulated"],
                active=haz["active"],
                polygon_geojson=poly,
                center_lat=haz["center_lat"],
                center_lon=haz["center_lon"],
                radius_m=haz["radius_m"],
                created_at=now,
            )
        )

    # 5. Initial Weather Snapshot (marked simulated_seed until Open-Meteo poll)
    db.add(
        WeatherSnapshot(
            location_name="Hyderabad, IN (Simulated Seed Baseline)",
            lat=17.3850,
            lon=78.4867,
            temperature_c=26.5,
            precipitation_mm=14.2,
            rain_mm=14.2,
            wind_speed_kmh=18.5,
            weather_code=63,
            condition_label="Moderate to heavy monsoon rain (seed baseline)",
            source="simulated_seed",
            is_stale=True,
            is_simulated=True,
            fetched_at=now,
        )
    )

    # 6. Singleton SimulationState
    db.add(
        SimulationState(
            id=1,
            status="paused",
            speed=1.0,
            tick_count=0,
            sim_time=now,
            weather_stale=True,
            routing_stale=False,
        )
    )

    # 7. Initial AgentLog entry
    db.add(
        AgentLog(
            timestamp=now,
            agent_name="CoordinatorAgent",
            action="system_seeded",
            order_id=None,
            input_json={"scenario": "Hyderabad Urban Flooding"},
            output_json={
                "warehouses": len(WAREHOUSES_SEED),
                "vehicles": len(VEHICLES_SEED),
                "relief_sites": len(RELIEF_SITES_SEED),
                "hazards": len(INITIAL_HAZARDS_SEED),
            },
            reason="Initialized simulated Hyderabad disaster response scenario (3 warehouses, 8 vehicles, 12 relief sites).",
            used_llm=False,
            is_fallback=False,
        )
    )

    db.commit()
    return {
        "seeded": True,
        "warehouses": len(WAREHOUSES_SEED),
        "vehicles": len(VEHICLES_SEED),
        "relief_sites": len(RELIEF_SITES_SEED),
        "inventory_items": inv_count,
        "hazards": len(INITIAL_HAZARDS_SEED),
    }


def main() -> None:
    """CLI entrypoint to initialize DB and seed Hyderabad scenario."""
    init_db()
    with SessionLocal() as db:
        result = seed_database(db, reset=True)
    print(f"Hyderabad seed complete: {result}")


if __name__ == "__main__":
    main()
