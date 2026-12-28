import { roomSocket } from "@/services/api"
import { useEffect, useState, useRef } from "react"

function useDevice(kind: "audio" | "video") {
  const [track, setTrack] = useState<MediaStreamTrack>()
  const [error, setError] = useState("")
  const [enabled, setEnabled] = useState(true)
  const [attempt, retry] = useState(0)
  useEffect(() => {
    let closed = false
    let device: MediaStreamTrack | undefined
    const name = kind === "audio" ? "Microphone" : "Camera"
    async function open() {
      try {
        if (!navigator.mediaDevices?.getUserMedia) throw Error()
        // Ideal constraints let browsers ignore processing they do not support.
        const stream = await navigator.mediaDevices.getUserMedia(
          kind === "audio"
            ? { audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } }
            : { video: true },
        )
        device = stream.getTracks()[0]
        if (closed) {
          device.stop()
          return
        }
        if (import.meta.env.DEV && kind === "audio") {
          const { echoCancellation, noiseSuppression, autoGainControl, sampleRate, channelCount } =
            device.getSettings()
          console.debug("Microphone processing", {
            echoCancellation,
            noiseSuppression,
            autoGainControl,
            sampleRate,
            channelCount,
          })
        }
        device.onended = () => {
          setTrack(undefined)
          setError(name + " disconnected.")
        }
        setTrack(device)
      } catch (reason) {
        if (!closed)
          setError(
            name +
              (reason instanceof DOMException && reason.name === "NotAllowedError"
                ? " permission denied. Allow access in browser settings."
                : " unavailable. Check your device and connection."),
          )
      }
    }
    void open()
    return () => {
      closed = true
      if (device) {
        device.onended = null
        device.stop()
      }
    }
  }, [kind, attempt])
  function toggle() {
    if (error) {
      setError("")
      setEnabled(true)
      retry(attempt + 1)
    } else if (track) {
      track.enabled = !enabled
      setEnabled(!enabled)
    }
  }
  return { track, enabled: !!track && enabled, error, toggle }
}

export type LocalMedia = { camera: ReturnType<typeof useDevice>; mic: ReturnType<typeof useDevice> }
type Kind = "audio" | "video"
type Message =
  | { type: "ready"; iceServers: RTCIceServer[] }
  | { type: "participant-joined"; pair: string }
  | { type: "participant-disconnected" | "consultation-ended" | "replaced" }
  | { type: "offer" | "answer"; sdp: string; pair: string }
  | { type: "ice"; candidate: RTCIceCandidateInit; pair: string }

