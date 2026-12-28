const LABEL = {
  microphone: 'Microphone',
  connection: 'Connection',
  deepgram: 'Speech recognition (Deepgram)',
  groq: 'Language model (Groq)',
  cartesia: 'Voice (Cartesia)',
  server: 'Server',
}

export default function ErrorBanners({ errors, onDismiss }) {
  if (!errors.length) return null
  return (
    <div className="mb-4 space-y-2">
      {errors.map((e) => (
        <div key={e.id} role="alert" className="flex items-start justify-between gap-4 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
          <p>
            <span className="font-semibold">{LABEL[e.source] ?? 'Error'}:</span> {e.message}
          </p>
          <button onClick={() => onDismiss(e.id)} className="shrink-0 text-red-500 hover:text-red-700" aria-label="Dismiss error">
            ✕
          </button>
        </div>
      ))}
    </div>
  )
}
