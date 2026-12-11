# Architectural & Engineering Decisions (`DECISIONS.md`)

This document records the key architectural, algorithmic, safety, and integration decisions made for the **Hyderabad Urban Flooding Emergency Response & Supply Chain Platform**.

---

## 1. Core Rule: Deterministic Code vs. LLM Responsibility
- **Decision:** All state-critical arithmetic, priority scoring, stock reservations, vehicle capacity checks, dispatch matching, route safety verification, and database mutations are strictly deterministic Python code.
- **LLM Role:** The Gemini API (`google-genai` SDK, model and key loaded from `.env`) is strictly scoped to:
  1. Parsing unstructured free-text relief requests into a validated Pydantic schema (`ParsedRequestSchema`).
  2. Generating human-readable explanations of dispatch/re-planning decisions and situation summaries (`SituationSummarySchema`).
  3. Proposing structured resolution options when constraints conflict (`ConflictOptionsSchema`), such as scarce-stock contention or unreachable medical/rescue orders.
- **Safety & Resilience:** Every LLM response uses structured JSON output (`response_mime_type="application/json"` + `response_schema`) and is validated by Pydantic before use. The LLM **never** writes directly to SQLite. If `GEMINI_API_KEY` is missing, rate-limited, or errors, deterministic rule-based parsers and template explainers automatically take over (`is_fallback=True` logged in `agent_logs`).

## 2. Coordinate Representation & Single-Place Conversion
- **Decision:** GeoJSON specifications and OpenRouteService Directions v2 (`POST /v2/directions/{profile}/geojson`) strictly use `[longitude, latitude]` (`[lon, lat]`), while Leaflet expects `[latitude, longitude]` (`[lat, lon]`).
- **Implementation:**
  - All database columns for single points store explicit `lat` and `lon` fields (`float`).
  - All stored GeoJSON geometries (`HazardZone.polygon_geojson`, `Dispatch.route_geojson`) use standard RFC 7946 GeoJSON `[lon, lat]` order.
  - All coordinate transformations between `[lon, lat]` and Leaflet `[lat, lon]` happen **in one single module**: `backend/app/utils/geo.py` (`lon_lat_to_lat_lon`, `lat_lon_to_lon_lat`, `geojson_polygon_to_leaflet`, `geojson_linestring_to_leaflet`).
  - Unit tests explicitly verify round-trip accuracy and Hyderabad bounding-box sanity (`lat ~ 17.2–17.6`, `lon ~ 78.3–78.6`) so lat/lon swaps are caught immediately.

## 3. Atomic Stock Reservation & SQLite Concurrency
- **Decision:** Use SQLite via SQLAlchemy 2.0 with:
  1. `PRAGMA journal_mode=WAL;` for concurrent read/write throughput.
  2. `PRAGMA foreign_keys=ON;` for referential integrity.
  3. `PRAGMA busy_timeout=10000;` so brief write locks retry cleanly.
  4. `BEGIN IMMEDIATE` via SQLAlchemy `connect`/`begin` event listeners so write transactions acquire a `RESERVED` lock upfront instead of upgrading mid-transaction (`SQLITE_BUSY` deadlock prevention).
  5. Database-level `CHECK (quantity_available >= 0)` and `CHECK (quantity_reserved >= 0)` constraints on `inventory_items`.
- **Two-Phase Stock Accounting:**
  - `quantity_available`: unallocated stock ready for new orders.
  - `quantity_reserved`: stock locked to active orders (`StockReservation` records).
  - On order reservation: `quantity_available -= qty; quantity_reserved += qty`.
  - On delivery completion: `quantity_reserved -= qty` (consumed).
  - On order cancellation or release: `quantity_reserved -= qty; quantity_available += qty`.
  - Total physical stock = `quantity_available + quantity_reserved`. Neither column can ever go negative.

## 4. Routing, Hazard Avoidance & Safe Fallback
- **Decision:** Use OpenRouteService Directions v2 `POST /v2/directions/driving-car/geojson` with `options.avoid_polygons` (GeoJSON `Polygon` or `MultiPolygon`) for all `high` and `medium` active hazard zones first.
- **Never Route Through High-Severity Zones:**
  - Every candidate route (whether from ORS, route cache, or local fallback) passes through a deterministic `verify_route_safety()` geometric check (segment-vs-polygon intersection against all active hazards).
  - If a route intersects any `high`-severity polygon, it is rejected and reported as `"unreachable"` (never returned as valid).
  - If avoiding `medium`-severity zones yields `"unreachable"` for an urgent order, the system can evaluate a path avoiding only `high`-severity zones and route it to the **Human Approval Inbox** (`trigger_type="medium_hazard_reroute"`) rather than auto-dispatching.
