// Backend locations. In development these are unset and requests go through the Vite
// proxy (/api and /ws on the same origin). In production set them at build time:
//   VITE_API_URL=https://aria-backend.onrender.com
//   VITE_WS_URL=wss://aria-backend.onrender.com
const trim = (s) => (s || '').trim().replace(/\/+$/, '')

const API_BASE = trim(import.meta.env.VITE_API_URL)
const WS_BASE = trim(import.meta.env.VITE_WS_URL) || (API_BASE ? API_BASE.replace(/^http/, 'ws') : '')

/** apiUrl('/api/orders') -> 'https://backend.example.com/api/orders' (or '/api/orders' locally) */
export const apiUrl = (path) => `${API_BASE}${path}`

/** wsUrl('/ws/call') -> 'wss://backend.example.com/ws/call' (or same-origin ws(s)://host/ws/call locally) */
export function wsUrl(path) {
  if (WS_BASE) return `${WS_BASE}${path}`
  const proto = location.protocol === 'https:' ? 'wss' : 'ws'
  return `${proto}://${location.host}${path}`
}
