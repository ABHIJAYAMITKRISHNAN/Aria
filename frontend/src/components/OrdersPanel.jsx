import { useEffect, useState } from 'react'

export default function OrdersPanel() {
  const [orders, setOrders] = useState([])
  const [error, setError] = useState(null)

  const load = () =>
    fetch('/api/orders')
      .then((r) => (r.ok ? r.json() : Promise.reject()))
      .then((d) => { setOrders(d); setError(null) })
      .catch(() => setError('Backend not reachable on :8000'))

  const reset = () =>
    fetch('/api/orders/reset', { method: 'POST' })
      .then((r) => r.json())
      .then((d) => setOrders(d.orders))
      .catch(() => setError('Reset failed'))

  useEffect(() => { load() }, [])

  return (
    <section className="mt-8">
      <div className="mb-3 flex items-center justify-between">
        <h2 className="text-lg font-semibold">Orders</h2>
        <button onClick={reset} className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm hover:bg-slate-50">Reset orders</button>
      </div>
      {error && <p className="mb-3 rounded bg-red-50 p-3 text-sm text-red-700">{error}</p>}
      <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white">
        <table className="w-full text-left text-sm">
          <thead className="bg-slate-50 text-slate-500">
            <tr>
              {['Order', 'Customer', 'Item', 'Amount', 'Status', 'Tracking', 'Notes'].map((h) => (
                <th key={h} className="px-4 py-3 font-medium">{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {orders.map((o) => (
              <tr key={o.order_id} className="border-t border-slate-100">
                <td className="px-4 py-3 font-mono">{o.order_id}</td>
                <td className="px-4 py-3">{o.customer_name}</td>
                <td className="px-4 py-3">{o.items}</td>
                <td className="px-4 py-3">₹{o.amount.toLocaleString('en-IN')} <span className="text-slate-400">{o.payment_method}</span></td>
                <td className="px-4 py-3">{o.status}</td>
                <td className="px-4 py-3">{o.courier ? `${o.courier} ${o.tracking_id}` : '—'}</td>
                <td className="px-4 py-3 text-slate-500">{o.notes}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}
