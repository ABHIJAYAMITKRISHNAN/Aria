// Owns the mic, the WebSocket to /ws/call and the audio playback queue.
// UI subscribes via callbacks; no API keys ever reach the browser.

const CONNECT_TIMEOUT_MS = 10000
const RECORD_WAIT_MS = 20000 // keep the socket open this long after a call for the call_record

// Wrap PCM16 mono samples in a WAV header so an <audio> element can play them.
function pcmToWavBlob(chunks, sampleRate) {
  const bytes = chunks.reduce((n, c) => n + c.byteLength, 0)
  const buf = new ArrayBuffer(44 + bytes)
  const v = new DataView(buf)
  const str = (o, s) => [...s].forEach((ch, i) => v.setUint8(o + i, ch.charCodeAt(0)))
  str(0, 'RIFF'); v.setUint32(4, 36 + bytes, true); str(8, 'WAVE'); str(12, 'fmt ')
  v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true)
  v.setUint32(24, sampleRate, true); v.setUint32(28, sampleRate * 2, true)
  v.setUint16(32, 2, true); v.setUint16(34, 16, true); str(36, 'data'); v.setUint32(40, bytes, true)
  let off = 44
  for (const c of chunks) { new Uint8Array(buf, off, c.byteLength).set(new Uint8Array(c.buffer, c.byteOffset, c.byteLength)); off += c.byteLength }
  return new Blob([buf], { type: 'audio/wav' })
}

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
    // Speed: 1.0x streams through Web Audio (lowest latency). Other speeds play each sentence
    // as a clip in an <audio> element with pitch-preserving playbackRate, since Cartesia's
    // own speed control is barely audible.
    this.playbackRate = 1
    this.ridMode = new Map() // response_id -> 'stream' | 'clip' (fixed at its first chunk)
    this.segChunks = [] // PCM of the sentence being received (clip mode)
    this.segRid = null
    this.clipQueue = [] // object URLs waiting to play
    this.clipEl = null
    this.clipPlaying = false
  }

  setPlaybackRate(rate) {
    const r = Number(rate)
    if (!Number.isFinite(r)) return
    this.playbackRate = Math.min(1.3, Math.max(0.7, r))
    if (this.clipEl) this.clipEl.playbackRate = this.playbackRate
  }

  async start(settings) {
    this.setPlaybackRate(settings.speed ?? 1)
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
      } else {
        clearTimeout(this.recordTimer)
        this.h.onSocketClosed?.()
      }
    }
    this.worklet.port.onmessage = (ev) => {
      if (this.ws?.readyState === WebSocket.OPEN) this.ws.send(ev.data)
    }
  }

  /** Mid-call settings change (wire format); applies from Aria's next reply. */
  updateSettings(settings) {
    if (this.ended || this.ws?.readyState !== WebSocket.OPEN) return false
    if (settings.speed != null) this.setPlaybackRate(settings.speed)
    this.ws.send(JSON.stringify({ type: 'update_settings', ...settings }))
    return true
  }

  end() {
    if (this.ended) return
    const open = this.ws?.readyState === WebSocket.OPEN
    if (open) this.ws.send(JSON.stringify({ type: 'end_call' }))
    this.ended = true
    this.#stopMedia()
    this.h.onEnded?.('user')
    if (open) this.#awaitRecordThenClose()
    else this.#closeSocket()
  }

  /** Stop the mic and all playback; the socket may stay open for the call record. */
  #stopMedia() {
    this.ended = true
    this.#stopAudio()
    if (this.worklet) this.worklet.port.onmessage = null
    this.stream?.getTracks().forEach((t) => t.stop())
    this.ctx?.close().catch(() => {})
    this.ctx = null
  }

  #closeSocket() {
    clearTimeout(this.recordTimer)
    if (this.ws && this.ws.readyState <= WebSocket.OPEN) this.ws.close()
  }

  #awaitRecordThenClose() {
    this.h.onRecordPending?.()
    this.recordTimer = setTimeout(() => {
      this.h.onRecordTimeout?.()
      this.#closeSocket()
    }, RECORD_WAIT_MS)
  }

  #teardown() {
    this.#stopMedia()
    this.#closeSocket()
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
      case 'segment_end':
        if (msg.response_id === this.segRid) this.#flushSegment()
        break
      case 'audio_end':
        if (msg.response_id === this.segRid) this.#flushSegment()
        if (msg.response_id >= this.minPlayableId) {
          this.pendingEnd = msg.response_id
          this.#maybePlaybackDone()
        }
        break
      case 'call_ended':
        // Let the goodbye finish playing, then stop media; keep the socket for the record.
        if (this.endedByServer) break
        this.endedByServer = true
        this.ended = true
        if (this.worklet) this.worklet.port.onmessage = null // stop sending mic audio now
        this.#whenIdle(() => {
          this.#stopMedia()
          this.h.onEnded?.(msg.reason)
          this.#awaitRecordThenClose()
        })
        break
      case 'call_record':
        this.h.onRecord?.(msg.call)
        if (this.ended) this.#whenIdle(() => this.#closeSocket())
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
    if (!this.ridMode.has(rid)) this.ridMode.set(rid, Math.abs(this.playbackRate - 1) < 0.01 ? 'stream' : 'clip')
    if (this.ridMode.get(rid) === 'clip') {
      this.segRid = rid
      this.segChunks.push(pcm)
      return
    }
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

  // ---- clip mode (pitch-preserving speed) ----
  #flushSegment() {
    if (!this.segChunks.length) return
    const url = URL.createObjectURL(pcmToWavBlob(this.segChunks, this.sampleRate))
    this.segChunks = []
    this.clipQueue.push(url)
    if (!this.clipPlaying) this.#playNextClip()
  }

  #playNextClip() {
    const url = this.clipQueue.shift()
    if (!url) {
      this.clipPlaying = false
      this.#maybePlaybackDone()
      return
    }
    if (!this.clipEl) this.clipEl = new Audio()
    const el = this.clipEl
    el.preservesPitch = true // keep Aria's natural pitch at 0.7x-1.3x
    el.webkitPreservesPitch = true
    el.mozPreservesPitch = true
    el.src = url
    el.playbackRate = this.playbackRate
    this.clipPlaying = true
    const next = () => {
      el.onended = el.onerror = null
      URL.revokeObjectURL(url)
      this.#playNextClip()
    }
    el.onended = next
    el.onerror = next
    el.play().catch(next)
  }

  #busy() {
    return this.active.size > 0 || this.clipPlaying || this.clipQueue.length > 0 || this.segChunks.length > 0
  }

  #stopAudio() {
    for (const n of this.active) {
      n.onended = null
      try { n.stop() } catch { /* already stopped */ }
    }
    this.active.clear()
    this.nextTime = 0
    if (this.clipEl) {
      this.clipEl.onended = this.clipEl.onerror = null
      this.clipEl.pause()
    }
    this.clipQueue.forEach((u) => URL.revokeObjectURL(u))
    this.clipQueue = []
    this.clipPlaying = false
    this.segChunks = []
    this.segRid = null
    this.#flushIdle()
  }

  #maybePlaybackDone() {
    if (this.#busy()) return
    if (this.pendingEnd !== null && this.ws?.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({ type: 'playback_done', response_id: this.pendingEnd }))
      this.pendingEnd = null
    }
    this.#flushIdle()
  }

  #whenIdle(fn) {
    this.idleCbs = [...(this.idleCbs || []), fn]
    if (!this.#busy()) this.#flushIdle()
    setTimeout(() => this.#flushIdle(true), 15000) // never hang on a stuck queue
  }

  #flushIdle(force = false) {
    if (!this.idleCbs?.length || (this.#busy() && !force)) return
    const cbs = this.idleCbs
    this.idleCbs = []
    cbs.forEach((f) => f())
  }
}
