import { useState } from 'react'
import { CheckCircle2, ShieldAlert, XCircle } from 'lucide-react'
import type { ApprovalRequest } from '../types'

interface Props {
  approvals: ApprovalRequest[]
  busy: boolean
  onResolve: (approvalId: string, decision: 'approve' | 'reject', optionId?: string) => Promise<void>
}

export function ApprovalInbox({ approvals, busy, onResolve }: Props) {
  const [selectedOptions, setSelectedOptions] = useState<Record<string, string>>({})

  const pending = approvals.filter((a) => a.status === 'pending')
  const recent = approvals.filter((a) => a.status !== 'pending').slice(0, 3)

  return (
    <section className="flex flex-col rounded-xl border border-slate-800 bg-slate-900/90">
      <div className="flex items-center justify-between border-b border-slate-800 px-3 py-2">
        <div className="flex items-center gap-2">
          <ShieldAlert className="h-4 w-4 text-amber-400" />
          <h2 className="text-xs font-bold uppercase tracking-wider text-slate-200">
            Human Approval Inbox
          </h2>
        </div>
        {pending.length > 0 ? (
          <span className="rounded-full bg-amber-500/20 px-2 py-0.5 text-[10px] font-bold text-amber-300 ring-1 ring-amber-500/40">
            {pending.length} Action Required
          </span>
        ) : (
          <span className="text-[10px] text-slate-500">All Clear</span>
        )}
      </div>

      <div className="max-h-80 space-y-2.5 overflow-y-auto p-2.5">
        {pending.length === 0 && recent.length === 0 && (
          <p className="py-5 text-center text-xs text-slate-500">
            No escalations. High-risk routes, scarce-stock conflicts, or blocked medical orders appear here.
          </p>
        )}

        {pending.map((apr) => {
          const chosen = selectedOptions[apr.id] || apr.recommended_option_id || apr.options[0]?.id
          return (
            <div
              key={apr.id}
              className="rounded-lg border border-amber-500/40 bg-amber-950/20 p-2.5 text-xs"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="font-bold text-amber-200">{apr.title}</span>
                <span className="rounded bg-amber-500/20 px-1.5 py-0.5 text-[10px] font-semibold uppercase text-amber-300">
                  {apr.trigger_type.replace(/_/g, ' ')}
                </span>
              </div>
              <p className="mt-1 text-[11px] text-slate-300">{apr.summary}</p>

              <div className="mt-2 space-y-1.5">
                {apr.options.map((opt) => {
                  const isRec = opt.id === apr.recommended_option_id
                  const isSelected = chosen === opt.id
                  return (
                    <label
                      key={opt.id}
                      className={`flex cursor-pointer items-start gap-2 rounded border p-2 transition ${
                        isSelected
                          ? 'border-cyan-500/70 bg-slate-900'
                          : 'border-slate-800 bg-slate-950/70 hover:border-slate-700'
                      }`}
                    >
                      <input
                        type="radio"
                        name={`opt-${apr.id}`}
                        checked={isSelected}
                        onChange={() => setSelectedOptions((prev) => ({ ...prev, [apr.id]: opt.id }))}
                        className="mt-0.5 accent-cyan-400"
                      />
                      <div className="flex-1">
                        <div className="flex items-center gap-1.5 font-semibold text-slate-100">
                          {opt.label}
                          {isRec && (
                            <span className="rounded bg-emerald-500/20 px-1 py-0.5 text-[9px] uppercase text-emerald-300">
                              Recommended
                            </span>
                          )}
                        </div>
                        <div className="text-[11px] text-slate-400">{opt.description}</div>
                      </div>
                    </label>
                  )
                })}
              </div>

              <div className="mt-2.5 flex items-center justify-end gap-2">
                <button
                  onClick={() => onResolve(apr.id, 'reject', chosen)}
                  disabled={busy}
                  className="inline-flex items-center gap-1 rounded-md border border-slate-700 bg-slate-800 px-2.5 py-1 text-[11px] font-semibold text-slate-300 hover:bg-red-500/20 hover:text-red-200 disabled:opacity-50"
                >
                  <XCircle className="h-3.5 w-3.5" /> Reject & Cancel
                </button>
                <button
                  onClick={() => onResolve(apr.id, 'approve', chosen)}
                  disabled={busy}
                  className="inline-flex items-center gap-1 rounded-md bg-emerald-500 px-3 py-1 text-[11px] font-bold text-slate-950 hover:bg-emerald-400 disabled:opacity-50"
                >
                  <CheckCircle2 className="h-3.5 w-3.5" /> Approve Option
                </button>
              </div>
            </div>
          )
        })}

        {recent.map((apr) => (
          <div
            key={apr.id}
            className="rounded-lg border border-slate-800 bg-slate-950/60 px-2.5 py-1.5 text-[11px] text-slate-400"
          >
            <span className="font-semibold text-slate-300">{apr.title}</span> —{' '}
            <span className="uppercase text-emerald-400">{apr.status}</span>
          </div>
        ))}
      </div>
    </section>
  )
}
