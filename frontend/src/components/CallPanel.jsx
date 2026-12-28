import { useEffect, useRef, useState } from 'react'
import { useCall } from '../lib/useCall'
import { useVoiceSettings } from '../lib/useVoiceSettings'
import { toWire } from '../lib/voiceSettings'
import CallHistory from './CallHistory'
import CallRecordView from './CallRecordView'
import ErrorBanners from './ErrorBanners'
import ManagerDashboard from './ManagerDashboard'
import HandoffCard from './HandoffCard'
import StatusBadge from './StatusBadge'
import TestHelper from './TestHelper'
import ToolsFeed from './ToolsFeed'
import Transcript from './Transcript'
import VoiceControlPanel from './VoiceControlPanel'

const LIVE = new Set(['Listening', 'Thinking', 'Speaking'])

export default function CallPanel() {
  const {
    status, messages, errors, dismissError, tools, handoff, ordersVersion, applied,
    record, recordState, historyVersion, start, end, updateSettings,
  } = useCall()
  const TABS = ['live', 'history', 'dashboard']
  const [tab, setTabState] = useState(() => (TABS.includes(location.hash.slice(1)) ? location.hash.slice(1) : 'live'))
  const setTab = (t) => {
    setTabState(t)
    history.replaceState(null, '', t === 'live' ? location.pathname : `#${t}`) // deep link to a tab
  }
  const { settings, update, reset } = useVoiceSettings()
  const inCall = status !== 'Idle'
  const live = LIVE.has(status)
  const lastSent = useRef(null)

  const startCall = () => {
    const wire = toWire(settings)
    lastSent.current = JSON.stringify(wire)
    start(wire)
  }

  // Push panel changes to the live session (debounced so typing/sliding doesn't spam).
  useEffect(() => {
    if (!live) return
    const wire = JSON.stringify(toWire(settings))
    if (wire === lastSent.current) return
    const t = setTimeout(() => {
      if (updateSettings(JSON.parse(wire))) lastSent.current = wire
    }, 400)
    return () => clearTimeout(t)
  }, [settings, live, updateSettings])

  return (
    <section>
      <ErrorBanners errors={errors} onDismiss={dismissError} />
      <nav className="mb-4 flex gap-1 rounded-lg bg-slate-100 p-1 text-sm sm:w-fit" role="tablist">
        {[['live', 'Live Call'], ['history', 'Call History'], ['dashboard', 'Manager Dashboard']].map(([id, text]) => (
          <button
            key={id}
            role="tab"
            aria-selected={tab === id}
            onClick={() => setTab(id)}
            className={`flex-1 rounded-md px-4 py-1.5 sm:flex-none ${tab === id ? 'bg-white font-medium shadow-sm' : 'text-slate-600 hover:text-slate-900'}`}
          >
            {text}
          </button>
        ))}
      </nav>
      {tab === 'history' && <CallHistory version={historyVersion} />}
      {tab === 'dashboard' && <ManagerDashboard version={historyVersion} active />}
      <div className={`grid gap-4 lg:grid-cols-[1fr_21rem] ${tab === 'live' ? '' : 'hidden'}`}>
        <div className="min-w-0 space-y-4">
          <div className="flex flex-wrap items-center gap-3 rounded-xl border border-slate-200 bg-white p-4">
            {inCall ? (
              <button onClick={end} className="rounded-full bg-red-600 px-5 py-2.5 text-sm font-semibold text-white shadow-sm hover:bg-red-700">
                End Call
              </button>
            ) : (
              <button onClick={startCall} className="rounded-full bg-emerald-600 px-5 py-2.5 text-sm font-semibold text-white shadow-sm hover:bg-emerald-700">
                Start Call
              </button>
            )}
            <StatusBadge status={status} />
          </div>
          {!inCall && recordState === 'pending' && (
            <p className="rounded-xl border border-slate-200 bg-white p-4 text-sm text-slate-500" role="status">Saving call record…</p>
          )}
          {!inCall && recordState === 'missing' && (
            <p className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-800" role="status">
              The call record didn't arrive. It may still appear in Call History.
            </p>
          )}
          {!inCall && record && <CallRecordView call={record} />}
          <div>
            <Transcript messages={messages} />
            <p className="mt-2 text-xs text-slate-400">Tip: use headphones so Aria doesn't hear herself through your speakers.</p>
          </div>
          <HandoffCard handoff={handoff} />
          <ToolsFeed tools={tools} />
        </div>
        <div>
          <VoiceControlPanel settings={settings} update={update} reset={reset} inCall={live} applied={applied} />
        </div>
      </div>
      {tab === 'live' && <TestHelper ordersVersion={ordersVersion} />}
    </section>
  )
}
