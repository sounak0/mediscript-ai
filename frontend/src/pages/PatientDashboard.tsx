import { ConsultationHistory } from "@/components/ConsultationHistory"
import { useState } from "react"
import { useQuery } from "@tanstack/react-query"
import { CalendarDays, Clock3, Stethoscope } from "lucide-react"
import { api, statuses, type Account, type VisitPage, type Appointment } from "@/services/api"
import { Button } from "@/components/ui/button"
import { Brand } from "@/components/Brand"
import { RoomAction } from "@/components/RoomAction"
import { Logout } from "@/layouts/DoctorLayout"

export function PatientDashboard({ user }: { user: Account }) {
  const [page, setPage] = useState(1)
  const { data, isError, refetch } = useQuery({
    queryKey: ["visits", user.id, page],
    queryFn: ({ signal }) =>
      api<VisitPage<Appointment>>("/appointments?active_only=true&page_size=8&page=" + page, {
        signal,
      }),
    refetchInterval: 10000,
    staleTime: 3000,
  })
  return (
    <>
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-5xl items-center justify-between px-5 py-4">
          <Brand />
          <Logout />
        </div>
      </header>
      <main className="mx-auto max-w-5xl px-5 py-10">
        <h1 className="text-2xl font-bold tracking-tight">Welcome, {user.full_name}</h1>
        <h2 className="mb-4 mt-9 text-lg font-semibold">Upcoming appointments</h2>
        {isError ? (
          <div role="alert">
            Unable to load appointments. <Button onClick={() => refetch()}>Retry</Button>
          </div>
        ) : !data ? (
          <div className="panel h-44 animate-pulse" />
        ) : !data.items.length ? (
          <p className="panel p-8">No upcoming appointments.</p>
        ) : (
          <div className="space-y-4">
            {data.items.map((visit) => {
              const start = new Date(visit.scheduled_start)
              const end = new Date(visit.scheduled_end)
              return (
                <article
                  key={visit.id}
                  className="panel flex flex-wrap items-center justify-between gap-6 p-6"
                >
                  <div className="space-y-5">
                    <div className="flex items-center gap-3">
                      <Stethoscope className="size-11 rounded-xl bg-teal-50 p-2.5 text-primary" />
                      <div>
                        <h3 className="text-lg font-semibold">{visit.doctor.full_name}</h3>
                        <p className="text-slate-500">{visit.doctor.specialization}</p>
                      </div>
                    </div>
                    <div className="flex flex-wrap items-center gap-3 font-medium">
                      <CalendarDays size={17} className="text-primary" />
                      {start.toLocaleDateString("en-US", { dateStyle: "full" })}
                      <Clock3 size={17} className="text-primary" />
                      {start.toLocaleTimeString("en-US", { timeStyle: "short" })} –{" "}
                      {end.toLocaleTimeString("en-US", {
                        hour: "numeric",
                        minute: "2-digit",
                        timeZoneName: "short",
                      })}
                    </div>
                    <p>
                      <span className="text-slate-500">Reason for consultation · </span>
                      {visit.reason_for_visit}
                    </p>
                  </div>
                  <div className="flex flex-col items-start gap-4 sm:items-end">
                    <span className="rounded-full bg-teal-50 px-3 py-1 text-xs font-semibold text-primary">
                      {statuses[visit.status]}
                    </span>
                    <RoomAction visit={visit} />
                  </div>
                </article>
              )
            })}
            {data.total > data.page_size && (
              <div className="flex justify-end gap-3">
                <Button disabled={page === 1} onClick={() => setPage(page - 1)}>
                  Previous
                </Button>
                <Button
                  disabled={page * data.page_size >= data.total}
                  onClick={() => setPage(page + 1)}
                >
                  Next
                </Button>
              </div>
            )}
            <p className="text-sm text-slate-500">
              Joining opens a private camera and microphone preview. You can continue without device
              access.
            </p>
          </div>
        )}
        <section className="mt-9 space-y-3">
          <h2 className="text-lg font-semibold">Approved consultation summaries</h2>
          <ConsultationHistory user={user} />
        </section>
      </main>
    </>
  )
}
