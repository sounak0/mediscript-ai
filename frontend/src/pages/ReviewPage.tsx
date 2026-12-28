import { useEffect, useState } from "react"
import { Link } from "react-router-dom"
import { Brand } from "@/components/Brand"
import { LiveTranscript } from "@/components/LiveTranscript"
import type { Room } from "@/services/api"

import { duration } from "@/utils/duration"

function ReviewTimer() {
  const [seconds, setSeconds] = useState(0)
  useEffect(() => {
    const timer = window.setInterval(() => {
      if (!document.hidden) setSeconds((value) => value + 1)
    }, 1000)
    return () => window.clearInterval(timer)
  }, [])
  return <span>Review session · {duration(seconds)}</span>
}

export function ReviewPage({ room }: { room: Room }) {
  const [dirty, setDirty] = useState(false)
  const elapsed = (Date.parse(room.ended_at!) - Date.parse(room.started_at!)) / 1000
  return (
    <main className="mx-auto max-w-7xl space-y-6 px-5 py-6">
      <header className="flex items-center justify-between">
        <Brand />
        {!dirty && (
          <Link to="/doctor" className="text-sm font-medium text-primary">
            Back to dashboard
          </Link>
        )}
      </header>
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold">Consultation review</h1>
          <p className="mt-1 text-slate-600">
            {room.appointment.patient.full_name} · {room.appointment.reason_for_visit}
          </p>
        </div>
        <div className="flex gap-4 rounded-lg border border-slate-200 bg-white px-4 py-3 text-sm tabular-nums">
          <span>Consultation · {duration(elapsed)}</span>
          {room.appointment.status !== "COMPLETED" && <ReviewTimer />}
        </div>
      </div>
      <LiveTranscript id={room.id} consent={false} review onDirty={setDirty}>
        {null}
      </LiveTranscript>
    </main>
  )
}
