import { useState, type FormEvent } from 'react'
import { Send } from 'lucide-react'

interface Props {
  busy: boolean
  onSubmitText: (text: string) => Promise<void>
}

const PRESETS = [
  '40 people stranded near Chaderghat shelter, need water and medicine',
  '80 residents at Tolichowki camp need food kits and blankets urgently',
  '125 medicine packs and 60 water cases needed at Osmania General Hospital',
]

export function OrderComposer({ busy, onSubmitText }: Props) {
  const [text, setText] = useState('')

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault()
    const trimmed = text.trim()
    if (!trimmed) return
    await onSubmitText(trimmed)
    setText('')
  }

  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/90 p-3">
      <form onSubmit={handleSubmit} className="flex flex-col gap-2 sm:flex-row">
        <input
          type="text"
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder='Submit emergency request (e.g. "40 people stranded near a shelter, need water and medicine")'
          className="flex-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white placeholder-slate-500 focus:border-cyan-500 focus:outline-none"
        />
        <button
          type="submit"
          disabled={busy || !text.trim()}
          className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-cyan-500 px-4 py-2 text-xs font-bold text-slate-950 hover:bg-cyan-400 disabled:cursor-not-allowed disabled:opacity-50"
        >
          <Send className="h-3.5 w-3.5" /> Dispatch Agents
        </button>
      </form>
      <div className="mt-2 flex flex-wrap items-center gap-1.5">
        <span className="text-[10px] font-semibold uppercase tracking-wider text-slate-500">Demo Prompts:</span>
        {PRESETS.map((p) => (
          <button
            key={p}
            type="button"
            onClick={() => setText(p)}
            className="rounded-md border border-slate-800 bg-slate-950 px-2 py-0.5 text-[11px] text-slate-300 hover:border-cyan-500/50 hover:text-cyan-200"
          >
            {p.length > 48 ? `${p.slice(0, 48)}…` : p}
          </button>
        ))}
      </div>
    </div>
  )
}
