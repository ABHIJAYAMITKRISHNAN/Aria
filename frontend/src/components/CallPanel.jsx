import { useState } from 'react'
import { useCall } from '../lib/useCall'
import ErrorBanners from './ErrorBanners'
import StatusBadge from './StatusBadge'
import Transcript from './Transcript'

const SPEAKERS = [
  { id: 'simran_enhi_customer', label: 'Simran — English + Hindi' },
  { id: 'ishita_enhi_customer', label: 'Ishita — English + Hindi' },
  { id: 'simran_en_customer', label: 'Simran — English' },
  { id: 'aparna_hi_customer', label: 'Aparna — Hindi' },
  { id: 'sunny_enhi_customer', label: 'Sunny — English + Hindi (male)' },
]

export default function CallPanel() {
  const { status, messages, errors, dismissError, start, end } = useCall()
  const [speaker, setSpeaker] = useState(SPEAKERS[0].id)
  const [pace, setPace] = useState(1.0)
  const inCall = status !== 'Idle'

  return (
    <section>
      <ErrorBanners errors={errors} onDismiss={dismissError} />
      <div className="mb-4 flex flex-wrap items-center justify-between gap-4 rounded-xl border border-slate-200 bg-white p-4">
        <div className="flex items-center gap-3">
          {inCall ? (
            <button onClick={end} className="rounded-full bg-red-600 px-5 py-2.5 text-sm font-semibold text-white shadow-sm hover:bg-red-700">
              End Call
            </button>
          ) : (
            <button onClick={() => start({ speaker, pace })} className="rounded-full bg-emerald-600 px-5 py-2.5 text-sm font-semibold text-white shadow-sm hover:bg-emerald-700">
              Start Call
            </button>
          )}
          <StatusBadge status={status} />
        </div>
        <div className="flex flex-wrap items-center gap-4 text-sm">
          <label className="flex items-center gap-2">
            <span className="text-slate-500">Voice</span>
            <select value={speaker} onChange={(e) => setSpeaker(e.target.value)} disabled={inCall} className="rounded-md border border-slate-300 bg-white px-2 py-1 disabled:opacity-50">
              {SPEAKERS.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
            </select>
          </label>
          <label className="flex items-center gap-2">
            <span className="text-slate-500">Speed</span>
            <input type="range" min="0.5" max="2" step="0.1" value={pace} onChange={(e) => setPace(Number(e.target.value))} disabled={inCall} className="accent-rose-600" />
            <span className="w-8 tabular-nums">{pace.toFixed(1)}×</span>
          </label>
        </div>
      </div>
      <Transcript messages={messages} />
      <p className="mt-2 text-xs text-slate-400">Tip: use headphones so Aria doesn't hear herself through your speakers.</p>
    </section>
  )
}
