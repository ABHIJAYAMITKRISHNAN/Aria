import { useEffect, useRef, useState } from 'react'
import { LANGUAGES, LENGTHS, MAX_CUSTOM_CHARS, SPEED, TONES, VOICES } from '../lib/voiceSettings'
import { apiUrl } from '../lib/api'

function Segmented({ options, value, onChange, label }) {
  return (
    <div role="radiogroup" aria-label={label} className="grid auto-cols-fr grid-flow-col rounded-lg bg-slate-100 p-1">
      {options.map((o) => (
        <button
          key={o.id}
          type="button"
          role="radio"
          aria-checked={value === o.id}
          onClick={() => onChange(o.id)}
          className={`rounded-md px-2 py-1.5 text-sm transition ${value === o.id ? 'bg-white font-medium text-slate-900 shadow-sm' : 'text-slate-600 hover:text-slate-900'}`}
        >
          {o.label}
          {o.hint && <span className="block text-[10px] font-normal text-slate-400">{o.hint}</span>}
        </button>
      ))}
    </div>
  )
}

function Field({ label, children, aside }) {
  return (
    <div className="space-y-1.5">
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs font-medium uppercase tracking-wide text-slate-500">{label}</span>
        {aside}
      </div>
      {children}
    </div>
  )
}

export default function VoiceControlPanel({ settings, update, reset, inCall, applied }) {
  const [previewing, setPreviewing] = useState(null)
  const [previewError, setPreviewError] = useState(null)
  const audioRef = useRef(null)
  // "Applied" flash: shown while the latest ack is fresh; a timer re-renders when it expires.
  const [expiredAt, setExpiredAt] = useState(0)
  const flash = Boolean(applied) && applied.at > expiredAt

  useEffect(() => {
    if (!applied) return
    const t = setTimeout(() => setExpiredAt(applied.at), 1800)
    return () => clearTimeout(t)
  }, [applied])

  useEffect(() => () => audioRef.current?.pause(), [])

  const preview = async (voiceId) => {
    setPreviewError(null)
    audioRef.current?.pause()
    setPreviewing(voiceId)
    try {
      const r = await fetch(apiUrl('/api/tts/preview'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        // Rendered at 1.0; speed is applied here exactly as during calls (pitch-preserving).
        body: JSON.stringify({ voice_id: voiceId, speed: 1.0, language: settings.language }),
      })
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || `HTTP ${r.status}`)
      const url = URL.createObjectURL(await r.blob())
      const audio = new Audio(url)
      audio.preservesPitch = true
      audio.webkitPreservesPitch = true
      audio.playbackRate = settings.speed
      audioRef.current = audio
      audio.onended = audio.onerror = () => { URL.revokeObjectURL(url); setPreviewing(null) }
      await audio.play()
    } catch (e) {
      setPreviewError(`Preview failed: ${e.message}`)
      setPreviewing(null)
    }
  }

  return (
    <section className="rounded-xl border border-slate-200 bg-white p-4" aria-label="Voice Control Panel">
      <div className="mb-4 flex items-center justify-between gap-2">
        <h2 className="text-sm font-semibold text-slate-700">Voice Control Panel</h2>
        <button type="button" onClick={reset} className="text-xs text-slate-500 underline-offset-2 hover:text-slate-800 hover:underline">
          Reset to Default
        </button>
      </div>

      {inCall && (
        <p className={`mb-4 rounded-md px-3 py-2 text-xs transition ${flash ? 'bg-emerald-100 text-emerald-800' : 'bg-emerald-50 text-emerald-700'}`}>
          {flash ? '✓ Applied. Takes effect from Aria’s next reply.' : 'Live: changes apply from Aria’s next reply.'}
        </p>
      )}

      <div className="space-y-5">
        <Field label="Speed" aside={<span className="text-sm tabular-nums text-slate-700">{settings.speed.toFixed(1)}×</span>}>
          <input
            type="range"
            min={SPEED.min}
            max={SPEED.max}
            step={SPEED.step}
            value={settings.speed}
            onChange={(e) => update({ speed: Number(e.target.value) })}
            className="w-full accent-rose-600"
            aria-label="Speech speed"
          />
          <div className="flex justify-between text-[10px] text-slate-400"><span>0.7×</span><span>1.0×</span><span>1.3×</span></div>
        </Field>

        <Field label="Tone">
          <Segmented label="Tone" options={TONES} value={settings.tone} onChange={(tone) => update({ tone })} />
        </Field>

        <Field label="Voice" aside={inCall && <span className="text-[10px] text-slate-400">Preview off during calls</span>}>
          <ul className="space-y-1.5">
            {VOICES.map((v) => (
              <li key={v.id} className={`flex items-center gap-2 rounded-lg border px-2 py-1.5 ${settings.voiceId === v.id ? 'border-rose-300 bg-rose-50' : 'border-slate-200'}`}>
                <label className="flex flex-1 cursor-pointer items-center gap-2 text-sm">
                  <input type="radio" name="voice" checked={settings.voiceId === v.id} onChange={() => update({ voiceId: v.id })} className="accent-rose-600" />
                  <span className="font-medium">{v.name}</span>
                  <span className="text-xs text-slate-400">{v.detail}</span>
                </label>
                <button
                  type="button"
                  onClick={() => preview(v.id)}
                  disabled={inCall || previewing !== null}
                  className="rounded-md border border-slate-300 px-2 py-0.5 text-xs hover:bg-slate-50 disabled:opacity-40"
                  aria-label={`Preview ${v.name}`}
                >
                  {previewing === v.id ? 'Playing…' : '▶ Preview'}
                </button>
              </li>
            ))}
          </ul>
          {previewError && <p role="alert" className="text-xs text-red-600">{previewError}</p>}
        </Field>

        <Field label="Language">
          <select
            value={settings.language}
            onChange={(e) => update({ language: e.target.value })}
            className="w-full rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm"
            aria-label="Language"
          >
            {LANGUAGES.map((l) => <option key={l.id} value={l.id}>{l.label}</option>)}
          </select>
        </Field>

        <Field label="Reply Length">
          <Segmented label="Reply length" options={LENGTHS} value={settings.replyLength} onChange={(replyLength) => update({ replyLength })} />
        </Field>

        <Field label="Custom Instructions" aside={<span className="text-[10px] text-slate-400">{settings.customInstructions.length}/{MAX_CUSTOM_CHARS}</span>}>
          <textarea
            value={settings.customInstructions}
            onChange={(e) => update({ customInstructions: e.target.value })}
            rows={3}
            maxLength={MAX_CUSTOM_CHARS}
            placeholder="e.g. Tell customers about this week's offer: 10% off orders above ₹999."
            className="w-full resize-y rounded-md border border-slate-300 px-2 py-1.5 text-sm"
            aria-label="Custom instructions"
          />
          <p className="text-[11px] text-slate-400">Aura Skincare policies always take priority over these instructions.</p>
        </Field>
      </div>
    </section>
  )
}
