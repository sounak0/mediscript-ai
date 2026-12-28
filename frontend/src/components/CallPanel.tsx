import { useAudioFeed } from "@/hooks/useAudioFeed"
import { useEffect, useRef, useState } from "react"
import { useMutation, useQuery } from "@tanstack/react-query"
import { useNavigate } from "react-router-dom"
import { PhoneOff, VideoOff, Clock3 } from "lucide-react"
import { api, client, type Room, type Patient } from "@/services/api"
import { useCall } from "@/hooks/useCall"
import { DeviceControls, DevicePreview } from "./DevicePreview"
import { Button } from "./ui/button"
import { refreshVisits } from "./RoomAction"

function Timer({ start }: { start: string }) {
  const [now, setNow] = useState(Date.now)
  useEffect(() => {
    const handle = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(handle)
  }, [])
  const seconds = Math.max(0, Math.floor((now - Date.parse(start)) / 1000))
  return (
    <span className="flex items-center gap-1.5 text-sm tabular-nums">
      <Clock3 size={15} />
      {String(Math.floor(seconds / 60)).padStart(2, "0")}:{String(seconds % 60).padStart(2, "0")}
    </span>
  )
}

export function VisitInfo({
  room,
  doctor,
  userId,
}: {
  room: Room
  doctor: boolean
  userId: string
}) {
  const visit = room.appointment
  const profile = useQuery({
    queryKey: ["patient", userId, visit.patient.id],
    queryFn: ({ signal }) => api<Patient>("/patients/" + visit.patient.id, { signal }),
    enabled: doctor,
  })
  return (
    <section className="panel space-y-4 p-6">
      <div>
        <p className="text-xs font-medium text-slate-500">{doctor ? "Patient" : "Your doctor"}</p>
        <h2 className="mt-1 text-xl font-semibold">
          {doctor ? visit.patient.full_name : visit.doctor.full_name}
        </h2>
        {doctor ? (
          profile.data ? (
            <p className="mt-1 text-sm text-slate-600">
              {profile.data.gender} · Blood group {profile.data.blood_group}
            </p>
          ) : (
            profile.isError && <p>Patient details unavailable.</p>
          )
        ) : (
          <p>{visit.doctor.specialization}</p>
        )}
      </div>
      <div className="border-t border-slate-200 pt-4">
        <p className="text-xs font-medium text-slate-500">Reason for consultation</p>
        <p className="mt-1 font-medium">{visit.reason_for_visit}</p>
      </div>
    </section>
  )
}

export function CallPanel({
  room,
  doctor,
  allowCapture,
  notesDirty,
}: {
  room: Room
  doctor: boolean
  allowCapture: boolean
  notesDirty: boolean
}) {
  const navigate = useNavigate()
  const exiting = useRef(false)
  function exit() {
    if (exiting.current) return
    exiting.current = true
    if (doctor) {
      void client.invalidateQueries({ queryKey: ["room"] })
      refreshVisits()
      return
    }
    navigate("/patient", { replace: true })
    client.removeQueries({ queryKey: ["room"] })
    refreshVisits()
  }
  const active = room.status === "IN_PROGRESS"
  const call = useCall(room.id, doctor, active, exit)
  const local = useRef<HTMLVideoElement>(null)
  const remote = useRef<HTMLVideoElement>(null)
  const [blocked, setBlocked] = useState(false)
  const end = useMutation({
    mutationFn: () => api<Room>("/consultations/" + room.id + "/end", { method: "POST" }),
    onSuccess: exit,
  })
  const capture = allowCapture && active && call.status === "Connected"
  const { stats, error } = useAudioFeed(room.id, capture ? call.localMic : undefined)
  useEffect(() => {
    const video = local.current
    if (!video) return
    video.srcObject = call.camera.track ? new MediaStream([call.camera.track]) : null
    return () => {
      video.srcObject = null
    }
  }, [active, call.camera.track])
  useEffect(() => {
    const video = remote.current
    if (!video) return
    video.srcObject = call.remote ?? null
    if (call.remote)
      void video
        .play()
        .then(() => setBlocked(false))
        .catch(() => setBlocked(true))
    return () => {
      video.srcObject = null
    }
  }, [active, call.remote])
  if (!active) return <DevicePreview media={call} />
  const name = doctor ? room.appointment.patient.full_name : room.appointment.doctor.full_name
  return (
    <section className="panel overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-3 p-4">
        <h2 className="text-base font-semibold">{name}</h2>
        <div className="flex items-center gap-4">
          <span
            role="status"
            className="rounded-full bg-teal-50 px-3 py-1 text-xs font-semibold text-primary"
          >
            {call.status}
          </span>
          {room.started_at && <Timer start={room.started_at} />}
        </div>
      </div>
      <div className="relative aspect-[4/3] bg-slate-950 text-white">
        <video
          aria-label="Remote video"
          ref={remote}
          className="size-full object-contain"
          autoPlay
          playsInline
        />
        {!call.remote && (
          <div className="absolute inset-0 grid place-content-center justify-items-center gap-3 text-slate-300">
            <VideoOff />
            {call.status}
          </div>
        )}
        {blocked && call.remote && (
          <Button
            className="absolute top-1/2 left-1/2 -translate-x-1/2 text-slate-900"
            onClick={() =>
              void remote.current
                ?.play()
                .then(() => setBlocked(false))
                .catch(() => setBlocked(true))
            }
          >
            Play call audio and video
          </Button>
        )}
        <div className="absolute right-4 bottom-4 aspect-[4/3] w-1/4 overflow-hidden rounded-xl border border-white/50 bg-slate-800 shadow-md">
          <video
            aria-label="Self preview"
            muted
            autoPlay
            playsInline
            ref={local}
            className="size-full -scale-x-100 object-cover"
          />
          {!call.camera.enabled && (
            <div className="absolute inset-0 grid place-content-center">
              <VideoOff size={18} />
            </div>
          )}
          <span className="absolute bottom-1 left-2 text-xs">You</span>
        </div>
      </div>
      <div className="space-y-3 p-4 text-center">
        <DeviceControls media={call} />
        {capture && error && (
          <p role="alert" className="text-amber-800">
            Speech audio unavailable. The video call can continue.
          </p>
        )}
        {import.meta.env.DEV && capture && stats && (
          <div
            data-testid="audio-stats"
            className="flex flex-wrap items-center justify-center gap-3 rounded-lg bg-slate-50 p-2 text-xs tabular-nums text-slate-600"
          >
            <span>{stats.role}</span>
            <meter aria-label="Local speech audio activity" min={0} max={1} value={stats.level} />
            <span>Received {stats.received}</span>
            <span>Queue {stats.depth}</span>
            <span>Dropped {stats.dropped}</span>
          </div>
        )}
        <Button
          className="border-red-700 bg-red-700 text-white hover:bg-red-800"
          disabled={end.isPending || (doctor && notesDirty)}
          title={doctor && notesDirty ? "Save or resolve notes before ending" : undefined}
          onClick={() => (doctor ? end.mutate() : exit())}
        >
          <PhoneOff size={16} />
          {doctor ? "End consultation" : "Leave call"}
        </Button>
        {end.isError && (
          <p role="alert" className="text-red-700">
            Could not end the consultation. Try again.
          </p>
        )}
      </div>
    </section>
  )
}
