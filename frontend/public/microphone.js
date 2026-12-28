// The AudioContext performs band-limited resampling before these render quanta arrive.
class MicrophoneFrames extends AudioWorkletProcessor {
  constructor({ processorOptions }) {
    super()
    if (sampleRate !== 16000) throw Error("Expected 16 kHz context")
    this.offset = processorOptions.offset
    this.sequence = processorOptions.sequence
    this.port.onmessage = () => {
      this.stopped = true
      if (this.position) {
        const packet = this.view.buffer
        this.port.postMessage({ packet, level: 0 }, [packet])
      }
      this.port.postMessage({ flushed: true })
    }
    this.position = 0
  }

  process([channels]) {
    if (this.stopped) return false
    if (!channels.length) return true
    for (let i = 0; i < channels[0].length; i++) {
      if (this.position === 0) {
        this.view = new DataView(new ArrayBuffer(6420))
        this.view.setUint32(0, 0x4d533031) // MS01
        this.view.setUint16(4, 16000, true)
        this.view.setUint8(6, 1)
        this.view.setUint8(7, 16)
        this.view.setUint32(8, this.sequence++, true)
        const ms = this.offset + ((currentFrame + i) * 1000) / sampleRate
        this.view.setBigUint64(12, BigInt(Math.max(0, Math.round(ms))), true)
        this.energy = 0
      }
      let sample = 0
      for (const channel of channels) sample += channel[i]
      sample = Math.min(1, Math.max(-1, sample / channels.length))
      this.energy += sample * sample
      this.view.setInt16(
        20 + this.position * 2,
        Math.round(sample * (sample < 0 ? 32768 : 32767)),
        true,
      )
      if (++this.position === 3200) {
        const packet = this.view.buffer
        this.port.postMessage({ packet, level: Math.sqrt(this.energy / 3200) }, [packet])
        this.position = 0
      }
    }
    return true
  }
}
registerProcessor("microphone-frames", MicrophoneFrames)
