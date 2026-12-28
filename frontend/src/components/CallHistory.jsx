import { useCallback, useEffect, useState } from 'react'
import CallRecordView from './CallRecordView'
import { label } from '../lib/format'
import { Badge } from './RecordBadges'
import { apiUrl } from '../lib/api'

const fmtDate = (iso) => new Date(iso).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' })

export default function CallHistory({ version }) {
  const [calls, setCalls] = useState(null)
  const [error, setError] = useState(null)
  const [selected, setSelected] = useState(null) // full call
  const [loadingId, setLoadingId] = useState(null)

  const loadList = useCallback(
    () =>
      fetch(apiUrl('/api/calls'))
        .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
        .then((d) => { setCalls(d); setError(null) })
        .catch(() => setError('Could not load call history. Is the backend running?')),
    [],
  )
  useEffect(() => { loadList() }, [loadList, version])

  const open = (id) => {
    setLoadingId(id)
    fetch(apiUrl(`/api/calls/${id}`))
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
      .then(setSelected)
      .catch(() => setError(`Could not load ${id}.`))
      .finally(() => setLoadingId(null))
  }

  return (
    <div className="grid gap-4 lg:grid-cols-[22rem_1fr]">
      <section className="rounded-xl border border-slate-200 bg-white">
        <div className="flex items-center justify-between border-b border-slate-100 px-4 py-3">
          <h2 className="text-sm font-semibold text-slate-700">Call History</h2>
          <button type="button" onClick={loadList} className="text-xs text-slate-500 hover:text-slate-800">Refresh</button>
        </div>
        {error && <p className="m-3 rounded bg-red-50 p-2 text-sm text-red-700">{error}</p>}
        {calls === null && !error && <p className="p-4 text-sm text-slate-400">Loading…</p>}
        {calls?.length === 0 && <p className="p-4 text-sm text-slate-400">No calls yet. Finished calls appear here.</p>}
        <ul className="max-h-[36rem] divide-y divide-slate-100 overflow-y-auto">
          {calls?.map((c) => (
            <li key={c.call_id}>
              <button
                type="button"
                onClick={() => open(c.call_id)}
                className={`w-full px-4 py-3 text-left hover:bg-slate-50 ${selected?.call_id === c.call_id ? 'bg-rose-50' : ''}`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono text-sm font-semibold">{c.call_id}</span>
                  <span className="text-[11px] text-slate-400">{loadingId === c.call_id ? 'Loading…' : fmtDate(c.started_at)}</span>
                </div>
                <div className="mt-1.5 flex flex-wrap gap-1">
                  <Badge>{label(c.customer_intent)}</Badge>
                  <Badge tone={c.resolution_status}>{label(c.resolution_status)}</Badge>
                  <Badge>{c.language}</Badge>
                </div>
              </button>
            </li>
          ))}
        </ul>
      </section>
      <div className="min-w-0">
        {selected ? (
          <CallRecordView call={selected} />
        ) : (
          <div className="rounded-xl border border-dashed border-slate-300 p-10 text-center text-sm text-slate-400">
            Select a call to see its structured record and full transcript.
          </div>
        )}
      </div>
    </div>
  )
}
