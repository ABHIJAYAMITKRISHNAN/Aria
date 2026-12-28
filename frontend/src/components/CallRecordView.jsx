import { useState } from 'react'
import { label } from '../lib/format'
import RecordBadges from './RecordBadges'

const fmtTime = (iso) => new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })
const fmtDate = (iso) => new Date(iso).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' })
const fmtMs = (ms) => (ms == null ? '—' : ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(2)} s`)

export default function CallRecordView({ call }) {
  const [copied, setCopied] = useState(false)
  const { record } = call
  const json = JSON.stringify(record, null, 2)
  const copy = () =>
    navigator.clipboard?.writeText(json).then(() => {
      setCopied(true)
      setTimeout(() => setCopied(false), 1500)
    })

  return (
    <article className="space-y-4 rounded-xl border border-slate-200 bg-white p-4" aria-label={`Call record ${call.call_id}`}>
      <header className="space-y-2">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 className="font-mono text-base font-semibold">{call.call_id}</h2>
          <span className="text-xs text-slate-500">
            {fmtDate(call.started_at)} · {Math.round(call.duration_s)} s · ended by {call.end_reason} · avg reply {fmtMs(call.avg_response_ms)}
          </span>
        </div>
        <RecordBadges record={record} />
        <p className="text-sm text-slate-700">{record.call_summary}</p>
        {call.extraction !== 'llm' && (
          <p className="text-[11px] text-amber-700">
            {call.extraction === 'no_speech' ? 'No customer speech: record built without the LLM.' : 'LLM unavailable: intent, language, sentiment and summary use code fallbacks.'}
          </p>
        )}
      </header>

      <section>
        <h3 className="mb-1.5 text-xs font-medium uppercase tracking-wide text-slate-500">Tools Aria used</h3>
        {call.tool_calls.length === 0 ? (
          <p className="text-sm text-slate-400">No tools were used.</p>
        ) : (
          <ul className="space-y-1">
            {call.tool_calls.map((t, i) => (
              <li key={i} className="flex flex-wrap items-center gap-2 text-sm">
                <span className="font-mono text-[11px] text-slate-400">{fmtTime(t.ts)}</span>
                <span className="font-medium">{t.name}</span>
                <span className={`rounded-full px-1.5 text-[11px] ${t.result?.ok ? 'bg-emerald-100 text-emerald-700' : 'bg-amber-100 text-amber-800'}`}>
                  {t.result?.ok ? 'ok' : label(t.result?.error)}
                </span>
                <span className="font-mono text-[11px] text-slate-500">{Object.entries(t.args || {}).map(([k, v]) => `${k}=${JSON.stringify(v)}`).join(' ')}</span>
              </li>
            ))}
          </ul>
        )}
        {call.handoff && (
          <p className="mt-2 rounded-md bg-violet-50 px-3 py-2 text-sm text-violet-900">
            Handoff: {call.handoff.reason}. {call.handoff.summary}
          </p>
        )}
      </section>

      <section>
        <h3 className="mb-1.5 text-xs font-medium uppercase tracking-wide text-slate-500">Transcript</h3>
        <ol className="max-h-72 space-y-1.5 overflow-y-auto rounded-lg bg-slate-50 p-3 text-sm">
          {call.transcript.length === 0 && <li className="text-slate-400">No speech in this call.</li>}
          {call.transcript.map((t, i) => (
            <li key={i} className="grid grid-cols-[4.5rem_3.5rem_1fr] gap-2">
              <span className="font-mono text-[11px] leading-5 text-slate-400">{fmtTime(t.ts)}</span>
              <span className={`text-xs font-medium leading-5 ${t.role === 'user' ? 'text-slate-800' : 'text-rose-700'}`}>{t.role === 'user' ? 'Customer' : 'Aria'}</span>
              <span>
                {t.text}
                {t.response_time_ms != null && <span className="ml-2 text-[11px] text-rose-600">⏱ {fmtMs(t.response_time_ms)}</span>}
                {t.interrupted && <span className="ml-2 text-[11px] italic text-slate-400">interrupted</span>}
              </span>
            </li>
          ))}
        </ol>
      </section>

      <section>
        <div className="mb-1.5 flex items-center justify-between">
          <h3 className="text-xs font-medium uppercase tracking-wide text-slate-500">Structured record (JSON)</h3>
          <button type="button" onClick={copy} className="text-xs text-slate-500 hover:text-slate-800">{copied ? 'Copied ✓' : 'Copy'}</button>
        </div>
        <pre className="max-h-80 overflow-auto rounded-lg bg-slate-900 p-3 text-xs leading-relaxed text-slate-100">{json}</pre>
      </section>
    </article>
  )
}