export function useCall(id: string, doctor: boolean, active: boolean, exit: () => void) {
  const camera = useDevice("video")
  const mic = useDevice("audio")
  const [remote, setRemote] = useState<MediaStream>()
  const [status, setStatus] = useState("Connecting")
  const tracks = useRef<Record<Kind, MediaStreamTrack | undefined>>({
    audio: undefined,
    video: undefined,
  })
  const reportMic = useRef<(() => void) | null>(null)
  const [muted, setMuted] = useState(false)
  useEffect(() => {
    const track = mic.track
    function update() {
      setMuted(!!track?.muted)
      reportMic.current?.()
    }
    track?.addEventListener("mute", update)
    track?.addEventListener("unmute", update)
    setMuted(!!track?.muted)
    return () => {
      track?.removeEventListener("mute", update)
      track?.removeEventListener("unmute", update)
    }
  }, [mic.track])
  const peer = useRef<RTCPeerConnection | null>(null)
  const onExit = useRef(exit)
  useEffect(() => {
    onExit.current = exit
  }, [exit])

  // Each sender gets only its own local track. Remote audio never enters the microphone stream.
  useEffect(() => {
    tracks.current = { audio: mic.track, video: camera.track }
    for (const t of peer.current?.getTransceivers() ?? []) {
      const track = tracks.current[t.receiver.track.kind as Kind] ?? null
      if (t.sender.track !== track)
        void t.sender.replaceTrack(track).catch(() => setStatus("Device unavailable"))
    }
  }, [mic.track, camera.track])
  useEffect(() => {
    reportMic.current?.()
  }, [mic.enabled, mic.track])

  useEffect(() => {
    if (!active) return
    let stopped = false
    let socket: WebSocket
    let retry: number | undefined
    let timeout: number | undefined
    let attempt = 0
    function release() {
      window.clearTimeout(timeout)
      const pc = peer.current
      reportMic.current = null
      peer.current = null
      pc?.getReceivers().forEach((r) => r.track.stop())
      pc?.close()
      setRemote(undefined)
    }
    function stop() {
      stopped = true
      window.clearTimeout(retry)
      release()
      socket?.close()
    }
    function connect() {
      if (stopped) return
      const ws = roomSocket(id, "signal")
      socket = ws
      let iceServers: RTCIceServer[] = []
      let pair = ""
      let candidates: RTCIceCandidateInit[] = []
      function send(message: object) {
        if (ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ ...message, pair }))
      }
      function watch(pc: RTCPeerConnection, delay: number) {
        window.clearTimeout(timeout)
        timeout = window.setTimeout(() => {
          if (peer.current === pc && pc.connectionState !== "connected") ws.close(4100)
        }, delay)
      }
      async function handle(message: Message) {
        if (stopped || ws !== socket || ws.readyState !== WebSocket.OPEN) return
        if (message.type === "consultation-ended" || message.type === "replaced") {
          stop()
          onExit.current()
          return
        }
        if (message.type === "ready") {
          iceServers = message.iceServers
          setStatus(doctor ? "Waiting for patient" : "Waiting for doctor")
          return
        }
        if (message.type === "participant-disconnected") {
          release()
          setStatus("Participant disconnected")
          return
        }
        if (message.type === "participant-joined") {
          release()
          pair = message.pair
          reportMic.current = () => {
            const audio = tracks.current.audio
            send({
              type: "microphone",
              enabled: !!audio?.enabled && !audio.muted && audio.readyState === "live",
            })
          }
          reportMic.current()
          candidates = []
          setStatus("Connecting")
          const pc = new RTCPeerConnection({ iceServers })
          peer.current = pc
          const inbound = new MediaStream()
          pc.ontrack = ({ track }) => {
            if (peer.current !== pc) return
            inbound.addTrack(track)
            setRemote(inbound)
          }
          pc.onicecandidate = ({ candidate }) => {
            if (candidate && peer.current === pc)
              send({ type: "ice", candidate: candidate.toJSON() })
          }
          pc.onconnectionstatechange = () => {
            if (peer.current !== pc) return
            if (pc.connectionState === "connected") {
              attempt = 0
              window.clearTimeout(timeout)
              setStatus("Connected")
            } else if (pc.connectionState === "failed") ws.close(4100)
            else if (pc.connectionState === "disconnected") {
              setStatus("Reconnecting")
              watch(pc, 6000)
            }
          }
          watch(pc, 20000)
          if (doctor) {
            for (const kind of ["audio", "video"] as const) {
              pc.addTransceiver(tracks.current[kind] ?? kind, { direction: "sendrecv" })
            }
            await pc.setLocalDescription(await pc.createOffer())
            send({ type: "offer", sdp: pc.localDescription!.sdp })
          }
          return
        }
        const pc = peer.current
        if (!pc || !("pair" in message) || message.pair !== pair) return
        if (message.type === "ice") {
          if (pc.remoteDescription) await pc.addIceCandidate(message.candidate)
          else if (candidates.length < 128) candidates.push(message.candidate)
          else ws.close(4100)
          return
        }
        await pc.setRemoteDescription({ type: message.type, sdp: message.sdp })
        for (const candidate of candidates) await pc.addIceCandidate(candidate)
        candidates = []
        if (message.type === "offer" && !doctor) {
          for (const t of pc.getTransceivers()) {
            t.direction = "sendrecv"
            await t.sender.replaceTrack(tracks.current[t.receiver.track.kind as Kind] ?? null)
          }
          await pc.setLocalDescription(await pc.createAnswer())
          send({ type: "answer", sdp: pc.localDescription!.sdp })
        }
      }
      let queue = Promise.resolve()
      ws.onmessage = (event) => {
        queue = queue.then(() => handle(JSON.parse(event.data))).catch(() => ws.close(4100))
      }
      ws.onclose = (event) => {
        if (stopped || ws !== socket) return
        release()
        if ([1000, 1008, 4001].includes(event.code)) {
          stop()
          onExit.current()
          return
        }
        setStatus("Reconnecting")
        retry = window.setTimeout(connect, Math.min(500 * 2 ** attempt++, 5000))
      }
    }
    connect()
    return stop
  }, [id, active, doctor])
  return { mic, camera, remote, status, localMic: mic.enabled && !muted ? mic.track : undefined }
}
