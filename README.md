# Hyderabad Flood Emergency Response & Supply Chain Platform

An AI-powered disaster relief and supply chain coordination platform for urban flooding in **Hyderabad, India**. Built with **FastAPI, LangGraph, SQLAlchemy/SQLite, Gemini API, Open-Meteo, OpenRouteService, React, Vite, Tailwind CSS v4, and Leaflet**.

---

## Key Capabilities
- **7 Specialized Typed Agents** orchestrated by **LangGraph (`StateGraph`)**:
  1. **Weather & Hazard Agent**: Polls Open-Meteo precipitation/weather, maintains flood hazard zones (`low` / `medium` / `high`) with severity & reason, and labels weather-derived zones as estimates/simulated.
  2. **Demand Agent**: Parses free-text emergency requests via Gemini structured outputs (with deterministic rule-based fallback), detects duplicates, and computes deterministic priority scores (`urgency`, `people_affected`, `vulnerability`, `wait_time`, medical/rescue tie-breaker).
  3. **Inventory Agent**: Performs atomic stock reservation & release inside SQLite `BEGIN IMMEDIATE` transactions with DB `CHECK (quantity_available >= 0)` constraints and shortage alerts.
  4. **Fleet Agent**: Tracks 8 vehicles across 3 depots (`capacity`, `fuel`, `status`, live coordinates) and handles mechanical breakdowns.
  5. **Routing Agent**: Queries OpenRouteService Directions v2 (`POST /v2/directions/driving-car/geojson`) with `options.avoid_polygons`, caches routes, obeys rate limits, provides safe corridor fallback routing, and **blocks any route through `high`-severity zones** (reporting `unreachable`).
  6. **Dispatch Agent**: Matches orders to depots, vehicles, and verified safe routes; auto-dispatches low-risk deliveries and escalates risky/scarce/medium-crossing cases to human approval.
  7. **Coordinator Agent**: Executes the LangGraph pipeline (`request -> parse -> prioritise -> reserve -> assign -> route -> safety check -> approve -> dispatch`), re-checks all active routes on hazard changes, and reassigns vehicles on breakdown.
- **Deterministic Core vs. LLM Boundary**: All stock math, priority scoring, capacity checks, routing, and safety verification are 100% deterministic Python. Gemini only parses free-text requests, explains decisions, and proposes conflict options—never writing to the database directly.
- **Live Command Dashboard**: Interactive OpenStreetMap/Leaflet map of Hyderabad (`3` warehouses, `8` vehicles, `12` hospitals/shelters, hazard polygons, active routes), priority order queue, warehouse inventory bars, human Approval Inbox, audited agent activity feed, and simulation controls.

---

## Quick Start (Local Development)

### 1. Environment Variables
```bash
cp .env.example .env
# Optional: fill in GEMINI_API_KEY and ORS_API_KEY in .env
# (System runs cleanly with deterministic fallbacks even without keys)
```

### 2. Backend Setup & Tests
```powershell
cd backend
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m app.seed.seed_hyderabad
pytest
uvicorn app.main:app --reload --port 8000
```

### 3. Frontend Setup (Dev Mode or Production Bundle)
```powershell
cd frontend
npm install
npm run dev      # http://localhost:5173 (proxies /api and /ws to :8000)
# OR build static bundle directly into backend/static/:
npm run build
```

---

## Vercel Deployment (Single-Repo Fullstack)
- [pyproject.toml](./pyproject.toml) points Vercel's FastAPI builder to [server.py](./server.py) (`entrypoint = "server:app"`).
- Building `frontend/` (`npm run build`) outputs compiled assets into `backend/static/`, which FastAPI mounts via `StaticFiles(..., html=True)` and Vercel promotes automatically.
- On Vercel (`VERCEL=1`), relative SQLite paths map to `/tmp/` and the dashboard automatically switches from WebSocket `/ws/live` to serverless sync + `/api/sim/tick` polling when simulation is running.

> **Disclaimer:** All warehouses, vehicles, relief sites, inventory counts, and injected flood scenarios are simulated (`is_simulated=True`). Weather-based hazard polygons are estimates (`is_estimated=True`) and do not prove specific road closures.
