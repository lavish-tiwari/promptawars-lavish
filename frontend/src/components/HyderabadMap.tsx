import { useEffect, useRef } from 'react'
import L from 'leaflet'
import type { Dispatch, HazardZone, ReliefSite, Vehicle, Warehouse } from '../types'

interface Props {
  warehouses: Warehouse[]
  reliefSites: ReliefSite[]
  vehicles: Vehicle[]
  hazards: HazardZone[]
  dispatches: Dispatch[]
}

const HYDERABAD_CENTER: [number, number] = [17.385, 78.472]

function makeBadgeIcon(label: string, bg: string, border: string, pulse = false): L.DivIcon {
  const ring = pulse
    ? `<span style="position:absolute;inset:-4px;border-radius:9999px;border:2px solid ${border};opacity:0.65;animation:ping 1.5s cubic-bezier(0,0,0.2,1) infinite;"></span>`
    : ''
  return L.divIcon({
    className: 'custom-leaflet-badge',
    html: `<div style="position:relative;display:flex;align-items:center;justify-content:center;width:26px;height:26px;border-radius:9999px;background:${bg};border:2px solid ${border};color:#fff;font-weight:700;font-size:10px;box-shadow:0 2px 6px rgba(0,0,0,0.6);">${ring}${label}</div>`,
    iconSize: [26, 26],
    iconAnchor: [13, 13],
  })
}

function makeWarehouseIcon(): L.DivIcon {
  return L.divIcon({
    className: 'custom-wh-badge',
    html: `<div style="display:flex;align-items:center;justify-content:center;width:28px;height:28px;border-radius:6px;background:#4f46e5;border:2px solid #c7d2fe;color:#fff;font-weight:800;font-size:11px;box-shadow:0 2px 8px rgba(0,0,0,0.65);">WH</div>`,
    iconSize: [28, 28],
    iconAnchor: [14, 14],
  })
}

