import { useEffect, useRef, useState } from "react"
import { Camera, CameraOff, Mic, MicOff } from "lucide-react"
import { Button } from "./ui/button"

import type { LocalMedia } from "@/hooks/useCall"

export function DevicePreview({ media }: { media: LocalMedia }) {
  const video = useRef<HTMLVideoElement>(null)
  const meter = useRef<HTMLMeterElement>(null)
  const { camera, mic } = media
  const [meterError, setMeterError] = useState(false)
  useEffect(() => {
    const element = video.current!
    element.srcObject = camera.track ? new MediaStream([camera.track]) : null
    return () => {
      element.srcObject = null
    }
  }, [camera.track])
  useEffect(() => {
    const bar = meter.current!
    bar.value = 0
    if (!mic.track || !mic.enabled) return
    let context: AudioContext | undefined
    let frame = 0
    try {
      context = new AudioContext()
      const source = context.createMediaStreamSource(new MediaStream([mic.track]))
      const analyser = context.createAnalyser()
      analyser.fftSize = 512
      source.connect(analyser)
      const samples = new Uint8Array(analyser.fftSize)
      const measure = () => {
        analyser.getByteTimeDomainData(samples)
        let energy = 0
        for (const sample of samples) energy += (sample - 128) ** 2
        bar.value = Math.min(1, Math.sqrt(energy / samples.length) / 35)
        frame = requestAnimationFrame(measure)
      }
      setMeterError(false)
      void context.resume().catch(() => setMeterError(true))
      measure()
    } catch {
      setMeterError(true)
    }
    return () => {
      cancelAnimationFrame(frame)
      void context?.close()
    }
  }, [mic.track, mic.enabled])
  return (
    <section className="panel space-y-4 p-4">
      <div className="relative aspect-video overflow-hidden rounded-xl bg-slate-900">
        <video
          ref={video}
          muted
          playsInline
          autoPlay
          aria-label="Local camera preview"
          className="size-full -scale-x-100 object-cover"
        />
        {!camera.enabled && (
          <div className="absolute inset-0 grid place-content-center justify-items-center gap-3 text-sm text-slate-200">
            <CameraOff />
            {camera.error
              ? "Camera unavailable"
              : camera.track
                ? "Camera off"
                : "Waiting for camera permission"}
          </div>
        )}
        <span className="absolute bottom-3 left-3 rounded-md bg-slate-900/80 px-3 py-1 text-xs text-white">
          Only you can see this preview
        </span>
      </div>
      <DeviceControls media={media} />
      <label className="flex items-center justify-center gap-3 text-xs text-slate-600">
        Microphone activity <meter ref={meter} className="w-32" min={0} max={1} />
      </label>
      {meterError && <p role="alert">Activity meter unavailable.</p>}
    </section>
  )
}

export function DeviceControls({ media }: { media: LocalMedia }) {
  const { camera, mic } = media
  return (
    <>
      {" "}
      <div className="flex flex-wrap justify-center gap-3">
        <Button disabled={!mic.track && !mic.error} aria-pressed={mic.enabled} onClick={mic.toggle}>
          {mic.enabled ? <Mic size={17} /> : <MicOff size={17} />}
          {mic.error ? "Retry microphone" : mic.enabled ? "Mute microphone" : "Unmute microphone"}
        </Button>
        <Button
          disabled={!camera.track && !camera.error}
          aria-pressed={camera.enabled}
          onClick={camera.toggle}
        >
          {camera.enabled ? <Camera size={17} /> : <CameraOff size={17} />}
          {camera.error ? "Retry camera" : camera.enabled ? "Turn camera off" : "Turn camera on"}
        </Button>
      </div>
      {[camera.error, mic.error].map(
        (message) =>
          message && (
            <p role="alert" key={message} className="text-sm text-amber-800">
              {message}
            </p>
          ),
      )}
    </>
  )
}
