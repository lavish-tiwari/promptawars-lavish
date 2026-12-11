export interface InventoryItem {
  id: number
  warehouse_id: string
  supply_type: string
  unit: string
  quantity_available: number
  quantity_reserved: number
  low_stock_threshold: number
  is_low_stock: boolean
  is_simulated: boolean
}

export interface Warehouse {
  id: string
  name: string
  zone_name: string
  lat: number
  lon: number
  status: string
  is_simulated: boolean
  inventory_items: InventoryItem[]
}

export interface Vehicle {
  id: string
  name: string
  vehicle_type: string
  home_warehouse_id: string
  current_lat: number
  current_lon: number
  capacity_units: number
  fuel_pct: number
  speed_kmh: number
  status: string
  active_dispatch_id: string | null
  is_simulated: boolean
}

export interface ReliefSite {
  id: string
  name: string
  site_type: 'hospital' | 'shelter'
  area: string
  lat: number
  lon: number
  capacity: number
  current_occupancy: number
  vulnerability_score: number
  is_simulated: boolean
}

export interface ReliefOrder {
  id: string
  site_id: string
  raw_request_text: string | null
  items_requested: Record<string, number>
  items_allocated: Record<string, number>
  urgency: number
  people_affected: number
  vulnerability: number
  wait_minutes: number
  priority_score: number
  status: string
  is_medical_or_rescue: boolean
  partial_fulfilment: boolean
  requires_approval: boolean
  approval_reason: string | null
  assigned_warehouse_id: string | null
  assigned_vehicle_id: string | null
  notes: string | null
  is_simulated: boolean
  created_at: string
}

export interface Dispatch {
  id: string
  order_id: string
  warehouse_id: string
  vehicle_id: string
  status: string
  leaflet_path: [number, number][]
  distance_km: number
  eta_minutes: number
  remaining_minutes: number
  progress_pct: number
  route_risk_score: number
  max_hazard_severity_crossed: string
  avoided_hazard_ids: string[]
  routing_source: string
  routing_stale: boolean
  created_at: string
}

export interface HazardZone {
  id: string
  name: string
  severity: 'low' | 'medium' | 'high'
  reason: string
  source: string
  is_estimated: boolean
  is_simulated: boolean
  active: boolean
  leaflet_rings: [number, number][][]
  center_lat: number
  center_lon: number
  radius_m: number
  created_at: string
}

export interface WeatherSnapshot {
  id: number
  location_name: string
  lat: number
  lon: number
  temperature_c: number
  precipitation_mm: number
  rain_mm: number
  wind_speed_kmh: number
  weather_code: number
  condition_label: string
  source: string
  is_stale: boolean
  is_simulated: boolean
  fetched_at: string
}

export interface ApprovalOption {
  id: string
  label: string
  description: string
  action: string
  metadata?: Record<string, unknown>
}

export interface ApprovalRequest {
  id: string
  order_id: string
  dispatch_id: string | null
  trigger_type: string
  title: string
  summary: string
  options: ApprovalOption[]
  recommended_option_id: string | null
  status: string
  chosen_option_id: string | null
  human_note: string | null
  created_at: string
  resolved_at: string | null
}

export interface AgentLog {
  id: number
  timestamp: string
  agent_name: string
  action: string
  order_id: string | null
  input_json: Record<string, unknown>
  output_json: Record<string, unknown>
  reason: string
  used_llm: boolean
  is_fallback: boolean
}

export interface ShortageAlert {
  warehouse_id: string
  supply_type: string
  quantity_available: number
  quantity_reserved: number
  low_stock_threshold: number
  severity: string
}

export interface SimulationState {
  status: 'paused' | 'running'
  speed: number
  tick_count: number
  sim_time: string
  weather_stale: boolean
  routing_stale: boolean
  last_weather_poll: string | null
  last_ors_call: string | null
}

export interface PlatformState {
  warehouses: Warehouse[]
  vehicles: Vehicle[]
  relief_sites: ReliefSite[]
  orders: ReliefOrder[]
  dispatches: Dispatch[]
  hazards: HazardZone[]
  weather: WeatherSnapshot | null
  approvals: ApprovalRequest[]
  agent_logs: AgentLog[]
  shortage_alerts: ShortageAlert[]
  simulation: SimulationState | null
}
