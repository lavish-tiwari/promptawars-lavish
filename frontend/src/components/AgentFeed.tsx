import { Bot } from 'lucide-react'
import type { AgentLog } from '../types'

interface Props {
  logs: AgentLog[]
}

const AGENT_COLOR: Record<string, string> = {
  CoordinatorAgent: 'bg-cyan-500/20 text-cyan-300',
  DemandAgent: 'bg-violet-500/20 text-violet-300',
  InventoryAgent: 'bg-indigo-500/20 text-indigo-300',
  FleetAgent: 'bg-emerald-500/20 text-emerald-300',
  RoutingAgent: 'bg-sky-500/20 text-sky-300',
  DispatchAgent: 'bg-teal-500/20 text-teal-300',
  WeatherHazardAgent: 'bg-amber-500/20 text-amber-300',
}

export function AgentFeed({ logs }: Props) {
  return (
    <section className="flex flex-col rounded-xl border border-slate-800 bg-slate-900/90">
      <div className="flex items-center justify-between border-b border-slate-800 px-3 py-2">
        <div className="flex items-center gap-2">
          <Bot className="h-4 w-4 text-cyan-400" />
          <h2 className="text-xs font-bold uppercase tracking-wider text-slate-200">
            Live Agent Activity Feed ({logs.length})
          </h2>
        </div>
        <span className="text-[10px] text-slate-400">Audited Reasoning Log</span>
      </div>

      <div className="max-h-80 space-y-1.5 overflow-y-auto p-2.5">
        {logs.map((lg) => (
          <div
            key={lg.id}
            className="rounded-lg border border-slate-800/80 bg-slate-950/80 p-2 text-[11px]"
          >
            <div className="flex flex-wrap items-center justify-between gap-1">
              <div className="flex items-center gap-1.5">
                <span
                  className={`rounded px-1.5 py-0.5 text-[10px] font-bold ${
                    AGENT_COLOR[lg.agent_name] || 'bg-slate-800 text-slate-300'
                  }`}
                >
                  {lg.agent_name}
                </span>
                <span className="font-mono text-[10px] text-slate-400">{lg.action}</span>
                {lg.order_id && (
                  <span className="font-mono text-[10px] text-cyan-400">{lg.order_id}</span>
                )}
              </div>
              <div className="flex items-center gap-1.5 text-[10px] text-slate-500">
                {lg.used_llm ? (
                  <span className="rounded bg-fuchsia-500/20 px-1 py-0.5 text-[9px] font-semibold text-fuchsia-300">
                    Gemini
                  </span>
                ) : lg.is_fallback ? (
                  <span className="rounded bg-slate-800 px-1 py-0.5 text-[9px] font-semibold text-slate-400">
                    Rule Fallback
                  </span>
                ) : null}
                <span>{new Date(lg.timestamp).toLocaleTimeString()}</span>
              </div>
            </div>
            <p className="mt-1 text-slate-200">{lg.reason}</p>
          </div>
        ))}
      </div>
    </section>
  )
}
