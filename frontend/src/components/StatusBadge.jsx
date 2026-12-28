const STYLES = {
  Idle: 'bg-slate-100 text-slate-600 ring-slate-200',
  Connecting: 'bg-amber-50 text-amber-700 ring-amber-200',
  Listening: 'bg-emerald-50 text-emerald-700 ring-emerald-200',
  Thinking: 'bg-sky-50 text-sky-700 ring-sky-200',
  Speaking: 'bg-rose-50 text-rose-700 ring-rose-200',
}
const DOT = {
  Idle: 'bg-slate-400',
  Connecting: 'bg-amber-500 animate-pulse',
  Listening: 'bg-emerald-500 animate-pulse',
  Thinking: 'bg-sky-500 animate-pulse',
  Speaking: 'bg-rose-500 animate-pulse',
}

export default function StatusBadge({ status }) {
  return (
    <span
      role="status"
      aria-live="polite"
      className={`inline-flex items-center gap-2 rounded-full px-3 py-1 text-sm font-medium ring-1 ${STYLES[status] ?? STYLES.Idle}`}
    >
      <span className={`h-2 w-2 rounded-full ${DOT[status] ?? DOT.Idle}`} />
      {status}
    </span>
  )
}
