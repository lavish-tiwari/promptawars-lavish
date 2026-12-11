import type { PlatformState } from './types'

async function postJson<T>(url: string, body?: unknown): Promise<T> {
  const res = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: body !== undefined ? JSON.stringify(body) : undefined,
  })
  if (!res.ok) {
    const errText = await res.text()
    throw new Error(errText || `HTTP ${res.status}`)
  }
  return res.json() as Promise<T>
}

export async function fetchState(): Promise<PlatformState> {
  const res = await fetch('/api/state')
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json() as Promise<PlatformState>
}

export async function submitOrder(payload: {
  raw_text?: string
  site_id?: string
  items_requested?: Record<string, number>
  urgency?: number
  people_affected?: number
  is_medical_or_rescue?: boolean
}): Promise<{ result: { summary: string }; state: PlatformState }> {
  return postJson('/api/orders', payload)
}

export async function cancelOrder(orderId: string): Promise<{ state: PlatformState }> {
  return postJson(`/api/orders/${orderId}/cancel`)
}

export async function resolveApproval(
  approvalId: string,
  payload: { decision: 'approve' | 'reject'; chosen_option_id?: string; human_note?: string },
): Promise<{ result: { summary: string }; state: PlatformState }> {
  return postJson(`/api/approvals/${approvalId}/resolve`, payload)
}

export async function simStart(): Promise<PlatformState> {
  return postJson('/api/sim/start')
}

export async function simPause(): Promise<PlatformState> {
  return postJson('/api/sim/pause')
}

export async function simSpeed(speed: number): Promise<PlatformState> {
  return postJson('/api/sim/speed', { speed })
}

export async function simTick(ticks = 1): Promise<{ state: PlatformState }> {
  return postJson(`/api/sim/tick?ticks=${ticks}`)
}

export async function simReset(): Promise<PlatformState> {
  return postJson('/api/sim/reset')
}

export async function simInjectFlood(payload: {
  lat?: number
  lon?: number
  severity?: 'low' | 'medium' | 'high'
  radius_m?: number
}): Promise<{ recheck: { summary: string }; state: PlatformState }> {
  return postJson('/api/sim/inject-flood', payload)
}

export async function simBreakVehicle(vehicleId?: string): Promise<{ result: { summary: string }; state: PlatformState }> {
  return postJson('/api/sim/break-vehicle', vehicleId ? { vehicle_id: vehicleId } : {})
}

export async function simDemandSurge(): Promise<{ state: PlatformState }> {
  return postJson('/api/sim/demand-surge')
}

export async function refreshWeather(): Promise<{ state: PlatformState }> {
  return postJson('/api/weather/refresh')
}
