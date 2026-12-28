// Owns the mic, the WebSocket to /ws/call and the audio playback queue.
// UI subscribes via callbacks; no API keys ever reach the browser.

const CONNECT_TIMEOUT_MS = 10000

export class CallClient {
  constructor(handlers) {
    this.h = handlers
    this.ws = null
    this.ctx = null
    this.stream = null
    this.sampleRate = 24000
    this.active = new Set() // scheduled AudioBufferSourceNodes
    this.nextTime = 0
    this.minPlayableId = 0 // audio for older responses is dropped after stop_audio
    this.pendingEnd = null // response_id whose audio_end arrived
    this.ended = false
  }

  async start(settings) {
    try {
      this.stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 },
      })
    } catch (e) {
      const msg =
        e.name === 'NotAllowedError'
          ? 'Microphone permission was denied. Allow mic access in your browser settings and try again.'
          : e.name === 'NotFoundError'
            ? 'No microphone was found. Connect one and try again.'
            : `Could not open the microphone: ${e.message}`
      throw new Error(msg)
    }

    this.ctx = new AudioContext()
    await this.ctx.resume() // some browsers start it suspended after an await
    await this.ctx.audioWorklet.addModule('/pcm-capture-worklet.js')
    const src = this.ctx.createMediaStreamSource(this.stream)
    this.worklet = new AudioWorkletNode(this.ctx, 'pcm-capture')
    const mute = this.ctx.createGain()
    mute.gain.value = 0
    src.connect(this.worklet).connect(mute).connect(this.ctx.destination) // keeps the node pulled

    const proto = location.protocol === 'https:' ? 'wss' : 'ws'
    this.ws = new WebSocket(`${proto}://${location.host}/ws/call`)
    this.ws.binaryType = 'arraybuffer'

    await new Promise((resolve, reject) => {
      const timer = setTimeout(() => reject(new Error('Timed out connecting to the voice server.')), CONNECT_TIMEOUT_MS)
      this.ws.onopen = () => this.ws.send(JSON.stringify({ type: 'start', ...settings }))
      this.ws.onerror = () => {}
      this.ws.onclose = () => {
        clearTimeout(timer)
        reject(new Error('Could not reach the voice server. Is the backend running on port 8000?'))
      }
      this.ws.onmessage = (ev) => {
        if (typeof ev.data === 'string') {
          const msg = JSON.parse(ev.data)
          if (msg.type === 'ready') {
            clearTimeout(timer)
            this.sampleRate = msg.sample_rate
            resolve()
          } else if (msg.type === 'error' && msg.fatal) {
            clearTimeout(timer)
            reject(new Error(msg.message))
          }
        }
      }
    })

    this.ws.onmessage = (ev) => this.#onMessage(ev)
    this.ws.onclose = (ev) => {
      if (!this.ended) {
        this.h.onError?.({ source: 'connection', message: `Connection to the voice server was lost${ev.reason ? `: ${ev.reason}` : ''}.` })
        this.#teardown()
        this.h.onEnded?.('disconnected')
      }
    }
    this.worklet.port.onmessage = (ev) => {
      if (this.ws?.readyState === WebSocket.OPEN) this.ws.send(ev.data)
    }
  }

  /** Mid-call settings change (wire format); applies from Aria's next reply. */
  updateSettings(settings) {
    if (this.ended || this.ws?.readyState !== WebSocket.OPEN) return false
    this.ws.send(JSON.stringify({ type: 'update_settings', ...settings }))
    return true
  }

  end() {
    if (this.ended) return
    if (this.ws?.readyState === WebSocket.OPEN) this.ws.send(JSON.stringify({ type: 'end_call' }))
    this.#teardown()
    this.h.onEnded?.('user')
  }

  #teardown() {
    this.ended = true
    this.#stopAudio()
    if (this.worklet) this.worklet.port.onmessage = null
    this.stream?.getTracks().forEach((t) => t.stop())
    this.ctx?.close().catch(() => {})
    if (this.ws && this.ws.readyState <= WebSocket.OPEN) this.ws.close()
  }

  #onMessage(ev) {
    if (ev.data instanceof ArrayBuffer) return this.#playChunk(ev.data)
    const msg = JSON.parse(ev.data)
    switch (msg.type) {
      case 'stop_audio':
        this.minPlayableId = msg.response_id + 1
        this.pendingEnd = null
        this.#stopAudio()
        break
      case 'audio_end':
        if (msg.response_id >= this.minPlayableId) {
          this.pendingEnd = msg.response_id
          this.#maybePlaybackDone()
        }
        break
      case 'call_ended':
        // Let the goodbye finish playing before tearing down.
        this.ended = true
        this.#whenIdle(() => {
          this.#teardown()
          this.h.onEnded?.(msg.reason)
        })
        break
      case 'error':
        this.h.onError?.(msg)
        break
      default:
        this.h.onEvent?.(msg)
    }
  }

  #playChunk(buf) {
    const rid = new DataView(buf).getUint32(0, true)
    if (rid < this.minPlayableId || !this.ctx) return
    const pcm = new Int16Array(buf, 4, (buf.byteLength - 4) >> 1)
    if (!pcm.length) return
    const audio = this.ctx.createBuffer(1, pcm.length, this.sampleRate)
    const ch = audio.getChannelData(0)
    for (let i = 0; i < pcm.length; i++) ch[i] = pcm[i] / 32768
    const node = this.ctx.createBufferSource()
    node.buffer = audio
    node.connect(this.ctx.destination)
    const startAt = Math.max(this.ctx.currentTime + 0.03, this.nextTime)
    node.start(startAt)
    this.nextTime = startAt + audio.duration
    this.active.add(node)
    node.onended = () => {
      this.active.delete(node)
      this.#maybePlaybackDone()
    }
  }

  #stopAudio() {
    for (const n of this.active) {
      n.onended = null
      try { n.stop() } catch { /* already stopped */ }
    }
    this.active.clear()
    this.nextTime = 0
    this.#flushIdle()
  }

  #maybePlaybackDone() {
    if (this.active.size) return
    if (this.pendingEnd !== null && this.ws?.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({ type: 'playback_done', response_id: this.pendingEnd }))
      this.pendingEnd = null
    }
    this.#flushIdle()
  }

  #whenIdle(fn) {
    this.idleCbs = [...(this.idleCbs || []), fn]
    if (!this.active.size) this.#flushIdle()
    setTimeout(() => this.#flushIdle(true), 15000) // never hang on a stuck queue
  }

  #flushIdle(force = false) {
    if (!this.idleCbs?.length || (this.active.size && !force)) return
    const cbs = this.idleCbs
    this.idleCbs = []
    cbs.forEach((f) => f())
  }
}
