import { useCallback, useEffect, useState } from 'react'
import { label } from '../lib/format'
import BarList from './BarList'
import CallRecordView from './CallRecordView'
import { Badge } from './RecordBadges'
import { apiUrl } from '../lib/api'

const POLL_MS = 30000 // also pick up calls finished in other tabs
const SENTIMENT_COLOR = { POSITIVE: 'var(--diverging-pos)', NEUTRAL: 'var(--diverging-mid)', NEGATIVE: 'var(--diverging-neg)' }
const fmtDate = (iso) => new Date(iso).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' })

function Kpi({ title, value, unit, hint }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4">
      <p className="text-xs font-medium uppercase tracking-wide text-slate-500">{title}</p>
      <p className="mt-2 text-3xl font-semibold tabular-nums text-slate-900">
        {value}
        {unit && <span className="ml-1 text-base font-normal text-slate-500">{unit}</span>}
      </p>
      {hint && <p className="mt-1 text-xs text-slate-400">{hint}</p>}
    </div>
  )
}

function Card({ title, children, aside }) {
  return (
    <section className="rounded-xl border border-slate-200 bg-white p-4">
      <div className="mb-4 flex items-center justify-between gap-2">
        <h2 className="text-sm font-semibold text-slate-700">{title}</h2>
        {aside}
      </div>
      {children}
    </section>
  )
}

function RecordModal({ callId, onClose }) {
  const [call, setCall] = useState(null)
  const [error, setError] = useState(null)
  useEffect(() => {
    let live = true
    fetch(apiUrl(`/api/calls/${callId}`))
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
      .then((c) => live && setCall(c))
      .catch((e) => live && setError(`Could not load ${callId}: ${e.message}`))
    const onKey = (e) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => { live = false; window.removeEventListener('keydown', onKey) }
  }, [callId, onClose])

  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-slate-900/40 px-4 py-8" onClick={onClose} role="dialog" aria-modal="true" aria-label={`Call ${callId}`}>
      <div className="w-full max-w-3xl" onClick={(e) => e.stopPropagation()}>
        <div className="mb-2 flex justify-end">
          <button type="button" onClick={onClose} className="rounded-md bg-white px-3 py-1 text-sm shadow hover:bg-slate-50">Close ✕</button>
        </div>
        {error && <p className="rounded-xl bg-white p-4 text-sm text-red-700">{error}</p>}
        {!call && !error && <p className="rounded-xl bg-white p-4 text-sm text-slate-500">Loading {callId}…</p>}
        {call && <CallRecordView call={call} />}
      </div>
    </div>
  )
}

