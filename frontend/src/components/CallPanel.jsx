import { useState } from 'react'
import { useCall } from '../lib/useCall'
import ErrorBanners from './ErrorBanners'
import HandoffCard from './HandoffCard'
import StatusBadge from './StatusBadge'
import TestHelper from './TestHelper'
import ToolsFeed from './ToolsFeed'
import Transcript from './Transcript'

const LANGUAGES = [
  { id: 'auto', label: 'Auto (match caller)' },
  { id: 'en', label: 'English' },
  { id: 'hi', label: 'Hindi' },
  { id: 'hinglish', label: 'Hinglish' },
]

// Cartesia Sonic voices; each speaks English, Hindi and Hinglish.
const VOICES = [
  { id: 'b3610b4c-0fd6-4912-89d1-ace6cb6054dd', label: 'Shailika (female)' },
  { id: '92da9281-7cf3-4c61-be0f-face03a3312f', label: 'Preeti (female)' },
  { id: '97303aad-1a66-4edf-870a-58e6ba545005', label: 'Amrit (male)' },
  { id: 'adf97b9d-905c-41de-9fe9-afb387116d06', label: 'Vikas (male)' },
]

export default function CallPanel() {
  const { status, messages, errors, dismissError, tools, handoff, ordersVersion, start, end } = useCall()
  const [voiceId, setVoiceId] = useState(VOICES[0].id)
  const [speed, setSpeed] = useState(1.0)
  const [language, setLanguage] = useState('auto')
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
            <button onClick={() => start({ voiceId, speed, language })} className="rounded-full bg-emerald-600 px-5 py-2.5 text-sm font-semibold text-white shadow-sm hover:bg-emerald-700">
              Start Call
            </button>
          )}
          <StatusBadge status={status} />
        </div>
        <div className="flex flex-wrap items-center gap-4 text-sm">
          <label className="flex items-center gap-2">
            <span className="text-slate-500">Voice</span>
            <select value={voiceId} onChange={(e) => setVoiceId(e.target.value)} disabled={inCall} className="rounded-md border border-slate-300 bg-white px-2 py-1 disabled:opacity-50">
              {VOICES.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
            </select>
          </label>
          <label className="flex items-center gap-2">
            <span className="text-slate-500">Language</span>
            <select value={language} onChange={(e) => setLanguage(e.target.value)} disabled={inCall} className="rounded-md border border-slate-300 bg-white px-2 py-1 disabled:opacity-50">
              {LANGUAGES.map((l) => <option key={l.id} value={l.id}>{l.label}</option>)}
            </select>
          </label>
          <label className="flex items-center gap-2">
            <span className="text-slate-500">Speed</span>
            <input type="range" min="0.7" max="1.3" step="0.1" value={speed} onChange={(e) => setSpeed(Number(e.target.value))} disabled={inCall} className="accent-rose-600" />
            <span className="w-8 tabular-nums">{speed.toFixed(1)}×</span>
          </label>
        </div>
      </div>
      <div className="grid gap-4 lg:grid-cols-[1fr_20rem]">
        <div>
          <Transcript messages={messages} />
          <p className="mt-2 text-xs text-slate-400">Tip: use headphones so Aria doesn't hear herself through your speakers.</p>
        </div>
        <div className="space-y-4">
          <HandoffCard handoff={handoff} />
          <ToolsFeed tools={tools} />
        </div>
      </div>
      <TestHelper ordersVersion={ordersVersion} />
    </section>
  )
}
