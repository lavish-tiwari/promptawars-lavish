# System Architecture (`ARCHITECTURE.md`)

## Overview
The platform coordinates emergency disaster relief across Hyderabad during urban flooding using a deterministic operational core orchestrated by a 7-agent LangGraph workflow, backed by FastAPI + SQLite + WebSockets and a live React + Leaflet command dashboard.

## Component Topology

```text
+-----------------------------------------------------------------------+
|                    React + Vite + Tailwind + Leaflet UI               |
|  - Live Map (OSM + Warehouses + 12 Sites + 8 Vehicles + Hazards)      |
|  - Priority Order Queue   - Inventory Panel & Shortage Alerts         |
|  - Live Agent Feed        - Approval Inbox      - Sim Controls        |
+-------------------------------+---------------------------------------+
                                | REST (/api/*) + WebSocket (/ws/live)
+-------------------------------v---------------------------------------+
|                        FastAPI Backend Server                         |
|  +---------------------------+  +----------------------------------+  |
|  | Simulation Engine Loop    |  | LangGraph Coordinator Workflow   |  |
|  | - Vehicle movement ticks  |  | request -> parse -> prioritise   |  |
|  | - Wait time & fuel decay  |  | -> reserve -> assign -> route    |  |
|  | - Hazard re-check trigger |  | -> safety_check -> approve/go    |  |
|  | - Weather polling & cache |  | -> track -> deliver -> update    |  |
|  +-------------+-------------+  +----------------+-----------------+  |
|                |                                 |                    |
|  +-------------v---------------------------------v-----------------+  |
|  |               7 Typed Agents & Deterministic Services           |  |
|  |  WeatherHazard | Demand | Inventory | Fleet | Routing | Dispatch|  |
|  +-------------+---------------------------------+-----------------+  |
|                |                                 |                    |
|  +-------------v-------------+     +-------------v-----------------+  |
|  | External APIs (Cached)    |     | SQLite (SQLAlchemy 2.0 + WAL  |  |
|  | - Open-Meteo (Weather)    |     |         + BEGIN IMMEDIATE)    |  |
|  | - OpenRouteService (Route)|     | 13 tables, CHECK constraints  |  |
|  | - Gemini API (LLM parse/  |     +-------------------------------+  |
|  |   explain/options only)   |                                        |
|  +---------------------------+                                        |
+-----------------------------------------------------------------------+
```

## Folder Structure

```text
.
├── .env.example
├── .gitignore
├── ARCHITECTURE.md
├── DECISIONS.md
├── README.md
├── backend/
│   ├── pytest.ini
│   ├── requirements.txt
│   ├── app/
│   │   ├── config.py
│   │   ├── db/
│   │   │   ├── database.py
│   │   │   └── models.py
│   │   ├── schemas/
│   │   │   ├── common.py
│   │   │   ├── domain.py
│   │   │   ├── agents.py
│   │   │   └── ws.py
│   │   ├── utils/
│   │   │   └── geo.py
│   │   ├── seed/
│   │   │   └── seed_hyderabad.py
│   │   ├── services/          # Phase 2 & 3
│   │   ├── agents/            # Phase 4
│   │   └── api/               # Phase 2
│   └── tests/
│       ├── conftest.py
│       ├── test_geo.py
│       ├── test_models_and_seed.py
│       └── test_agent_schemas.py
└── frontend/                  # Phase 5
```

## Build Phases
1. **Phase 1 (Current):** Architecture plan, data models, folder structure, Hyderabad seed data, geo utility, and Phase 1 tests.
2. **Phase 2:** FastAPI backend APIs, WebSocket `ConnectionManager`, and tick-based Simulation Engine.
3. **Phase 3:** Deterministic services (priority, atomic inventory, fleet/dispatch assignment, ORS + fallback routing & safety checks).
4. **Phase 4:** All 7 typed agents, LangGraph Coordinator workflow, Gemini structured output integration + rule-based fallbacks.
5. **Phase 5:** React + Vite + Tailwind + Leaflet live dashboard.
6. **Phase 6:** Failure/edge-case hardening, full automated end-to-end tests, README, and demo script.
