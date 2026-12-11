import { useCallback, useEffect, useRef, useState } from 'react'
import {
  cancelOrder,
  fetchState,
  refreshWeather,
  resolveApproval,
  simBreakVehicle,
  simDemandSurge,
  simInjectFlood,
  simPause,
  simReset,
  simSpeed,
  simStart,
  simTick,
  submitOrder,
} from './api'
import { AgentFeed } from './components/AgentFeed'
import { ApprovalInbox } from './components/ApprovalInbox'
import { ControlBar } from './components/ControlBar'
import { HyderabadMap } from './components/HyderabadMap'
import { InventoryPanel } from './components/InventoryPanel'
import { OrderComposer } from './components/OrderComposer'
import { OrderQueue } from './components/OrderQueue'
import type { PlatformState } from './types'

export function App() {
  const [state, setState] = useState<PlatformState | null>(null)
  const [wsMode, setWsMode] = useState<'ws' | 'sync' | 'connecting'>('connecting')
  const [busyAction, setBusyAction] = useState<string | null>(null)
  const [banner, setBanner] = useState<string | null>(null)
  const simRunningRef = useRef(false)
  const speedRef = useRef(1)

  useEffect(() => {
    simRunningRef.current = state?.simulation?.status === 'running'
    speedRef.current = state?.simulation?.speed ?? 1
  }, [state])

  // Initial hydration
  useEffect(() => {
    fetchState()
      .then((s) => setState(s))
      .catch((err) => setBanner(`Failed to load initial state: ${err.message}`))
  }, [])

  // WebSocket live channel with automatic serverless fallback sync
  useEffect(() => {
    let ws: WebSocket | null = null
    let fallbackTimer: number | null = null
    let closedByCleanup = false

    const startSyncFallback = () => {
      setWsMode('sync')
      if (fallbackTimer !== null) return
      fallbackTimer = window.setInterval(async () => {
        try {
          if (simRunningRef.current) {
            const res = await simTick(1)
            setState(res.state)
          } else {
            const s = await fetchState()
            setState(s)
          }
        } catch {
          // ignore transient poll errors
        }
      }, 1500)
    }

    try {
      const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
      ws = new WebSocket(`${proto}//${window.location.host}/ws/live`)

      ws.onopen = () => {
        setWsMode('ws')
        if (fallbackTimer !== null) {
          clearInterval(fallbackTimer)
          fallbackTimer = null
        }
      }

      ws.onmessage = (evt) => {
        try {
          const msg = JSON.parse(evt.data)
          if (msg.event_type === 'state_snapshot' && msg.payload) {
            setState(msg.payload as PlatformState)
          }
        } catch {
          // ignore malformed messages
        }
      }

      ws.onerror = () => {
        if (!closedByCleanup) startSyncFallback()
      }

      ws.onclose = () => {
        if (!closedByCleanup) startSyncFallback()
      }
    } catch {
      startSyncFallback()
    }

    return () => {
      closedByCleanup = true
      if (ws && ws.readyState <= WebSocket.OPEN) ws.close()
      if (fallbackTimer !== null) clearInterval(fallbackTimer)
    }
  }, [])

  const runAction = useCallback(async (key: string, fn: () => Promise<void>) => {
    setBusyAction(key)
    try {
      await fn()
    } catch (err) {
      setBanner(`Action error: ${err instanceof Error ? err.message : String(err)}`)
    } finally {
      setBusyAction(null)
    }
  }, [])

  const handleSubmitText = (text: string) =>
    runAction('order', async () => {
      const res = await submitOrder({ raw_text: text })
      setState(res.state)
      setBanner(res.result.summary)
    })

  const handleCancelOrder = (orderId: string) =>
    runAction('cancel', async () => {
      const res = await cancelOrder(orderId)
      setState(res.state)
      setBanner(`Order ${orderId} cancelled and reserved stock released.`)
    })

  const handleResolveApproval = (
    approvalId: string,
    decision: 'approve' | 'reject',
    optionId?: string,
  ) =>
    runAction('approval', async () => {
      const res = await resolveApproval(approvalId, { decision, chosen_option_id: optionId })
      setState(res.state)
      setBanner(res.result.summary)
    })

  if (!state) {
    return (
      <div className="flex h-screen items-center justify-center bg-slate-950 text-sm text-slate-300">
        Connecting to Hyderabad Flood Relief Command Center...
      </div>
    )
  }

  const activeDispatches = state.dispatches.filter((d) => d.status === 'en_route').length
  const pendingApprovals = state.approvals.filter((a) => a.status === 'pending').length

  return (
    <div className="flex min-h-screen flex-col bg-slate-950 text-slate-100">
      <ControlBar
        sim={state.simulation}
        weather={state.weather}
        wsMode={wsMode}
        busyAction={busyAction}
        onStart={() => runAction('start', async () => setState(await simStart()))}
        onPause={() => runAction('pause', async () => setState(await simPause()))}
        onSpeed={(s) => runAction('speed', async () => setState(await simSpeed(s)))}
        onStepTick={() =>
          runAction('tick', async () => {
            const res = await simTick(1)
            setState(res.state)
          })
        }
        onInjectFlood={() =>
          runAction('flood', async () => {
            const res = await simInjectFlood({ severity: 'high', radius_m: 650 })
            setState(res.state)
            setBanner(`Flood injected: ${res.recheck.summary}`)
          })
        }
        onBreakVehicle={() =>
          runAction('break', async () => {
            const res = await simBreakVehicle()
            setState(res.state)
            setBanner(res.result.summary)
          })
        }
        onDemandSurge={() =>
          runAction('surge', async () => {
            const res = await simDemandSurge()
            setState(res.state)
            setBanner('Demand surge injected across Hyderabad relief sites.')
          })
        }
        onRefreshWeather={() =>
          runAction('weather', async () => {
            const res = await refreshWeather()
            setState(res.state)
            setBanner('Weather telemetry refreshed from Open-Meteo.')
          })
        }
        onReset={() =>
          runAction('reset', async () => {
            setState(await simReset())
            setBanner('Scenario reset to Hyderabad baseline seed.')
          })
        }
      />

      {banner && (
        <div className="flex items-center justify-between border-b border-cyan-500/20 bg-cyan-950/30 px-4 py-1.5 text-xs text-cyan-200">
          <span>{banner}</span>
          <button onClick={() => setBanner(null)} className="text-[11px] text-cyan-400 hover:underline">
            Dismiss
          </button>
        </div>
      )}

      {/* KPI Strip */}
      <div className="grid grid-cols-2 gap-2 px-4 pt-3 sm:grid-cols-5">
        <div className="rounded-lg border border-slate-800 bg-slate-900/70 px-3 py-2">
          <div className="text-[10px] uppercase text-slate-400">Active Orders</div>
          <div className="text-lg font-bold text-white">{state.orders.length}</div>
        </div>
        <div className="rounded-lg border border-slate-800 bg-slate-900/70 px-3 py-2">
          <div className="text-[10px] uppercase text-slate-400">En-Route Dispatches</div>
          <div className="text-lg font-bold text-cyan-400">{activeDispatches}</div>
        </div>
        <div className="rounded-lg border border-slate-800 bg-slate-900/70 px-3 py-2">
          <div className="text-[10px] uppercase text-slate-400">Fleet Available</div>
          <div className="text-lg font-bold text-emerald-400">
            {state.vehicles.filter((v) => v.status === 'available').length} / {state.vehicles.length}
          </div>
        </div>
        <div className="rounded-lg border border-slate-800 bg-slate-900/70 px-3 py-2">
          <div className="text-[10px] uppercase text-slate-400">Active Hazards (Est/Sim)</div>
          <div className="text-lg font-bold text-red-400">{state.hazards.length}</div>
        </div>
        <div className="rounded-lg border border-slate-800 bg-slate-900/70 px-3 py-2">
          <div className="text-[10px] uppercase text-slate-400">Approval Inbox</div>
          <div className={`text-lg font-bold ${pendingApprovals > 0 ? 'text-amber-400' : 'text-slate-300'}`}>
            {pendingApprovals} Pending
          </div>
        </div>
      </div>

      {/* Main Workspace */}
      <main className="grid flex-1 grid-cols-1 gap-3 p-4 lg:grid-cols-12">
        {/* Left: Request Bar + Live Map + Agent Feed */}
        <div className="flex flex-col gap-3 lg:col-span-7">
          <OrderComposer busy={busyAction !== null} onSubmitText={handleSubmitText} />
          <div className="h-[440px] lg:h-[490px]">
            <HyderabadMap
              warehouses={state.warehouses}
              reliefSites={state.relief_sites}
              vehicles={state.vehicles}
              hazards={state.hazards}
              dispatches={state.dispatches}
            />
          </div>
          <AgentFeed logs={state.agent_logs} />
        </div>

        {/* Right: Approval Inbox + Order Queue + Inventory */}
        <div className="flex flex-col gap-3 lg:col-span-5">
          <ApprovalInbox
            approvals={state.approvals}
            busy={busyAction !== null}
            onResolve={handleResolveApproval}
          />
          <OrderQueue
            orders={state.orders}
            sites={state.relief_sites}
            onCancelOrder={handleCancelOrder}
          />
          <InventoryPanel warehouses={state.warehouses} shortageAlerts={state.shortage_alerts} />
        </div>
      </main>
    </div>
  )
}

export default App
