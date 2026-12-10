"""FastAPI application entrypoint for the Hyderabad Flood Relief Platform."""

from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.database import SessionLocal, get_db, init_db
from app.db.models import HazardZone, ReliefSite, Vehicle, Warehouse
from app.seed.seed_hyderabad import seed_database


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize SQLite schema and ensure Hyderabad baseline seed exists."""
    init_db()
    with SessionLocal() as db:
        seed_database(db, reset=False)
    yield


settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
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


@app.get("/")
def root() -> dict:
    """Service overview endpoint."""
    return {
        "service": settings.app_name,
        "status": "ok",
        "phase": "phase-1-baseline",
        "scenario": "Urban flooding in Hyderabad, India (simulated baseline)",
        "docs_url": "/docs",
    }


@app.get("/health")
def health(db: Session = Depends(get_db)) -> dict:
    """Health check reporting seeded entity counts."""
    return {
        "status": "healthy",
        "warehouses": db.query(Warehouse).count(),
        "vehicles": db.query(Vehicle).count(),
        "relief_sites": db.query(ReliefSite).count(),
        "active_hazards": db.query(HazardZone).filter_by(active=True).count(),
        "is_simulated": True,
    }
