import { label } from '../lib/format'

const COLORS = {
  RESOLVED: 'bg-emerald-100 text-emerald-800',
  ESCALATED: 'bg-violet-100 text-violet-800',
  UNRESOLVED: 'bg-amber-100 text-amber-800',
  POSITIVE: 'bg-emerald-50 text-emerald-700',
  NEUTRAL: 'bg-slate-100 text-slate-700',
  NEGATIVE: 'bg-red-50 text-red-700',
}

export function Badge({ children, tone }) {
  return <span className={`inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium ${COLORS[tone] ?? 'bg-slate-100 text-slate-700'}`}>{children}</span>
}

export default function RecordBadges({ record }) {
  return (
    <div className="flex flex-wrap gap-1.5">
      <Badge>{label(record.customer_intent)}</Badge>
      <Badge tone={record.resolution_status}>{label(record.resolution_status)}</Badge>
      <Badge>{record.language}</Badge>
      <Badge tone={record.customer_sentiment}>{label(record.customer_sentiment)} sentiment</Badge>
      <Badge tone={record.customer_verified ? 'RESOLVED' : undefined}>{record.customer_verified ? 'Verified' : 'Not verified'}</Badge>
      {record.handed_off_to_human && <Badge tone="ESCALATED">Handed off</Badge>}
      {record.order_id && <Badge>{record.order_id}</Badge>}
    </div>
  )
}
