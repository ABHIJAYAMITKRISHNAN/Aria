import { useEffect, useState } from 'react'

export default function App() {
  const [orders, setOrders] = useState([])
  const [error, setError] = useState(null)

  const load = () =>
    fetch('/api/orders')
      .then((r) => r.json())
      .then(setOrders)
      .catch(() => setError('Backend not reachable on :8000'))

  const reset = () =>
    fetch('/api/orders/reset', { method: 'POST' })
      .then((r) => r.json())
      .then((d) => setOrders(d.orders))

  useEffect(() => { load() }, [])

  return (
    <main className="min-h-screen bg-rose-50 p-6 text-slate-800">
      <div className="mx-auto max-w-5xl">
        <header className="mb-6 flex items-center justify-between">
          <div>
            <h1 className="text-2xl font-semibold">Aria</h1>
            <p className="text-sm text-slate-500">Aura Skincare AI Voice Support Agent</p>
          </div>
          <button onClick={reset} className="rounded-lg bg-rose-600 px-4 py-2 text-sm font-medium text-white hover:bg-rose-700">
            Reset orders
          </button>
        </header>
        {error && <p className="mb-4 rounded bg-red-100 p-3 text-red-700">{error}</p>}
        <div className="overflow-x-auto rounded-xl bg-white shadow-sm">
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
      </div>
    </main>
  )
}
