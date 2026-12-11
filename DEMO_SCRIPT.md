# Live Demo Script (5-Minute End-to-End Walkthrough)

All 5 Definition-of-Done scenarios work end-to-end on both local (`http://localhost:8000` / `:5173`) and the Vercel deployed URL.

## Setup Before Presenting
1. Click **Reset** in the top control bar to start from the clean Hyderabad baseline (`3` warehouses, `8` vehicles, `12` relief sites, `2` estimated flood zones).
2. Click **Start Sim** (and optionally set speed to **2x**).

---

## Demo Flow

### Step (a) & (b): Natural-Language Request -> Priority -> Stock & Vehicle Allocation -> Safe Route
1. Click the first preset prompt (or type):
   > `"40 people stranded near Chaderghat shelter, need water and medicine"`
2. Click **Dispatch Agents**.
3. **Point out:**
   - **Priority Order Queue**: Shows parsed order at `Chaderghat Musi Relief Camp` with `MED/RESCUE` badge and high priority score.
   - **Warehouse Inventory**: Reserved stock increments (`+res`) while `available` decrements atomically.
   - **Live Map**: A cyan safe route is drawn avoiding the Musi medium hazard zone, and a pulsing blue vehicle marker begins moving toward Chaderghat.
   - **Agent Activity Feed**: Shows `DemandAgent`, `InventoryAgent`, `FleetAgent`, `RoutingAgent`, `DispatchAgent`, and `CoordinatorAgent` reasoning logs.

### Step (c): Inject Flood Across Active Route -> Automatic Re-Plan
1. While the vehicle is `en_route`, click **Inject Flood** in the control bar.
2. **Point out:**
   - A new **HIGH-severity red polygon** appears directly across the active route.
   - `CoordinatorAgent` automatically re-checks every active dispatch, blocks the unsafe path, computes a **safe detour** around the red polygon, and updates the polyline on the map in real time (logged in the Agent Feed).

### Step (d): Break Vehicle Mid-Delivery -> Automatic Reassignment
1. Click **Break Vehicle** in the control bar.
2. **Point out:**
   - The active vehicle turns dark red (`!`, `broken_down`).
   - `CoordinatorAgent` + `FleetAgent` + `DispatchAgent` immediately reassign the relief order to an available replacement vehicle, compute a new safe route, and keep the delivery moving.

### Step (e): Scarce-Stock Conflict -> Human Approval Inbox with Options
1. Click **Demand Surge** in the control bar.
2. **Point out:**
   - Multiple high-urgency orders hit the queue, including a trauma surge (`125 medicine packs`) at **Osmania General Hospital** exceeding individual warehouse medicine stock.
   - The **Human Approval Inbox** lights up with `1 Action Required`, presenting structured options (e.g., *Approve Partial Immediate Dispatch* vs. *Hold Order*), with a recommended option highlighted.
   - Click **Approve Option** -> the operator decision executes immediately and updates orders, inventory, and the live map.
