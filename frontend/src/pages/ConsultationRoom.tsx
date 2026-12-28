import { ReviewPage } from "./ReviewPage"
import { LiveTranscript } from "@/components/LiveTranscript"
import { useEffect, useState } from "react"
import { useMutation, useQuery } from "@tanstack/react-query"
import { Link, Navigate, useNavigate } from "react-router-dom"
import { Clock3, FileCheck2, ShieldCheck, Stethoscope } from "lucide-react"
import { api, client, ResourceUnavailable, type Account, type Room } from "@/services/api"
import { Brand } from "@/components/Brand"
import { Button } from "@/components/ui/button"
import { CallPanel, VisitInfo } from "@/components/CallPanel"
import { RoomAction, refreshVisits } from "@/components/RoomAction"

export function ConsultationRoom({
  id,
  user,
  waiting: waitingPath,
  review,
}: {
  id: string
  user: Account
  waiting: boolean
  review: boolean
}) {
  const navigate = useNavigate()
  const [notesDirty, setNotesDirty] = useState(false)
  const doctor = user.role === "DOCTOR"
  const home = doctor ? "/doctor" : "/patient"
  const key = ["room", user.id, id]
  const endpoint = "/consultations/" + id
  const { data, isError, refetch } = useQuery({
    queryKey: key,
    queryFn: async ({ signal }) => {
      try {
        return await api<Room>(endpoint, { signal })
      } catch (error) {
        // Replace cached room data on denied access so capture stops immediately.
        if (error instanceof ResourceUnavailable) return null
        throw error
      }
    },
    gcTime: 0,
    staleTime: 0,
    refetchInterval: (query) =>
      query.state.data === null || query.state.data?.status === "ENDED" ? false : 3000,
    refetchIntervalInBackground: true,
  })
  const consent = useMutation({
    mutationFn: (granted: boolean) =>
      api<Room>(endpoint + "/consent", { method: "POST", body: JSON.stringify({ granted }) }),
    onSuccess: async (result) => {
      await client.cancelQueries({ queryKey: key })
      client.setQueryData(key, result)
    },
  })
  const leave = useMutation({
    mutationFn: () => api<void>(endpoint + "/leave", { method: "POST" }),
    onSuccess: () => {
      navigate(home, { replace: true })
      client.removeQueries({ queryKey: key })
      refreshVisits()
    },
    onError: () => void refetch(),
  })
  const waiting = data?.status === "WAITING"
  useEffect(() => {
    if (data?.status === "IN_PROGRESS" && waitingPath)
      navigate("/consultation/" + id, { replace: true })
    if (waiting && !waitingPath) navigate("/waiting/" + id, { replace: true })
    if (data?.status === "ENDED") refreshVisits()
  }, [data?.status, waitingPath, waiting, id, navigate])
  if (!data)
    return (
      <main className="panel mx-auto mt-20 max-w-lg space-y-5 p-8">
        <Brand />
        {isError || data === null ? (
          <>
            <p role="alert">Room unavailable. Check your connection or appointment.</p>
            <Button onClick={() => refetch()}>Retry</Button>{" "}
            <Link to={home}>Return to dashboard</Link>
          </>
        ) : (
          <p>Checking consultation status…</p>
        )}
      </main>
    )
  const visit = data.appointment
  if (data.status === "ENDED" && doctor)
    return review ? <ReviewPage room={data} /> : <Navigate replace to={"/review/" + id} />
  if (review) return <Navigate replace to={"/consultation/" + id} />
  if (data.status === "ENDED" || !["WAITING", "IN_PROGRESS"].includes(visit.status))
    return <Navigate replace to={home} />
  return (
    <>
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-3 px-5 py-5">
          <Brand />
          {waiting && !doctor ? (
            <Button
              className="text-red-700"
              disabled={leave.isPending || consent.isPending}
              onClick={() => leave.mutate()}
            >
              Leave waiting room
            </Button>
          ) : waiting ? (
            <Button asChild>
              <Link to={home}>Back to dashboard</Link>
            </Button>
          ) : (
            <span className="font-medium text-primary">Consultation in progress</span>
          )}
        </div>
      </header>
      <main className="mx-auto max-w-6xl space-y-6 px-5 py-9">
        <h1 className="text-2xl font-bold tracking-tight">
          {waiting ? "Waiting room" : "Consultation workspace"}
        </h1>
        {isError && <p role="alert">Unable to refresh consultation status. Retrying…</p>}
        {leave.isError && (
          <p role="alert" className="text-red-700">
            Couldn't leave the room. Please retry.
          </p>
        )}
        <div className="grid items-start gap-5 lg:grid-cols-[1.5fr_1fr]">
          <div className="space-y-5">
            {waiting && (
              <section className="panel space-y-5 p-6">
                <div className="flex items-center gap-3">
                  <Stethoscope className="size-11 rounded-xl bg-teal-50 p-2.5 text-primary" />
                  <div>
                    <h2 className="text-lg font-semibold">
                      {doctor ? visit.patient.full_name : visit.doctor.full_name}
                    </h2>
                    <p className="text-slate-500">
                      {doctor ? visit.reason_for_visit : visit.doctor.specialization}
                    </p>
                  </div>
                </div>
                <p
                  role="status"
                  className="flex items-center gap-2 rounded-lg bg-teal-50 p-3 font-medium text-primary"
                >
                  <Clock3 size={18} />
                  {waiting
                    ? doctor
                      ? "Patient is waiting"
                      : "Waiting for your doctor to start the consultation"
                    : "Consultation in progress"}
                </p>
                {waiting && doctor && (
                  <RoomAction doctor visit={{ ...visit, consultation_id: id }} />
                )}
              </section>
            )}
            {(!waiting || !doctor) && (
              <CallPanel
                key={id}
                room={data}
                doctor={doctor}
                notesDirty={notesDirty}
                allowCapture={
                  data.both_consented && !isError && !(consent.isPending && !consent.variables)
                }
              />
            )}
          </div>
          <div className="space-y-5">
            {!waiting &&
              (doctor ? (
                <LiveTranscript
                  key={id}
                  id={id}
                  consent={data.both_consented}
                  onDirty={setNotesDirty}
                >
                  <VisitInfo room={data} doctor userId={user.id} />
                </LiveTranscript>
              ) : (
                <VisitInfo room={data} doctor={false} userId={user.id} />
              ))}
            <section className="panel space-y-5 p-6">
              <h2 className="flex items-center gap-2 text-lg font-semibold">
                <FileCheck2 className="text-primary" size={21} />
                AI transcription
              </h2>
              <p className="leading-6 text-slate-600">
                If both participants agree, the conversation may be transcribed to prepare
                documentation for doctor review. You can decline or withdraw at any time and still
                have your consultation.
              </p>
              <p className="rounded-lg bg-slate-50 p-3 text-sm leading-6 text-slate-600">
                Use fictional data only. When the doctor starts the call, enabled audio and video
                are shared with the other participant. Only with both permissions, microphone audio
                is transcribed locally. Audio stays in temporary memory. Finalized synthetic
                transcript text is sent automatically during and after the call to the configured AI
                provider and may go to NVIDIA if Groq reaches its limit. Withdrawal stops new
                transcription and keeps finalized text.
              </p>
              <div className="space-y-2 border-t border-slate-200 pt-4" aria-live="polite">
                <p className="font-medium">
                  Your choice ·{" "}
                  {data.my_consent === null
                    ? "Not decided"
                    : data.my_consent
                      ? "Accepted"
                      : "Not granted"}
                </p>
                <p className="flex items-center gap-2 text-sm text-primary">
                  <ShieldCheck size={17} />
                  {data.both_consented
                    ? "Both participants have consented"
                    : "Transcription not authorized"}
                </p>
              </div>
              <fieldset
                disabled={consent.isPending || leave.isPending}
                className="flex flex-wrap gap-3"
              >
                {data.my_consent !== true && (
                  <Button
                    className="bg-primary text-white hover:bg-teal-800"
                    onClick={() => consent.mutate(true)}
                  >
                    Accept
                  </Button>
                )}
                {data.my_consent !== false && (
                  <Button onClick={() => consent.mutate(false)}>
                    {data.my_consent ? "Withdraw consent" : "Decline"}
                  </Button>
                )}
              </fieldset>
              {consent.isError && (
                <p role="alert" className="text-red-700">
                  Your decision could not be saved. Please retry.
                </p>
              )}
              {waiting && !doctor && (
                <p className="text-xs leading-5 text-slate-500">
                  Leaving the waiting room withdraws your permission.
                </p>
              )}
            </section>
          </div>
        </div>
      </main>
    </>
  )
}
