import { useCallback, useEffect, useState } from 'react'
import { apiUrl } from '../lib/api'

export default function TestHelper({ ordersVersion }) {
  const [orders, setOrders] = useState([])
  const [error, setError] = useState(null)
  const [loading, setLoading] = useState(true)
  const [resetting, setResetting] = useState(false)

  const load = useCallback(
    () =>
      fetch(apiUrl('/api/orders'))
        .then((r) => (r.ok ? r.json() : Promise.reject()))
        .then((d) => { setOrders(d); setError(null) })
        .catch(() => setError('Backend not reachable. Is it running?'))
        .finally(() => setLoading(false)),
    [],
  )

  const reset = () => {
    setResetting(true)
    fetch(apiUrl('/api/orders/reset'), { method: 'POST' })
      .then((r) => (r.ok ? r.json() : Promise.reject()))
      .then((d) => { setOrders(d.orders); setError(null) })
      .catch(() => setError('Reset failed. Is the backend running?'))
      .finally(() => setResetting(false))
  }

  useEffect(() => { load() }, [load, ordersVersion])

  return (
    <details className="group mt-8 rounded-xl border border-slate-200 bg-white" open>
      <summary className="flex cursor-pointer list-none items-center justify-between gap-4 px-4 py-3">
        <span className="text-sm font-semibold text-slate-700">
          Test Helper <span className="font-normal text-slate-400">· mock orders and phone digits for verification</span>
        </span>
        <span className="text-slate-400 transition group-open:rotate-180">▾</span>
      </summary>
      <div className="border-t border-slate-100 p-4">
        <div className="mb-3 flex items-center justify-between gap-4">
          <p className="text-xs text-slate-500">Say an Order ID and its phone last 4 to Aria. Cancellations update here live.</p>
          <button onClick={reset} disabled={resetting} className="shrink-0 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm hover:bg-slate-50 disabled:opacity-50">
            {resetting ? 'Resetting…' : 'Reset Demo Data'}
          </button>
        </div>
        {error && <p className="mb-3 rounded bg-red-50 p-3 text-sm text-red-700">{error}</p>}
        {loading && orders.length === 0 && !error && (
          <p className="mb-3 rounded bg-slate-50 p-3 text-sm text-slate-600" role="status">
            Loading demo orders… If the backend was asleep, the first wake-up can take about a minute.
          </p>
        )}
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="text-slate-500">
              <tr>
                {['Order', 'Customer', 'Phone last 4', 'Item', 'Amount', 'Status', 'Notes'].map((h) => (
                  <th key={h} className="px-3 py-2 font-medium">{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {orders.map((o) => (
                <tr key={o.order_id} className="border-t border-slate-100">
                  <td className="px-3 py-2 font-mono">{o.order_id}</td>
                  <td className="px-3 py-2">{o.customer_name}</td>
                  <td className="px-3 py-2 font-mono font-semibold">{o.phone_last4}</td>
                  <td className="px-3 py-2">{o.items}</td>
                  <td className="px-3 py-2 whitespace-nowrap">₹{o.amount.toLocaleString('en-IN')} <span className="text-slate-400">{o.payment_method}</span></td>
                  <td className="px-3 py-2">
                    <span className={`rounded-full px-2 py-0.5 text-xs ${o.status === 'Cancelled' ? 'bg-red-100 text-red-700' : 'bg-slate-100 text-slate-700'}`}>{o.status}</span>
                  </td>
                  <td className="px-3 py-2 text-slate-500">{o.notes}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </details>
  )
}
