// Captures mic audio, downsamples to 16 kHz mono PCM16, posts ~40 ms frames.
class PcmCaptureProcessor extends AudioWorkletProcessor {
  constructor() {
    super()
    this.ratio = sampleRate / 16000
    this.pos = 0 // fractional read position into the incoming stream
    this.prev = 0
    this.out = new Int16Array(640)
    this.outLen = 0
  }

  process(inputs) {
    const input = inputs[0] && inputs[0][0]
    if (!input) return true
    // Linear-interpolation resampler, continuous across render quanta.
    while (this.pos < input.length) {
      const i = Math.floor(this.pos)
      const frac = this.pos - i
      const a = i === 0 ? this.prev : input[i - 1]
      const b = input[i]
      const s = Math.max(-1, Math.min(1, a + (b - a) * frac))
      this.out[this.outLen++] = s < 0 ? s * 0x8000 : s * 0x7fff
      if (this.outLen === this.out.length) {
        this.port.postMessage(this.out.buffer, [this.out.buffer])
        this.out = new Int16Array(640)
        this.outLen = 0
      }
      this.pos += this.ratio
    }
    this.pos -= input.length
    this.prev = input[input.length - 1]
    return true
  }
}

registerProcessor('pcm-capture', PcmCaptureProcessor)
