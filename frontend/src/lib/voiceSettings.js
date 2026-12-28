// Voice Control Panel settings: options, defaults, validation and localStorage persistence.
// Pure functions (no React) so they can be unit-tested with any Storage-like object.

export const STORAGE_KEY = 'aria.voiceSettings.v1'

// Cartesia Sonic voices; each speaks English, Hindi and Hinglish.
export const VOICES = [
  { id: 'b3610b4c-0fd6-4912-89d1-ace6cb6054dd', name: 'Shailika', detail: 'Female · warm, clear' },
  { id: '92da9281-7cf3-4c61-be0f-face03a3312f', name: 'Preeti', detail: 'Female · approachable' },
  { id: '97303aad-1a66-4edf-870a-58e6ba545005', name: 'Amrit', detail: 'Male · conversational' },
  { id: 'adf97b9d-905c-41de-9fe9-afb387116d06', name: 'Vikas', detail: 'Male · polite, friendly' },
]
export const TONES = [
  { id: 'friendly', label: 'Friendly' },
  { id: 'formal', label: 'Formal' },
  { id: 'empathetic', label: 'Empathetic' },
]
export const LANGUAGES = [
  { id: 'auto', label: 'Auto-detect' },
  { id: 'en', label: 'English' },
  { id: 'hi', label: 'Hindi' },
  { id: 'hinglish', label: 'Hinglish' },
]
export const LENGTHS = [
  { id: 'short', label: 'Short', hint: '1–2 sentences' },
  { id: 'detailed', label: 'Detailed', hint: 'thorough' },
]
export const SPEED = { min: 0.7, max: 1.3, step: 0.1 }
export const MAX_CUSTOM_CHARS = 2000

export const DEFAULT_SETTINGS = Object.freeze({
  voiceId: VOICES[0].id,
  speed: 1.0,
  tone: 'friendly',
  language: 'auto',
  replyLength: 'short',
  customInstructions: '',
})

const ids = (list) => new Set(list.map((x) => x.id))
const VOICE_IDS = ids(VOICES)
const TONE_IDS = ids(TONES)
const LANGUAGE_IDS = ids(LANGUAGES)
const LENGTH_IDS = ids(LENGTHS)

/** Returns a complete, valid settings object; anything unknown or malformed falls back to defaults. */
export function sanitizeSettings(raw) {
  const s = raw && typeof raw === 'object' ? raw : {}
  const speed = Number(s.speed)
  return {
    voiceId: VOICE_IDS.has(s.voiceId) ? s.voiceId : DEFAULT_SETTINGS.voiceId,
    speed: Number.isFinite(speed)
      ? Math.round(Math.min(SPEED.max, Math.max(SPEED.min, speed)) * 10) / 10
      : DEFAULT_SETTINGS.speed,
    tone: TONE_IDS.has(s.tone) ? s.tone : DEFAULT_SETTINGS.tone,
    language: LANGUAGE_IDS.has(s.language) ? s.language : DEFAULT_SETTINGS.language,
    replyLength: LENGTH_IDS.has(s.replyLength) ? s.replyLength : DEFAULT_SETTINGS.replyLength,
    customInstructions:
      typeof s.customInstructions === 'string' ? s.customInstructions.slice(0, MAX_CUSTOM_CHARS) : '',
  }
}

const defaultStorage = () => {
  try {
    return globalThis.localStorage ?? null
  } catch {
    return null // blocked storage (privacy mode, sandboxed iframe)
  }
}

export function loadSettings(storage = defaultStorage()) {
  try {
    const raw = storage?.getItem(STORAGE_KEY)
    return sanitizeSettings(raw ? JSON.parse(raw) : null)
  } catch {
    return { ...DEFAULT_SETTINGS }
  }
}

export function saveSettings(settings, storage = defaultStorage()) {
  try {
    storage?.setItem(STORAGE_KEY, JSON.stringify(sanitizeSettings(settings)))
    return true
  } catch {
    return false
  }
}

export function clearSettings(storage = defaultStorage()) {
  try {
    storage?.removeItem(STORAGE_KEY)
  } catch {
    /* ignore */
  }
}

/** Shape sent to the backend in start / update_settings messages. */
export function toWire(s) {
  return {
    voice_id: s.voiceId,
    speed: s.speed,
    tone: s.tone,
    language: s.language,
    reply_length: s.replyLength,
    custom_instructions: s.customInstructions,
  }
}
