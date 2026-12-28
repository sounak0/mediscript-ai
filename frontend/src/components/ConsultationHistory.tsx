import { labels } from "@/features/clinicalNotes"
import { useState } from "react"
import { useQuery } from "@tanstack/react-query"
import { Download } from "lucide-react"
import { Link } from "react-router-dom"
import { Button } from "@/components/ui/button"
import { api, type Account, type VisitPage } from "@/services/api"
import { duration } from "@/utils/duration"

type RecordRow = {
  consultation_id: string
  patient_name: string
  doctor_name: string
  started_at: string
  duration_seconds: number
  status: "APPROVED" | "DRAFT" | "UNDER_REVIEW" | null
}

export function ConsultationHistory({ user, timezone }: { user: Account; timezone?: string }) {
  const doctor = user.role === "DOCTOR"
  const [selected, setSelected] = useState("")
  const [page, setPage] = useState(1)
  const [filters, setFilters] = useState({ search: "", date: "" })
  const params = new URLSearchParams({ page: String(page) })
  if (filters.search) params.set("search", filters.search)
  if (filters.date) params.set("date", filters.date)
  const { data, isError, refetch } = useQuery({
    queryKey: ["visits", user.id, "history", filters, page],
    queryFn: ({ signal }) => api<VisitPage<RecordRow>>("/history?" + params, { signal }),
    refetchInterval: doctor ? false : 15000,
    staleTime: 3000,
  })
  return (
    <div className="space-y-4">
      {doctor && (
        <form
          className="flex flex-wrap items-end gap-3"
          onSubmit={(event) => {
            event.preventDefault()
            const fields = new FormData(event.currentTarget)
            setFilters({
              search: String(fields.get("search")).trim(),
              date: String(fields.get("date")),
            })
            setPage(1)
          }}
          onReset={() => {
            setFilters({ search: "", date: "" })
            setPage(1)
          }}
        >
          <label className="grid gap-1.5 text-sm font-medium">
            Patient name
            <input
              name="search"
              type="search"
              placeholder="Search patients"
              maxLength={150}
              className="rounded-lg border bg-white px-3 py-2"
            />
          </label>
          <label className="grid gap-1.5 text-sm font-medium">
            Consultation date
            <input name="date" type="date" className="rounded-lg border bg-white px-3 py-2" />
          </label>
          <Button type="submit">Apply filters</Button>
          <button className="p-2 text-sm text-primary" type="reset">
            Clear
          </button>
        </form>
      )}
      {isError ? (
        <p role="alert">
          Unable to load history. <Button onClick={() => refetch()}>Retry</Button>
        </p>
      ) : !data ? (
        <div aria-label="Loading history" className="panel h-36 animate-pulse" />
      ) : (
        <>
          {!data.items.length ? (
            <p className="panel p-6 text-slate-600">
              {doctor ? "No consultations found." : "No approved summaries yet."}
            </p>
          ) : (
            <div className="panel divide-y divide-slate-200">
              {data.items.map((row) => {
                const id = row.consultation_id
                const approved = row.status === "APPROVED"
                return (
                  <div key={id}>
                    <div className="flex flex-wrap items-center gap-4 p-5">
                      <div className="mr-auto">
                        <h3 className="font-semibold">
                          {doctor ? row.patient_name : row.doctor_name}
                        </h3>
                        <p className="mt-1 text-sm text-slate-500">
                          {new Date(row.started_at).toLocaleString("en-GB", {
                            dateStyle: "medium",
                            timeStyle: "short",
                            timeZone: timezone,
                          })}{" "}
                          · {duration(row.duration_seconds)}
                        </p>
                      </div>
                      <span
                        className={
                          "rounded-full px-3 py-1 text-xs font-semibold " +
                          (approved ? "bg-teal-50 text-teal-800" : "bg-amber-50 text-amber-800")
                        }
                      >
                        {approved
                          ? "Approved"
                          : row.status === "UNDER_REVIEW"
                            ? "Under review"
                            : row.status === "DRAFT"
                              ? "Draft"
                              : "Awaiting notes"}
                      </span>
                      <div className="flex items-center gap-4 text-sm font-medium text-primary">
                        {doctor ? (
                          <Link to={"/review/" + id}>View record</Link>
                        ) : (
                          <button
                            aria-expanded={selected === id}
                            onClick={() => setSelected(selected === id ? "" : id)}
                          >
                            {selected === id ? "Hide summary" : "View summary"}
                          </button>
                        )}
                        {approved && (
                          <a
                            className="flex items-center gap-1"
                            href={
                              import.meta.env.VITE_API_URL +
                              "/api/consultations/" +
                              id +
                              "/summary.pdf"
                            }
                          >
                            <Download size={16} />
                            Download PDF
                          </a>
                        )}
                      </div>
                    </div>
                    {!doctor && selected === id && (
                      <PatientSummary userId={user.id} selected={id} />
                    )}
                  </div>
                )
              })}
            </div>
          )}
          {(page > 1 || data.total > data.page_size) && (
            <div className="flex items-center justify-end gap-3">
              <Button disabled={page === 1} onClick={() => setPage(page - 1)}>
                Previous
              </Button>
              <span>Page {page}</span>
              <Button
                disabled={page * data.page_size >= data.total}
                onClick={() => setPage(page + 1)}
              >
                Next
              </Button>
            </div>
          )}
        </>
      )}
    </div>
  )
}

type SharedField = { state: string; value: string }

function PatientSummary({ userId, selected }: { userId: string; selected: string }) {
  const summary = useQuery({
    queryKey: ["summary", userId, selected],
    queryFn: ({ signal }) =>
      api<{
        approved_at: string
        content: Record<string, SharedField>
      }>("/consultations/" + selected + "/summary", { signal }),

    gcTime: 0,
  })
  function value(item: SharedField) {
    return item.state === "DENIED"
      ? "Denied"
      : item.state === "UNCERTAIN"
        ? "Uncertain · " + item.value
        : item.value
  }
  return summary.data ? (
    <article className="space-y-4 break-words bg-slate-50 p-6">
      <strong>Approved · {new Date(summary.data.approved_at).toLocaleDateString()}</strong>
      {Object.entries(summary.data.content).map(([name, entry]) => (
        <div key={name}>
          <h3 className="font-semibold capitalize text-primary">
            {labels[name as keyof typeof labels]}
          </h3>
          <p className="whitespace-pre-wrap">{value(entry)}</p>
        </div>
      ))}
    </article>
  ) : summary.isError ? (
    <p role="alert">Unable to open this summary.</p>
  ) : (
    <p>Loading summary…</p>
  )
}
