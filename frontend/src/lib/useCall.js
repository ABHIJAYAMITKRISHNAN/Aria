import { useCallback, useEffect, useRef, useState } from 'react'
import { CallClient } from './callClient'

const now = () => new Date()

export function useCall() {
  const [status, setStatus] = useState('Idle')
  const [messages, setMessages] = useState([]) // {id, role, text, ts, final, responseTimeMs, interrupted}
  const [errors, setErrors] = useState([])
  const [tools, setTools] = useState([]) // {id, name, args, result, ts}
  const [handoff, setHandoff] = useState(null)
  const [ordersVersion, setOrdersVersion] = useState(0) // bumps when an order changes
  const [applied, setApplied] = useState(null) // last settings_applied ack with changes
  const [record, setRecord] = useState(null) // post-call structured record (call_record event)
  const [recordState, setRecordState] = useState('none') // none | pending | ready | missing
  const [historyVersion, setHistoryVersion] = useState(0)
  const clientRef = useRef(null)

  const addError = useCallback((source, message) => {
    setErrors((e) => [...e.slice(-3), { id: crypto.randomUUID(), source, message }])
  }, [])
  const dismissError = (id) => setErrors((e) => e.filter((x) => x.id !== id))

  const onEvent = useCallback((msg) => {
    switch (msg.type) {
      case 'status':
        setStatus(msg.status)
        break
      case 'transcript':
        setMessages((m) => {
          const last = m[m.length - 1]
          if (last?.role === 'user' && !last.final) {
            return [...m.slice(0, -1), { ...last, text: msg.text, final: msg.final }]
          }
          return [...m, { id: crypto.randomUUID(), role: 'user', text: msg.text, ts: now(), final: msg.final }]
        })
        break
      case 'assistant_text':
        setMessages((m) => {
          const i = m.findIndex((x) => x.role === 'assistant' && x.responseId === msg.response_id)
          if (i === -1) {
            return [...m, { id: crypto.randomUUID(), role: 'assistant', responseId: msg.response_id, text: msg.text, ts: now() }]
          }
          const copy = [...m]
          copy[i] = { ...copy[i], text: `${copy[i].text} ${msg.text}` }
          return copy
        })
        break
      case 'metrics':
        setMessages((m) => m.map((x) => (x.responseId === msg.response_id ? { ...x, responseTimeMs: msg.response_time_ms } : x)))
        break
      case 'assistant_done':
        if (msg.interrupted) {
          setMessages((m) => m.map((x) => (x.responseId === msg.response_id ? { ...x, interrupted: true } : x)))
        }
        break
      case 'tool_call':
        setTools((t) => [...t, { id: crypto.randomUUID(), name: msg.name, args: msg.args, result: msg.result, ts: now() }])
        break
      case 'settings_applied':
        if (msg.changed?.length) setApplied({ changed: msg.changed, at: Date.now() })
        break
      case 'orders_updated':
        setOrdersVersion((v) => v + 1)
        break
      case 'handoff':
        setHandoff({ ...msg, ts: now() })
        break
      case 'stop_audio':
        setMessages((m) => m.map((x) => (x.responseId === msg.response_id ? { ...x, interrupted: true } : x)))
        break
      default:
        break
    }
  }, [])

  const start = useCallback(async (settings) => {
    if (clientRef.current) return
    setErrors([])
    setMessages([])
    setTools([])
    setHandoff(null)
    setRecord(null)
    setRecordState('none')
    setStatus('Connecting')
    const client = new CallClient({
      onEvent,
      onError: (e) => addError(e.source, e.message),
      onRecordPending: () => setRecordState((s) => (s === 'ready' ? s : 'pending')),
      onRecord: (call) => {
        setRecord(call)
        setRecordState('ready')
        setHistoryVersion((v) => v + 1)
      },
      onRecordTimeout: () => setRecordState((s) => (s === 'pending' ? 'missing' : s)),
      onSocketClosed: () => setRecordState((s) => (s === 'pending' ? 'missing' : s)),
      onEnded: (reason) => {
        clientRef.current = null
        setStatus('Idle')
        if (reason !== 'disconnected') setRecordState((s) => (s === 'ready' ? s : 'pending'))
        const note = { silence: 'Call ended after no response.', handoff: 'Call transferred to a human agent.' }[reason]
        if (note) setMessages((m) => [...m, { id: crypto.randomUUID(), role: 'system', text: note, ts: now() }])
      },
    })
    clientRef.current = client
    try {
      await client.start(settings)
    } catch (e) {
      client.end()
      clientRef.current = null
      setStatus('Idle')
      addError(e.message.includes('icrophone') ? 'microphone' : 'connection', e.message)
    }
  }, [onEvent, addError])

  const end = useCallback(() => clientRef.current?.end(), [])
  const updateSettings = useCallback((wire) => clientRef.current?.updateSettings(wire) ?? false, [])

  useEffect(() => () => clientRef.current?.end(), [])

  return {
    status, messages, errors, dismissError, tools, handoff, ordersVersion, applied,
    record, recordState, historyVersion, start, end, updateSettings,
  }
}
