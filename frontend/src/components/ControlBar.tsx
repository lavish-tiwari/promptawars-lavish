import {
  Activity,
  AlertTriangle,
  CloudRain,
  FastForward,
  Pause,
  Play,
  RefreshCw,
  RotateCcw,
  StepForward,
  Truck,
  Waves,
  Zap,
} from 'lucide-react'
import type { SimulationState, WeatherSnapshot } from '../types'

interface Props {
  sim: SimulationState | null
  weather: WeatherSnapshot | null
  wsMode: 'ws' | 'sync' | 'connecting'
  busyAction: string | null
  onStart: () => void
  onPause: () => void
  onSpeed: (s: number) => void
  onStepTick: () => void
  onInjectFlood: () => void
  onBreakVehicle: () => void
  onDemandSurge: () => void
  onRefreshWeather: () => void
  onReset: () => void
}

export function ControlBar({
  sim,
  weather,
  wsMode,
  busyAction,
  onStart,
  onPause,
  onSpeed,
  onStepTick,
  onInjectFlood,
  onBreakVehicle,
  onDemandSurge,
  onRefreshWeather,
  onReset,
}: Props) {
  const isRunning = sim?.status === 'running'
  const speeds = [0.5, 1, 2, 5]

  return (
    <header className="flex flex-col gap-2 border-b border-slate-800 bg-slate-900/95 px-4 py-2.5 backdrop-blur">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-cyan-500/15 text-cyan-400 ring-1 ring-cyan-500/30">
            <Activity className="h-5 w-5" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-sm font-bold tracking-tight text-white sm:text-base">
                Hyderabad Flood Relief — Multi-Agent Command
              </h1>
              <span className="rounded-full bg-indigo-500/20 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-indigo-300 ring-1 ring-indigo-500/30">
                Simulated Scenario
              </span>
              <span
                className={`rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase ${
                  wsMode === 'ws'
                    ? 'bg-emerald-500/20 text-emerald-300'
                    : 'bg-cyan-500/20 text-cyan-300'
                }`}
              >
                {wsMode === 'ws' ? 'Live WS' : wsMode === 'sync' ? 'Live Sync' : 'Connecting'}
              </span>
            </div>
            <p className="text-[11px] text-slate-400">
              3 Warehouses • 8 Vehicles • 12 Relief Sites • LangGraph 7-Agent Coordinator • Hazard zones are estimates/simulated
            </p>
          </div>
        </div>

        {/* Weather & Stale telemetry badges */}
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <div className="flex items-center gap-2 rounded-lg border border-slate-800 bg-slate-950 px-2.5 py-1.5">
            <CloudRain className="h-4 w-4 text-sky-400" />
            {weather ? (
              <span className="text-slate-200">
                {weather.temperature_c.toFixed(1)}°C • {weather.precipitation_mm.toFixed(1)} mm •{' '}
                <span className="text-slate-400">{weather.condition_label}</span>
              </span>
            ) : (
              <span className="text-slate-400">No weather data</span>
            )}
            {(sim?.weather_stale || weather?.is_stale) && (
              <span className="rounded bg-amber-500/20 px-1.5 py-0.5 text-[10px] font-bold uppercase text-amber-300 ring-1 ring-amber-500/40">
                Weather Stale
              </span>
            )}
            {sim?.routing_stale && (
              <span className="rounded bg-amber-500/20 px-1.5 py-0.5 text-[10px] font-bold uppercase text-amber-300 ring-1 ring-amber-500/40">
                Routing Stale
              </span>
            )}
            <button
              onClick={onRefreshWeather}
              disabled={busyAction !== null}
              title="Poll Open-Meteo"
              className="ml-1 rounded p-1 text-slate-400 hover:bg-slate-800 hover:text-white disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${busyAction === 'weather' ? 'animate-spin' : ''}`} />
            </button>
          </div>

          <div className="rounded-lg border border-slate-800 bg-slate-950 px-2.5 py-1.5 font-mono text-[11px] text-slate-300">
            Tick #{sim?.tick_count ?? 0} • {sim?.speed ?? 1}x
          </div>
        </div>
      </div>

      {/* Simulation & Scenario Controls */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-1.5">
          {isRunning ? (
            <button
              onClick={onPause}
              className="inline-flex items-center gap-1.5 rounded-lg bg-amber-500/20 px-3 py-1.5 text-xs font-semibold text-amber-200 ring-1 ring-amber-500/40 hover:bg-amber-500/30"
            >
              <Pause className="h-3.5 w-3.5" /> Pause
            </button>
          ) : (
            <button
              onClick={onStart}
              className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-500/20 px-3 py-1.5 text-xs font-semibold text-emerald-200 ring-1 ring-emerald-500/40 hover:bg-emerald-500/30"
            >
              <Play className="h-3.5 w-3.5" /> Start Sim
            </button>
          )}

          <button
            onClick={onStepTick}
            disabled={busyAction !== null}
            className="inline-flex items-center gap-1 rounded-lg bg-slate-800 px-2.5 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-700 disabled:opacity-50"
            title="Advance 1 tick"
          >
            <StepForward className="h-3.5 w-3.5" /> Step
          </button>

          <div className="ml-1 flex items-center rounded-lg border border-slate-800 bg-slate-950 p-0.5">
            <FastForward className="mx-1.5 h-3.5 w-3.5 text-slate-400" />
            {speeds.map((s) => (
              <button
                key={s}
                onClick={() => onSpeed(s)}
                className={`rounded px-2 py-1 text-[11px] font-semibold ${
                  sim?.speed === s
                    ? 'bg-cyan-500 text-slate-950'
                    : 'text-slate-400 hover:text-white'
                }`}
              >
                {s}x
              </button>
            ))}
          </div>
        </div>

        {/* Disruption / Scenario Injectors */}
        <div className="flex flex-wrap items-center gap-1.5">
          <button
            onClick={onInjectFlood}
            disabled={busyAction !== null}
            className="inline-flex items-center gap-1.5 rounded-lg bg-red-500/20 px-2.5 py-1.5 text-xs font-semibold text-red-200 ring-1 ring-red-500/40 hover:bg-red-500/30 disabled:opacity-50"
          >
            <Waves className="h-3.5 w-3.5" /> Inject Flood
          </button>
          <button
            onClick={onBreakVehicle}
            disabled={busyAction !== null}
            className="inline-flex items-center gap-1.5 rounded-lg bg-orange-500/20 px-2.5 py-1.5 text-xs font-semibold text-orange-200 ring-1 ring-orange-500/40 hover:bg-orange-500/30 disabled:opacity-50"
          >
            <Truck className="h-3.5 w-3.5" /> Break Vehicle
          </button>
          <button
            onClick={onDemandSurge}
            disabled={busyAction !== null}
            className="inline-flex items-center gap-1.5 rounded-lg bg-violet-500/20 px-2.5 py-1.5 text-xs font-semibold text-violet-200 ring-1 ring-violet-500/40 hover:bg-violet-500/30 disabled:opacity-50"
          >
            <Zap className="h-3.5 w-3.5" /> Demand Surge
          </button>
          <button
            onClick={onReset}
            disabled={busyAction !== null}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800/80 px-2.5 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-700 disabled:opacity-50"
          >
            <RotateCcw className="h-3.5 w-3.5" /> Reset
          </button>
        </div>
      </div>

      {sim?.weather_stale && (
        <div className="flex items-center gap-1.5 text-[11px] text-amber-300/90">
          <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
          Weather snapshot is cached/simulated baseline. Click the refresh icon to poll live Open-Meteo telemetry.
        </div>
      )}
    </header>
  )
}