export function HyderabadMap({ warehouses, reliefSites, vehicles, hazards, dispatches }: Props) {
  const containerRef = useRef<HTMLDivElement | null>(null)
  const mapRef = useRef<L.Map | null>(null)
  const layersRef = useRef<{
    hazards: L.LayerGroup
    routes: L.LayerGroup
    sites: L.LayerGroup
    warehouses: L.LayerGroup
    vehicles: L.LayerGroup
  } | null>(null)

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return

    const map = L.map(containerRef.current, {
      center: HYDERABAD_CENTER,
      zoom: 12,
      zoomControl: true,
    })

    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      attribution: '&copy; OpenStreetMap contributors',
      maxZoom: 19,
    }).addTo(map)

    layersRef.current = {
      hazards: L.layerGroup().addTo(map),
      routes: L.layerGroup().addTo(map),
      sites: L.layerGroup().addTo(map),
      warehouses: L.layerGroup().addTo(map),
      vehicles: L.layerGroup().addTo(map),
    }
    mapRef.current = map

    return () => {
      map.remove()
      mapRef.current = null
      layersRef.current = null
    }
  }, [])

  useEffect(() => {
    const layers = layersRef.current
    if (!layers) return

    // 1. Hazard Zones (server already converted [lon, lat] -> Leaflet [lat, lon])
    layers.hazards.clearLayers()
    for (const h of hazards) {
      const color =
        h.severity === 'high' ? '#ef4444' : h.severity === 'medium' ? '#f59e0b' : '#eab308'
      for (const ring of h.leaflet_rings) {
        L.polygon(ring, {
          color,
          fillColor: color,
          fillOpacity: h.severity === 'high' ? 0.36 : 0.24,
          weight: 2,
          dashArray: h.source === 'weather_estimate' ? '6 4' : undefined,
        })
          .bindPopup(
            `<div class="text-xs space-y-1">
              <div class="font-bold text-sm">${h.name}</div>
              <div>Severity: <span class="uppercase font-semibold">${h.severity}</span></div>
              <div>Label: <span class="text-amber-300">${h.is_estimated ? 'Estimated' : 'Observed'} / ${h.is_simulated ? 'Simulated' : 'Live'}</span></div>
              <div class="text-slate-300">${h.reason}</div>
            </div>`,
          )
          .addTo(layers.hazards)
      }
    }

    // 2. Routes
    layers.routes.clearLayers()
    for (const d of dispatches) {
      if (!d.leaflet_path || d.leaflet_path.length < 2) continue
      if (d.status === 'cancelled' || d.status === 'aborted' || d.status === 'reassigned') continue

      const isActive = d.status === 'en_route' || d.status === 'rerouting'
      const isPendingApproval = d.status === 'awaiting_approval'
      const color = isActive ? '#06b6d4' : isPendingApproval ? '#f59e0b' : '#10b981'

      L.polyline(d.leaflet_path, {
        color,
        weight: isActive ? 4.5 : 2.5,
        opacity: isActive ? 0.92 : 0.45,
        dashArray: isPendingApproval ? '6 6' : d.routing_stale ? '10 4' : undefined,
      })
        .bindPopup(
          `<div class="text-xs space-y-1">
            <div class="font-bold">Dispatch ${d.id}</div>
            <div>Order: ${d.order_id} | Vehicle: ${d.vehicle_id}</div>
            <div>Distance: ${d.distance_km} km | ETA: ${d.remaining_minutes}/${d.eta_minutes} min</div>
            <div>Progress: ${d.progress_pct.toFixed(0)}% | Source: ${d.routing_source}${d.routing_stale ? ' (STALE)' : ''}</div>
          </div>`,
        )
        .addTo(layers.routes)
    }

    // 3. Relief Sites (Hospitals & Shelters)
    layers.sites.clearLayers()
    for (const s of reliefSites) {
      const isHosp = s.site_type === 'hospital'
      const icon = makeBadgeIcon(
        isHosp ? 'H' : 'S',
        isHosp ? '#dc2626' : '#0d9488',
        isHosp ? '#fecaca' : '#99f6e4',
      )
      L.marker([s.lat, s.lon], { icon })
        .bindPopup(
          `<div class="text-xs space-y-1">
            <div class="font-bold text-sm">${s.name}</div>
            <div>Type: ${s.site_type.toUpperCase()} (${s.area})</div>
            <div>Occupancy: ${s.current_occupancy} / ${s.capacity}</div>
            <div>Vulnerability: ${(s.vulnerability_score * 100).toFixed(0)}% | <span class="text-cyan-300">Simulated</span></div>
          </div>`,
        )
        .addTo(layers.sites)
    }

    // 4. Warehouses
    layers.warehouses.clearLayers()
    const whIcon = makeWarehouseIcon()
    for (const wh of warehouses) {
      const stockLines = wh.inventory_items
        .map((i) => `<div>${i.supply_type}: <b>${i.quantity_available}</b> avail (${i.quantity_reserved} res)</div>`)
        .join('')
      L.marker([wh.lat, wh.lon], { icon: whIcon })
        .bindPopup(
          `<div class="text-xs space-y-1">
            <div class="font-bold text-sm">${wh.name}</div>
            <div class="text-indigo-300">${wh.zone_name} • Simulated Depot</div>
            <div class="pt-1 border-t border-slate-700">${stockLines}</div>
          </div>`,
        )
        .addTo(layers.warehouses)
    }

    // 5. Vehicles (moving positions)
    layers.vehicles.clearLayers()
    for (const v of vehicles) {
      const isEnRoute = v.status === 'en_route'
      const isBroken = v.status === 'broken_down'
      const bg = isBroken ? '#7f1d1d' : isEnRoute ? '#0284c7' : '#059669'
      const border = isBroken ? '#fca5a5' : isEnRoute ? '#67e8f9' : '#6ee7b7'
      const shortNum = v.id.replace('veh-', 'V')
      const icon = makeBadgeIcon(isBroken ? '!' : shortNum, bg, border, isEnRoute)
      L.marker([v.current_lat, v.current_lon], { icon, zIndexOffset: 500 })
        .bindPopup(
          `<div class="text-xs space-y-1">
            <div class="font-bold text-sm">${v.name}</div>
            <div>Status: <span class="uppercase font-semibold">${v.status}</span></div>
            <div>Type: ${v.vehicle_type} | Cap: ${v.capacity_units}u | Fuel: ${v.fuel_pct.toFixed(0)}%</div>
            ${v.active_dispatch_id ? `<div>Active Dispatch: ${v.active_dispatch_id}</div>` : ''}
            <div class="text-cyan-300">Simulated Telemetry</div>
          </div>`,
        )
        .addTo(layers.vehicles)
    }
  }, [warehouses, reliefSites, vehicles, hazards, dispatches])

  return (
    <div className="relative h-full w-full overflow-hidden rounded-xl border border-slate-800 bg-slate-900">
      <div ref={containerRef} className="h-full w-full" />
      <div className="pointer-events-none absolute bottom-3 left-3 z-[400] flex flex-wrap items-center gap-2 rounded-lg border border-slate-700/80 bg-slate-950/90 px-2.5 py-1.5 text-[11px] text-slate-200 backdrop-blur">
        <span className="inline-flex items-center gap-1"><span className="h-2.5 w-2.5 rounded bg-indigo-500" /> Warehouse (3)</span>
        <span className="inline-flex items-center gap-1"><span className="h-2.5 w-2.5 rounded-full bg-red-600" /> Hospital (3)</span>
        <span className="inline-flex items-center gap-1"><span className="h-2.5 w-2.5 rounded-full bg-teal-600" /> Shelter (9)</span>
        <span className="inline-flex items-center gap-1"><span className="h-2.5 w-2.5 rounded-full bg-sky-500" /> Moving Vehicle</span>
        <span className="inline-flex items-center gap-1"><span className="h-2.5 w-2.5 rounded bg-red-500/70" /> High Flood</span>
        <span className="inline-flex items-center gap-1"><span className="h-2.5 w-2.5 rounded bg-amber-500/70" /> Med Flood (Estimated)</span>
      </div>
    </div>
  )
}
