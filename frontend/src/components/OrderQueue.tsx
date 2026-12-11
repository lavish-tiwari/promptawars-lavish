import { Ban, Clock, Flame, PackageCheck } from 'lucide-react'
import type { ReliefOrder, ReliefSite } from '../types'

interface Props {
  orders: ReliefOrder[]
  sites: ReliefSite[]
  onCancelOrder: (orderId: string) => void
}

const STATUS_STYLE: Record<string, string> = {
  in_transit: 'bg-cyan-500/20 text-cyan-300 ring-cyan-500/30',
  dispatched: 'bg-cyan-500/20 text-cyan-300 ring-cyan-500/30',
  awaiting_approval: 'bg-amber-500/20 text-amber-300 ring-amber-500/40',
  delivered: 'bg-emerald-500/20 text-emerald-300 ring-emerald-500/30',
  partially_delivered: 'bg-teal-500/20 text-teal-300 ring-teal-500/30',
  unreachable: 'bg-red-500/20 text-red-300 ring-red-500/40',
  cancelled: 'bg-slate-700/40 text-slate-400 ring-slate-600/40',
  pending: 'bg-slate-700/60 text-slate-200 ring-slate-600/40',
  reserved: 'bg-indigo-500/20 text-indigo-300 ring-indigo-500/30',
}

export function OrderQueue({ orders, sites, onCancelOrder }: Props) {
  const siteMap = new Map(sites.map((s) => [s.id, s]))

  return (
    <section className="flex flex-col rounded-xl border border-slate-800 bg-slate-900/90">
      <div className="flex items-center justify-between border-b border-slate-800 px-3 py-2">
        <div className="flex items-center gap-2">
          <Flame className="h-4 w-4 text-orange-400" />
          <h2 className="text-xs font-bold uppercase tracking-wider text-slate-200">
            Priority Order Queue ({orders.length})
          </h2>
        </div>
        <span className="text-[10px] text-slate-400">Sorted by Priority Score</span>
      </div>

      <div className="max-h-72 space-y-2 overflow-y-auto p-2.5">
        {orders.length === 0 ? (
          <p className="py-6 text-center text-xs text-slate-500">
            No active relief orders. Submit a text request or click Demand Surge.
          </p>
        ) : (
          orders.map((o) => {
            const site = siteMap.get(o.site_id)
            const canCancel = !['delivered', 'partially_delivered', 'cancelled'].includes(o.status)
            return (
              <div
                key={o.id}
                className="rounded-lg border border-slate-800 bg-slate-950/80 p-2.5 text-xs"
              >
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="font-mono text-[11px] font-bold text-white">{o.id}</span>
                      <span
                        className={`rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase ring-1 ${
                          STATUS_STYLE[o.status] || 'bg-slate-800 text-slate-300 ring-slate-700'
                        }`}
                      >
                        {o.status.replace('_', ' ')}
                      </span>
                      {o.is_medical_or_rescue && (
                        <span className="rounded bg-rose-500/20 px-1.5 py-0.5 text-[10px] font-semibold text-rose-300">
                          MED/RESCUE
                        </span>
                      )}
                      {o.partial_fulfilment && (
                        <span className="rounded bg-amber-500/20 px-1.5 py-0.5 text-[10px] font-semibold text-amber-300">
                          PARTIAL
                        </span>
                      )}
                    </div>
                    <div className="mt-1 font-medium text-slate-200">
                      {site ? `${site.name} (${site.area})` : o.site_id}
                    </div>
                  </div>

                  <div className="text-right">
                    <div className="text-sm font-extrabold text-cyan-400">{o.priority_score.toFixed(1)}</div>
                    <div className="text-[10px] text-slate-500">Priority</div>
                  </div>
                </div>

                {o.raw_request_text && (
                  <p className="mt-1 line-clamp-2 text-[11px] italic text-slate-400">
                    "{o.raw_request_text}"
                  </p>
                )}

                <div className="mt-2 flex flex-wrap items-center justify-between gap-2 border-t border-slate-800/80 pt-1.5 text-[11px] text-slate-300">
                  <div className="flex flex-wrap gap-1.5">
                    {Object.entries(o.items_requested).map(([k, v]) => (
                      <span key={k} className="rounded bg-slate-900 px-1.5 py-0.5 font-mono text-[10px]">
                        {k}: {o.items_allocated?.[k] ? `${o.items_allocated[k]}/` : ''}
                        {v}
                      </span>
                    ))}
                  </div>
                  <div className="flex items-center gap-2 text-[10px] text-slate-400">
                    <span className="inline-flex items-center gap-0.5">
                      <Clock className="h-3 w-3" /> {o.wait_minutes.toFixed(0)}m
                    </span>
                    <span>• {o.people_affected} ppl</span>
                    {o.assigned_vehicle_id && (
                      <span className="inline-flex items-center gap-0.5 text-cyan-300">
                        <PackageCheck className="h-3 w-3" /> {o.assigned_vehicle_id}
                      </span>
                    )}
                    {canCancel && (
                      <button
                        onClick={() => onCancelOrder(o.id)}
                        className="inline-flex items-center gap-0.5 rounded bg-slate-800 px-1.5 py-0.5 text-[10px] text-slate-300 hover:bg-red-500/20 hover:text-red-300"
                        title="Cancel order & release stock"
                      >
                        <Ban className="h-2.5 w-2.5" /> Cancel
                      </button>
                    )}
                  </div>
                </div>
              </div>
            )
          })
        )}
      </div>
    </section>
  )
}
