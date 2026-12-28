import { expect, test } from "@playwright/test"
import { loadEnv } from "vite"

test("worklet resamples stereo input and packs 200 ms mono PCM frames", async ({ page }) => {
  const port = loadEnv("development", "..", "FRONTEND_PORT").FRONTEND_PORT || 5173
  await page.goto("http://localhost:" + port)
  for (const rate of [44100, 48000]) {
    const frames = await page.evaluate(async (inputRate) => {
      const context = new OfflineAudioContext(1, 6400, 16000)
      await context.audioWorklet.addModule("/microphone.js")
      const source = context.createBufferSource()
      const buffer = context.createBuffer(2, inputRate, inputRate)
      // Left-only tone at half scale. Downmix must halve its amplitude.
      const left = buffer.getChannelData(0)
      for (let n = 0; n < left.length; n++)
        left[n] = 0.5 * Math.sin((2 * Math.PI * 1000 * n) / inputRate)
      source.buffer = buffer
      const node = new AudioWorkletNode(context, "microphone-frames", {
        processorOptions: { sequence: 10, offset: 100 },
      })
      const summaries: {
        magic: string
        rate: number
        channels: number
        bits: number
        seq: number
        time: number
        size: number
        peak: number
        low: number
        crossings: number
      }[] = []
      const done = new Promise<void>((resolve) => {
        node.port.onmessage = ({ data }) => {
          const view = new DataView(data.packet)
          let peak = 0,
            low = 0,
            crossings = 0,
            previous = 0
          for (let i = 20; i < view.byteLength; i += 2) {
            const sample = view.getInt16(i, true)
            if (sample > 0 && previous <= 0) crossings++
            peak = Math.max(peak, sample)
            low = Math.min(low, sample)
            previous = sample
          }
          summaries.push({
            magic: new TextDecoder().decode(data.packet.slice(0, 4)),
            rate: view.getUint16(4, true),
            channels: view.getUint8(6),
            bits: view.getUint8(7),
            seq: view.getUint32(8, true),
            time: Number(view.getBigUint64(12, true)),
            size: view.byteLength,
            peak,
            low,
            crossings,
          })
          if (summaries.length === 2) resolve()
        }
      })
      source.connect(node).connect(context.destination)
      source.start()
      await context.startRendering()
      await done
      node.port.close()
      return summaries
    }, rate)
    for (const [index, frame] of frames.entries()) {
      expect(frame).toMatchObject({
        magic: "MS01",
        rate: 16000,
        channels: 1,
        bits: 16,
        seq: 10 + index,
        time: 100 + index * 200,
        size: 6420,
      })
      expect(Math.abs(frame.peak - 8192)).toBeLessThan(250)
      expect(Math.abs(frame.low + 8192)).toBeLessThan(250)
      expect(Math.abs(frame.crossings - 200)).toBeLessThanOrEqual(1)
    }
  }
})
