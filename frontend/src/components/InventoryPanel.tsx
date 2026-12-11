import { AlertCircle, Boxes } from 'lucide-react'
import type { ShortageAlert, Warehouse } from '../types'

interface Props {
  warehouses: Warehouse[]
  shortageAlerts: ShortageAlert[]
}

export function InventoryPanel({ warehouses, shortageAlerts }: Props) {
  return (
    <section className="flex flex-col rounded-xl border border-slate-800 bg-slate-900/90">
      <div className="flex items-center justify-between border-b border-slate-800 px-3 py-2">
        <div className="flex items-center gap-2">
          <Boxes className="h-4 w-4 text-indigo-400" />
          <h2 className="text-xs font-bold uppercase tracking-wider text-slate-200">
            Warehouse Inventory
          </h2>
        </div>
        {shortageAlerts.length > 0 && (
          <span className="inline-flex items-center gap-1 rounded-full bg-amber-500/20 px-2 py-0.5 text-[10px] font-bold text-amber-300 ring-1 ring-amber-500/40">
            <AlertCircle className="h-3 w-3" /> {shortageAlerts.length} Low Stock
          </span>
        )}
      </div>

      <div className="max-h-72 space-y-2.5 overflow-y-auto p-2.5">
        {warehouses.map((wh) => (
          <div key={wh.id} className="rounded-lg border border-slate-800 bg-slate-950/80 p-2.5">
            <div className="flex items-center justify-between">
              <div className="text-xs font-semibold text-white">{wh.name}</div>
              <span className="text-[10px] text-slate-400">{wh.zone_name}</span>
            </div>
            <div className="mt-2 grid grid-cols-1 gap-1.5 sm:grid-cols-2">
              {wh.inventory_items.map((item) => {
                const total = item.quantity_available + item.quantity_reserved
                const capRef = Math.max(total, item.low_stock_threshold * 4, 1)
                const availPct = Math.min(100, (item.quantity_available / capRef) * 100)
                return (
                  <div key={item.id} className="rounded bg-slate-900/90 p-1.5 text-[11px]">
                    <div className="flex items-center justify-between">
                      <span className="capitalize text-slate-300">{item.supply_type.replace('_', ' ')}</span>
                      <span
                        className={`font-mono font-bold ${
                          item.is_low_stock ? 'text-amber-400' : 'text-emerald-400'
                        }`}
                      >
                        {item.quantity_available}
                        {item.quantity_reserved > 0 && (
                          <span className="text-cyan-400"> (+{item.quantity_reserved} res)</span>
                        )}
                      </span>
                    </div>
                    <div className="mt-1 h-1.5 w-full overflow-hidden rounded-full bg-slate-800">
                      <div
                        className={`h-full rounded-full ${
                          item.is_low_stock ? 'bg-amber-500' : 'bg-emerald-500'
                        }`}
                        style={{ width: `${availPct}%` }}
                      />
                    </div>
                  </div>
                )
              })}
            </div>
          </div>
        ))}
      </div>
    </section>
  )
}
