import { useEffect, useRef } from 'react'

const time = (d) => d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })
const fmtLatency = (ms) => (ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(2)} s`)

export default function Transcript({ messages }) {
  const end = useRef(null)
  // Braces matter: newer browsers return a Promise from scrollIntoView, and React would
  // treat an implicitly returned value as a cleanup function and crash.
  useEffect(() => {
    end.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
  }, [messages])

  return (
    <div className="h-96 overflow-y-auto rounded-xl border border-slate-200 bg-white p-4">
      {messages.length === 0 ? (
        <p className="mt-32 text-center text-sm text-slate-400">The live transcript will appear here.</p>
      ) : (
        <ul className="space-y-3">
          {messages.map((m) =>
            m.role === 'system' ? (
              <li key={m.id} className="text-center text-xs text-slate-400">{m.text}</li>
            ) : (
              <li key={m.id} className={`flex ${m.role === 'user' ? 'justify-end' : 'justify-start'}`}>
                <div className={`max-w-[80%] rounded-2xl px-4 py-2 ${m.role === 'user' ? 'bg-slate-800 text-white' : 'bg-rose-50 text-slate-800'} ${m.role === 'user' && !m.final ? 'opacity-60' : ''}`}>
                  <p className="text-sm leading-relaxed">{m.text}</p>
                  <p className={`mt-1 flex gap-2 text-[11px] ${m.role === 'user' ? 'text-slate-300' : 'text-slate-400'}`}>
                    <span>{m.role === 'user' ? 'You' : 'Aria'} · {time(m.ts)}</span>
                    {m.responseTimeMs != null && <span className="font-medium text-rose-600">⏱ {fmtLatency(m.responseTimeMs)}</span>}
                    {m.interrupted && <span className="italic">interrupted</span>}
                  </p>
                </div>
              </li>
            ),
          )}
        </ul>
      )}
      <div ref={end} />
    </div>
  )
}
