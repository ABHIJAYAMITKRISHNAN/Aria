export default function HandoffCard({ handoff }) {
  if (!handoff) return null
  const rows = [
    ['Customer', handoff.customer_name],
    ['Order', handoff.order_id],
    ['Reason', handoff.reason],
    ['Summary', handoff.summary || '—'],
  ]
  return (
    <div role="status" className="rounded-xl border border-violet-200 bg-violet-50 p-4">
      <div className="mb-3 flex items-center gap-2">
        <span className="h-2 w-2 rounded-full bg-violet-500" />
        <h2 className="text-sm font-semibold text-violet-900">Human Handoff</h2>
        <span className="ml-auto text-[11px] text-violet-600">simulated · {handoff.ts.toLocaleTimeString()}</span>
      </div>
      <dl className="space-y-1.5 text-sm">
        {rows.map(([k, v]) => (
          <div key={k} className="grid grid-cols-[5.5rem_1fr] gap-2">
            <dt className="text-violet-600">{k}</dt>
            <dd className="text-violet-950">{v}</dd>
          </div>
        ))}
      </dl>
    </div>
  )
}
