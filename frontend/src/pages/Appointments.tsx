import { Link } from "react-router-dom"
import { useEffect, useMemo, useState } from "react"
import { useQuery } from "@tanstack/react-query"
import { CalendarX2, ChevronLeft, ChevronRight, Search } from "lucide-react"
import { RoomAction } from "@/components/RoomAction"
import { PatientDrawer } from "@/components/PatientDrawer"
import { Button } from "@/components/ui/button"
import { api, statuses, type VisitPage, type Summary, type Visit } from "@/services/api"

const colors = {
  UNDER_REVIEW: "bg-indigo-50 text-indigo-800",
  COMPLETED: "bg-emerald-50 text-emerald-700",
  WAITING: "bg-amber-50 text-amber-800",
  SCHEDULED: "bg-blue-50 text-blue-700",
  IN_PROGRESS: "bg-teal-50 text-teal-700",
  CANCELLED: "bg-slate-100 text-slate-600",
}
const pageSize = 8

export function Appointments({
  dashboard,
  summary,
  userId,
}: {
  dashboard: boolean
  summary: Summary
  userId: string
}) {
  const [date, setDate] = useState(dashboard ? summary.today : "")
  const [status, setStatus] = useState("")
  const [input, setInput] = useState("")
  const [search, setSearch] = useState("")
  const [page, setPage] = useState(1)
  const [selected, select] = useState<Visit | null>(null)
  useEffect(() => {
    if (input.trim() === search) return
    const timer = setTimeout(() => {
      setSearch(input.trim())
      setPage(1)
    }, 250)
    return () => clearTimeout(timer)
  }, [input, search])
  const params = new URLSearchParams({
    page: String(page),
    page_size: String(pageSize),
    demographics: "true",
  })
  if (date) params.set("date", date)
  if (status) params.set("status", status)
  if (search) params.set("search", search)
  const { data, isError, refetch } = useQuery({
    queryKey: ["visits", userId, params.toString()],
    queryFn: ({ signal }) => api<VisitPage>("/appointments?" + params, { signal }),
    refetchInterval: 5000,
    staleTime: 3000,
  })
  const { clock, day } = useMemo(() => {
    const timeZone = summary.timezone
    const clock = new Intl.DateTimeFormat("en-US", { hour: "numeric", minute: "2-digit", timeZone })
    const day = new Intl.DateTimeFormat("en-US", {
      month: "short",
      day: "numeric",
      year: "numeric",
      timeZone,
    })
    return { clock, day }
  }, [summary.timezone])
  const pages = Math.ceil((data?.total ?? 0) / pageSize)
  return (
    <section className="panel overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-4 p-5">
        <h2 className="text-lg font-semibold tracking-tight">
          {date === summary.today
            ? "Today's appointments"
            : date
              ? "Appointments"
              : "All appointments"}
        </h2>
        <div className="flex flex-wrap gap-2">
          <label className="relative">
            <Search size={16} className="field-icon" />
            <input
              type="search"
              className="field w-52 pl-9"
              aria-label="Patient search"
              placeholder="Search patients"
              maxLength={150}
              value={input}
              onChange={(e) => setInput(e.target.value)}
            />
          </label>
          <input
            type="date"
            aria-label="Appointment date"
            className="field"
            value={date}
            onChange={(e) => {
              setDate(e.target.value)
              setPage(1)
            }}
          />
          <select
            className="field"
            aria-label="Status"
            value={status}
            onChange={(e) => {
              setStatus(e.target.value)
              setPage(1)
            }}
          >
            <option value="">All statuses</option>
            {Object.entries(statuses).map(([key, label]) => (
              <option key={key} value={key}>
                {label}
              </option>
            ))}
          </select>
        </div>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="border-y border-slate-200 bg-slate-50">
            <tr>
              {["Time", "Patient", "Age / Gender", "Reason for visit", "Status", "Action"].map(
                (label) => (
                  <th key={label}>{label}</th>
                ),
              )}
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {!data &&
              !isError &&
              Array.from({ length: 5 }, (_, i) => (
                <tr key={i}>
                  <td colSpan={6}>
                    <div className="h-7 animate-pulse rounded-md bg-slate-100" />
                  </td>
                </tr>
              ))}
            {data?.items.map((visit) => {
              const start = new Date(visit.scheduled_start)
              return (
                <tr key={visit.id} className="hover:bg-slate-50/80">
                  <td className="whitespace-nowrap font-medium">
                    {clock.format(start)}
                    {!date && (
                      <div className="text-xs font-normal text-slate-500">{day.format(start)}</div>
                    )}
                  </td>
                  <td className="font-semibold whitespace-nowrap">{visit.patient.full_name}</td>
                  <td className="text-slate-600">
                    {visit.age} / {visit.gender}
                  </td>
                  <td className="text-slate-600">{visit.reason_for_visit}</td>
                  <td>
                    <span
                      className={
                        "inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium whitespace-nowrap " +
                        colors[visit.status]
                      }
                    >
                      <span className="size-1.5 rounded-full bg-current" />
                      {visit.status === "WAITING" && visit.consultation_id ? (
                        <Link className="underline" to={"/waiting/" + visit.consultation_id}>
                          Waiting
                        </Link>
                      ) : (
                        statuses[visit.status]
                      )}
                    </span>
                  </td>
                  <td>
                    {visit.consultation_id &&
                      (visit.status === "UNDER_REVIEW" || visit.status === "COMPLETED" ? (
                        <Link
                          className="text-xs font-semibold text-primary hover:underline"
                          to={"/review/" + visit.consultation_id}
                        >
                          {visit.status === "COMPLETED" ? "View approved notes" : "Review notes"}
                        </Link>
                      ) : (
                        <RoomAction visit={visit} doctor />
                      ))}
                    <button
                      onClick={() => select(visit)}
                      className="flex items-center gap-1 font-semibold whitespace-nowrap text-primary hover:underline"
                    >
                      View details
                      <ChevronRight size={15} />
                    </button>
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      {isError ? (
        <div role="alert" className="p-10 text-center">
          Couldn’t load appointments. <Button onClick={() => refetch()}>Retry</Button>
        </div>
      ) : data && !data.items.length ? (
        <div className="space-y-3 py-14 text-center">
          <CalendarX2 className="mx-auto text-slate-400" />
          <h3 className="font-semibold">No appointments found</h3>
          <Button
            onClick={() => {
              setInput("")
              setSearch("")
              setDate("")
              setStatus("")
              setPage(1)
            }}
          >
            Clear filters
          </Button>
        </div>
      ) : (
        data && (
          <footer className="flex flex-wrap items-center justify-between gap-4 border-t border-slate-200 p-4 text-sm text-slate-500">
            <span>
              Showing {(page - 1) * pageSize + 1}–{(page - 1) * pageSize + data.items.length} of{" "}
              {data.total} appointments
            </span>
            <div className="flex items-center gap-3">
              <Button
                className="p-2"
                aria-label="Previous page"
                disabled={page === 1}
                onClick={() => setPage(page - 1)}
              >
                <ChevronLeft size={16} />
              </Button>
              Page {page} of {pages}
              <Button
                className="p-2"
                aria-label="Next page"
                disabled={page >= pages}
                onClick={() => setPage(page + 1)}
              >
                <ChevronRight size={16} />
              </Button>
            </div>
          </footer>
        )
      )}
      {selected && (
        <PatientDrawer
          userId={userId}
          visit={selected}
          close={() => select(null)}
          when={
            day.format(new Date(selected.scheduled_start)) +
            " · " +
            clock.format(new Date(selected.scheduled_start)) +
            " – " +
            clock.format(new Date(selected.scheduled_end))
          }
        />
      )}
    </section>
  )
}
