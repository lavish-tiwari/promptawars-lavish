"""FastAPI application entrypoint for the Hyderabad Flood Relief Platform."""

import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session

from app.api.routes import router as api_router
from app.config import get_settings
from app.db.database import SessionLocal, get_db, init_db
from app.db.models import HazardZone, ReliefSite, Vehicle, Warehouse
from app.seed.seed_hyderabad import seed_database
from app.services.simulation import sim_loop_manager


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize SQLite schema, ensure Hyderabad seed exists, and start sim loop if persistent."""
    init_db()
    with SessionLocal() as db:
        seed_database(db, reset=False)

    is_serverless = os.environ.get("VERCEL") == "1"
    if not is_serverless:
        sim_loop_manager.start_background_loop()
    try:
        yield
    finally:
        if not is_serverless:
            await sim_loop_manager.stop_background_loop()


settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    description="AI-powered Hyderabad urban flood emergency response and supply chain coordinator.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)


@app.get("/health")
def health(db: Session = Depends(get_db)) -> dict:
    """Health check reporting seeded entity counts."""
    if db.query(Warehouse).count() == 0:
        seed_database(db, reset=False)
    return {
        "status": "healthy",
        "warehouses": db.query(Warehouse).count(),
        "vehicles": db.query(Vehicle).count(),
        "relief_sites": db.query(ReliefSite).count(),
        "active_hazards": db.query(HazardZone).filter_by(active=True).count(),
        "is_simulated": True,
    }


@app.get("/api/health")
def api_health(db: Session = Depends(get_db)) -> dict:
    return health(db)


# Serve compiled React + Vite dashboard when present (production / Vercel single-app deploy)
STATIC_DIR = Path(__file__).resolve().parents[1] / "static"
if STATIC_DIR.is_dir() and (STATIC_DIR / "index.html").exists():
    app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="static")
else:
    @app.get("/")
    def root_fallback() -> dict:
        return {
            "service": settings.app_name,
            "status": "ok",
            "scenario": "Urban flooding in Hyderabad, India (simulated baseline)",
            "docs_url": "/docs",
        }