export default function ManagerDashboard({ version, active }) {
  const [data, setData] = useState(null)
  const [error, setError] = useState(null)
  const [openId, setOpenId] = useState(null)
  const [updatedAt, setUpdatedAt] = useState(null)

  const load = useCallback(
    () =>
      fetch(apiUrl('/api/analytics'))
        .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
        .then((d) => { setData(d); setError(null); setUpdatedAt(new Date()) })
        .catch(() => setError('Could not load analytics. Is the backend running?')),
    [],
  )

  // Refresh when a call finishes (version bump) or the tab is shown, and poll while visible.
  useEffect(() => { if (active) load() }, [load, version, active])
  useEffect(() => {
    if (!active) return
    const t = setInterval(() => document.visibilityState === 'visible' && load(), POLL_MS)
    return () => clearInterval(t)
  }, [active, load])

  const closeModal = useCallback(() => setOpenId(null), [])

  if (error && !data) return <p className="rounded-xl bg-red-50 p-4 text-sm text-red-700">{error}</p>
  if (!data) return <p className="rounded-xl border border-slate-200 bg-white p-4 text-sm text-slate-500">Loading dashboard…</p>

  const total = data.total_calls
  const header = (
    <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
      <h2 className="text-lg font-semibold">Manager Dashboard</h2>
      <span className="text-xs text-slate-400">
        {updatedAt && `Updated ${updatedAt.toLocaleTimeString()}`} ·{' '}
        <button type="button" onClick={load} className="underline-offset-2 hover:text-slate-700 hover:underline">Refresh</button>
      </span>
    </div>
  )

  if (total === 0) {
    return (
      <div>
        {header}
        <div className="rounded-xl border border-dashed border-slate-300 bg-white p-10 text-center">
          <p className="text-sm font-medium text-slate-700">No calls yet</p>
          <p className="mt-1 text-sm text-slate-500">Metrics and the follow-up queue will appear here as soon as the first call finishes.</p>
        </div>
      </div>
    )
  }

  const reasons = data.top_reasons.map((r) => ({ key: r.intent, label: label(r.intent), count: r.count }))
  const languages = data.language_breakdown.map((l) => ({ key: l.language, label: l.language, count: l.count }))
  const sentiments = data.sentiment_breakdown.map((s) => ({ key: s.sentiment, label: label(s.sentiment), count: s.count }))

  return (
    <div className="dashboard space-y-4">
      {header}
      {error && <p className="rounded bg-amber-50 p-2 text-xs text-amber-800">{error} Showing the last loaded data.</p>}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Kpi title="Total Calls Handled" value={total} />
        <Kpi title="Resolution Rate" value={data.resolution_rate} unit="%" hint="Resolved during the call" />
        <Kpi title="Human Handoff Rate" value={data.handoff_rate} unit="%" hint="Transferred to an agent" />
        <Kpi
          title="Avg Response Latency"
          value={data.avg_response_time_ms ?? '—'}
          unit={data.avg_response_time_ms != null ? 'ms' : ''}
          hint={`Speech end to first audio · ${data.measured_replies} replies`}
        />
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        <div className="lg:col-span-1">
          <Card title="Top Call Reasons">
            <BarList title="Top call reasons" items={reasons} total={total} />
          </Card>
        </div>
        <Card title="Language">
          <BarList title="Language breakdown" items={languages} total={total} />
        </Card>
        <Card title="Customer Sentiment">
          <BarList title="Sentiment breakdown" items={sentiments} total={total} colorFor={(i) => SENTIMENT_COLOR[i.key]} />
        </Card>
      </div>

      <Card title="Calls Needing Follow-Up" aside={<span className="text-xs text-slate-500">{data.follow_up_calls.length} open</span>}>
        {data.follow_up_calls.length === 0 ? (
          <p className="text-sm text-slate-400">Nothing to follow up. Every call was resolved without a handoff.</p>
        ) : (
          <ul className="divide-y divide-slate-100">
            {data.follow_up_calls.map((c) => (
              <li key={c.call_id} className="flex flex-col gap-2 py-3 sm:flex-row sm:items-start sm:justify-between">
                <div className="min-w-0 space-y-1">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="font-mono text-sm font-semibold">{c.call_id}</span>
                    <Badge tone={c.resolution_status}>{label(c.resolution_status)}</Badge>
                    {c.handed_off_to_human && <Badge tone="ESCALATED">Handed off</Badge>}
                    <Badge>{label(c.customer_intent)}</Badge>
                    {c.order_id && <Badge>{c.order_id}</Badge>}
                    <Badge tone={c.customer_sentiment}>{label(c.customer_sentiment)}</Badge>
                    <span className="text-[11px] text-slate-400">{fmtDate(c.created_at)}</span>
                  </div>
                  <p className="text-sm text-slate-600">{c.call_summary}</p>
                </div>
                <button
                  type="button"
                  onClick={() => setOpenId(c.call_id)}
                  className="shrink-0 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm hover:bg-slate-50"
                >
                  Open record
                </button>
              </li>
            ))}
          </ul>
        )}
      </Card>
      {openId && <RecordModal callId={openId} onClose={closeModal} />}
    </div>
  )
}
