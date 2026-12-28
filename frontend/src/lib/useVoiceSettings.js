import { useCallback, useEffect, useState } from 'react'
import { DEFAULT_SETTINGS, clearSettings, loadSettings, sanitizeSettings, saveSettings } from './voiceSettings'

export function useVoiceSettings() {
  const [settings, setSettings] = useState(() => loadSettings())

  useEffect(() => { saveSettings(settings) }, [settings])

  const update = useCallback((patch) => setSettings((s) => sanitizeSettings({ ...s, ...patch })), [])
  const reset = useCallback(() => {
    clearSettings()
    setSettings({ ...DEFAULT_SETTINGS })
  }, [])

  return { settings, update, reset }
}
