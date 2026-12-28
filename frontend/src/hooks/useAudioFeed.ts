import { useEffect, useState } from "react"
import { client, roomSocket } from "@/services/api"

type Stats = {
  role: string
  received: number
  depth: number
  dropped: number
  missing: number
  duplicates: number
  level: number
}
type Ready = { type: "ready"; next: number; elapsed: number }

export function useAudioFeed(id: string, track: MediaStreamTrack | undefined) {
  const [stats, setStats] = useState<Stats>()
  const [error, setError] = useState(false)
  useEffect(() => {
    setStats(undefined)
    setError(false)
    if (!track) return
    const mic = track
    let disposed = false
    let retry: number | undefined
    let socket: WebSocket
    let context: AudioContext | undefined
    let node: AudioWorkletNode | undefined
    let source: MediaStreamAudioSourceNode | undefined
    function release() {
      if (node) {
        node.onprocessorerror = null
        node.port.onmessage = null
        node.port.close()
        node.disconnect()
      }
      source?.disconnect()
      if (context) void context.close()
      node = undefined
      source = undefined
      context = undefined
    }
    function stop() {
      disposed = true
      window.clearTimeout(retry)
      release()
      socket?.close()
    }
    async function capture(ws: WebSocket, ready: Ready) {
      const receivedAt = performance.now()
      const audio = new AudioContext({ sampleRate: 16000 })
      context = audio
      await audio.audioWorklet.addModule("/microphone.js")
      if (disposed || context !== audio || ws.readyState !== WebSocket.OPEN) return
      if (audio.sampleRate !== 16000) throw Error("Unsupported audio format")
      const offset = ready.elapsed + (performance.now() - receivedAt) - audio.currentTime * 1000
      source = audio.createMediaStreamSource(new MediaStream([mic]))
      node = new AudioWorkletNode(audio, "microphone-frames", {
        numberOfOutputs: 0,
        processorOptions: { offset, sequence: ready.next },
      })
      let level = 0
      node.onprocessorerror = () => {
        setError(true)
        stop()
      }
      node.port.onmessage = ({ data }) => {
        if (
          disposed ||
          !mic.enabled ||
          mic.muted ||
          mic.readyState !== "live" ||
          ws.readyState !== WebSocket.OPEN
        )
          return
        if (data.flushed) {
          ws.send("flushed")
          return
        }
        level = data.level
        // Absorb up to two seconds of congestion within the server's five-second window.
        if (ws.bufferedAmount < 10 * data.packet.byteLength) ws.send(data.packet)
      }
      ws.onmessage = ({ data }) => {
        const report = JSON.parse(data)
        if (report.type === "flush") node?.port.postMessage("flush")
        if (report.type === "stats" && import.meta.env.DEV) setStats({ ...report, level })
      }
      source.connect(node)
      await audio.resume()
    }
    function connect() {
      if (disposed) return
      const ws = roomSocket(id, "audio")
      socket = ws
      ws.onmessage = ({ data }) => {
        const message = JSON.parse(data)
        if (message.type === "ready") {
          setError(false)
          void capture(ws, message).catch(() => {
            if (ws === socket && !disposed) {
              setError(true)
              stop()
            }
          })
        }
      }
      ws.onclose = ({ code }) => {
        if (disposed) return
        release()
        setStats(undefined)
        if (code === 4000 || code === 4003) {
          void client.invalidateQueries({ queryKey: ["room"] })
          // A quick regrant can occur between room polls. Require a fresh handshake.
          if (code === 4003) retry = window.setTimeout(connect, 2500)
          return
        }
        setError(true)
        retry = window.setTimeout(connect, 2500)
      }
    }
    connect()
    mic.addEventListener("ended", stop)
    return () => {
      mic.removeEventListener("ended", stop)
      stop()
    }
  }, [id, track])
  return { stats, error }
}
