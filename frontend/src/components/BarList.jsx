import { useState } from 'react'

// Horizontal bar breakdown: thin marks anchored at the left baseline, 4px rounded data-end,
// direct value labels, and a per-bar hover/focus tooltip. Colors come from CSS variables
// (see index.css) so a single series uses one hue and a polarity uses the diverging pair.
export default function BarList({ items, total, title, colorFor = () => 'var(--series-1)', emptyText = 'No data yet.' }) {
  const [hover, setHover] = useState(null)
  const max = Math.max(1, ...items.map((i) => i.count))
  if (!items.length || total === 0) return <p className="text-sm text-slate-400">{emptyText}</p>

  return (
    <ul className="space-y-2.5" aria-label={title}>
      {items.map((item) => {
        const pct = total ? Math.round((100 * item.count) / total) : 0
        const tip = `${item.label}: ${item.count} ${item.count === 1 ? 'call' : 'calls'} (${pct}%)`
        return (
          <li
            key={item.key}
            className="relative grid grid-cols-[minmax(6rem,9rem)_1fr_auto] items-center gap-3 text-sm"
            onMouseEnter={() => setHover(item.key)}
            onMouseLeave={() => setHover(null)}
            onFocus={() => setHover(item.key)}
            onBlur={() => setHover(null)}
            tabIndex={0}
            aria-label={tip}
          >
            <span className="truncate text-slate-600">{item.label}</span>
            <span className="relative block h-3 py-1.5" aria-hidden="true">
              {/* hit target is the full row; the mark itself stays thin */}
              <span
                className="absolute left-0 top-1/2 block h-2.5 -translate-y-1/2 rounded-r-[4px]"
                style={{ width: item.count ? `max(${(100 * item.count) / max}%, 4px)` : 0, background: colorFor(item) }}
              />
            </span>
            <span className="w-14 text-right tabular-nums text-slate-800">
              {item.count} <span className="text-xs text-slate-400">{pct}%</span>
            </span>
            {hover === item.key && (
              <span role="tooltip" className="pointer-events-none absolute -top-7 left-1/3 z-10 whitespace-nowrap rounded-md bg-slate-900 px-2 py-1 text-xs text-white shadow">
                {tip}
              </span>
            )}
          </li>
        )
      })}
    </ul>
  )
}
