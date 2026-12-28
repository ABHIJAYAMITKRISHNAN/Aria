import CallPanel from './components/CallPanel'
import OrdersPanel from './components/OrdersPanel'

export default function App() {
  return (
    <main className="min-h-screen bg-rose-50/40 px-4 py-6 text-slate-800 sm:px-6">
      <div className="mx-auto max-w-5xl">
        <header className="mb-6">
          <h1 className="text-2xl font-semibold">Aria</h1>
          <p className="text-sm text-slate-500">Aura Skincare AI Voice Support Agent</p>
        </header>
        <CallPanel />
        <OrdersPanel />
      </div>
    </main>
  )
}
