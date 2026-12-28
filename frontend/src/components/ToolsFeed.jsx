const LABEL = {
  get_order_details: 'Order lookup',
  cancel_order: 'Cancel order',
  transfer_to_human: 'Transfer to human',
}
const time = (d) => d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })

function describe(t) {
  const r = t.result || {}
  if (r.ok && t.name === 'get_order_details') return `${r.order.order_id} · ${r.order.status}`
  if (r.ok && t.name === 'cancel_order') return `${r.order_id} cancelled`
  if (r.ok && t.name === 'transfer_to_human') return 'Transfer arranged'
  return r.message || r.error
}

export default function ToolsFeed({ tools }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4">
      <h2 className="mb-3 text-sm font-semibold text-slate-700">Tools Used</h2>
      {tools.length === 0 ? (
        <p className="text-sm text-slate-400">Tool calls will appear here during the call.</p>
      ) : (
        <ul className="max-h-72 space-y-2 overflow-y-auto">
          {tools.map((t) => (
            <li key={t.id} className="rounded-lg border border-slate-100 bg-slate-50 px-3 py-2 text-sm">
              <div className="flex items-center justify-between gap-2">
                <span className="font-medium">{LABEL[t.name] ?? t.name}</span>
                <span className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${t.result?.ok ? 'bg-emerald-100 text-emerald-700' : 'bg-amber-100 text-amber-800'}`}>
                  {t.result?.ok ? 'success' : (t.result?.error ?? 'error').replaceAll('_', ' ')}
                </span>
              </div>
              <p className="mt-1 text-slate-600">{describe(t)}</p>
              <p className="mt-1 font-mono text-[11px] text-slate-400">
                {time(t.ts)} · {Object.entries(t.args || {}).map(([k, v]) => `${k}=${JSON.stringify(v)}`).join(', ')}
              </p>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