- **Rate Limiting & Caching:**
  - Route responses are cached in `route_cache` keyed by `(origin, destination, active_avoid_signature, profile)` with a configurable TTL (`ROUTE_CACHE_TTL_SECONDS`).
  - Outbound ORS calls obey a token-bucket/minimum-interval limiter (`ORS_MIN_INTERVAL_SECONDS=1.6`).
  - If ORS is unreachable, unconfigured, or rate-limited: first use stale cached routes (`routing_stale=True`); if no cache exists, compute a deterministic hazard-avoiding multi-waypoint safe detour around hazard bounding polygons (labeled `routing_source="local_safe_fallback"`, `routing_stale=True`) or return `"unreachable"` if blocked by a high-severity barrier.

## 5. Weather Polling & Simulated Hazard Labeling
- **Decision:** Open-Meteo `/v1/forecast` (`current=temperature_2m,precipitation,rain,wind_speed_10m,weather_code`) is polled at most once per `WEATHER_POLL_INTERVAL_SECONDS` and cached in `weather_snapshots`.
- **Honest Labeling:** Weather precipitation data alone does not prove a specific road is flooded. All hazard zones carry `is_estimated` and `is_simulated` flags plus `source` (`"weather_estimate"` vs `"injected_scenario"`), and all seeded/simulated entities carry `is_simulated=True` so the UI clearly distinguishes real API telemetry, cached/stale telemetry (`stale` badge), weather-based flood estimates, and scenario injections.

## 6. Priority Scoring Formula (Deterministic)
- **Decision:** Compute a transparent, bounded priority score in `[0, 100]` (with wait-time escalation) from four inputs:
  - `urgency` (`1..5`): weight `40` pts (`(urgency / 5) * 40`)
  - `people_affected` (capped scaling via `min(people_affected, 200) / 200`): weight `25` pts
  - `vulnerability` (`0.0..1.0`): weight `20` pts
  - `wait_minutes` (`min(wait_minutes, 120) / 120`): weight `15` pts
  - Plus a deterministic `+5` tie-breaker for `is_medical_or_rescue=True` (capped or clearly documented).
  - This ensures a 40-person stranded medical/water request scores meaningfully higher than a routine low-urgency replenishment, and waiting orders steadily climb the queue.

## 7. Multi-Agent Architecture (LangGraph)
- **Decision:** All 7 specialized agents are implemented as typed modules with explicit Pydantic `Input` and `Output` schemas and dedicated tools:
  1. `WeatherHazardAgent`
  2. `DemandAgent`
  3. `InventoryAgent`
  4. `FleetAgent`
  5. `RoutingAgent`
  6. `DispatchAgent`
  7. `CoordinatorAgent` (LangGraph `StateGraph` orchestrating `parse -> prioritise -> reserve_stock -> assign_vehicle -> route -> safety_check -> approve_or_dispatch -> log_and_notify`).
- Every agent invocation creates a structured `AgentLog` record with `timestamp`, `agent_name`, `action`, `input_json`, `output_json`, `reason`, `used_llm`, and `is_fallback`.

## 8. Frontend Architecture
- **Decision:** React + Vite + TypeScript + Tailwind CSS v4 (`@tailwindcss/vite`) + Leaflet (`leaflet` directly wrapped cleanly in a React component or `react-leaflet`, with OpenStreetMap tiles). Using `leaflet` directly with typed React refs avoids React 19 peer-dependency mismatches that sometimes occur with wrapper libraries while keeping full control over animated vehicle markers, GeoJSON hazard polygons, and polylines.
- Real-time updates flow from FastAPI `ConnectionManager` over WebSockets (`/ws/live`), with REST endpoints for initial snapshot hydration, order submission, approval resolution, and simulation controls.

## 9. Deployment Entrypoint & Serverless Constraints
- **Decision:** Expose a root ASGI entrypoint (`server.py` re-exporting `backend/app/main.py:app`) and configure `[tool.vercel] entrypoint = "server:app"` + PEP 621 dependencies in root `pyproject.toml` so Vercel's Python/FastAPI builder resolves the FastAPI app cleanly alongside `uvicorn app.main:app` in `backend/`.
- **Single-Origin SPA + Serverless Sync:** Vite compiles the React/Leaflet dashboard into `backend/static/`, which FastAPI mounts via `StaticFiles(..., html=True)` after API/WebSocket routes so Vercel serves both the dashboard and API from one domain (`backend-ivory.vercel.app`). Because Vercel serverless functions do not sustain persistent background `asyncio` loops or WebSocket connections across invocations, the frontend connects to `/ws/live` for persistent servers and automatically falls back to `/api/sim/tick` + `/api/state` polling on serverless deployments (`VERCEL=1` maps relative SQLite paths to `/tmp/` and auto-seeds on cold start).
