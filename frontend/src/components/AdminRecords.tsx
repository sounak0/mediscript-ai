import type { VisitPage } from "@/services/api"
import { Link } from "react-router-dom"
import { ArrowUpDown, ArrowUp, ArrowDown, ChevronRight } from "lucide-react"
import type { Filters, Options, Row } from "@/services/admin"
import { Button } from "./ui/button"
import { duration } from "@/utils/duration"
type Section = "overview" | "consultations" | "doctors" | "patients"
const labels: Record<string, string> = {
  id: "Consultation ID",
  date: "Date & time",
  doctor: "Doctor",
  patient: "Patient",
  reason: "Reason",
  duration: "Duration",
  status: "Status",
  notes: "Documentation",
  name: "Name",
  total: "Consultations",
  last: "Last consultation",
  specialization: "Specialization",
  qualification: "Qualification",
  registration_number: "Registration",
  experience_years: "Years in practice",
  documentation: "Avg. documentation",
  phone: "Phone",
  gender: "Gender",
  blood_group: "Blood group",
  date_of_birth: "Date of birth",
}
export const states: Record<string, string> = {
  WAITING: "Waiting",
  IN_PROGRESS: "Ongoing",
  ENDED: "Completed",
  DRAFT: "Draft",
  UNDER_REVIEW: "Under review",
  APPROVED: "Approved",
}
export function formatDate(value: string, timezone: string) {
  return new Date(value).toLocaleString("en-GB", {
    timeZone: timezone,
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  })
}
export function interval(value: number | null) {
  return value == null ? "—" : duration(Math.round(value))
}
export function cell(key: string, value: Row[string], timezone: string) {
  if (value == null) return key === "notes" ? "Not started" : "—"
  if (key === "date" || key === "last") return formatDate(String(value), timezone)
  if (key === "duration" || key === "documentation") return interval(Number(value))
  if (key === "id")
    return (
      <span className="font-mono text-xs" title={String(value)}>
        {String(value).slice(0, 8)}
      </span>
    )
  if (key === "status" || key === "notes")
    return (
      <span
        className={
          "rounded-full px-2.5 py-1 text-xs font-medium " +
          (["ENDED", "APPROVED"].includes(String(value))
            ? "bg-teal-50 text-teal-800"
            : value === "IN_PROGRESS"
              ? "bg-blue-50 text-blue-800"
              : "bg-amber-50 text-amber-800")
        }
      >
        {states[value]}
      </span>
    )
  return value
}

export function Feedback({ retry }: { retry?: () => void }) {
  return retry ? (
    <div role="alert" className="panel p-6">
      Unable to load records. <Button onClick={retry}>Retry</Button>
    </div>
  ) : (
    <p role="status" className="panel p-6">
      Loading records…
    </p>
  )
}

type Props = { options: Options; filters: Filters }
type Update = (values: Filters) => void

export function Records({
  options,
  items,
  section = "consultations",
  filters,
  update,
  history,
}: { items: Row[]; section?: Section; update?: Update; history?: (row: Row) => void } & Props) {
  const rooms = section === "consultations"
  const keys = !update
    ? ["date", "doctor", "patient", "duration", "status"]
    : rooms
      ? ["id", "date", "doctor", "patient", "reason", "duration", "status", "notes"]
      : section === "doctors"
        ? [
            "name",
            "specialization",
            "total",
            "duration",
            "documentation",
            "qualification",
            "experience_years",
            "registration_number",
          ]
        : ["name", "total", "last", "date_of_birth", "gender", "phone", "blood_group"]
  if (!options.reviewer && section === "patients") keys.unshift("id")
  const columns = keys.filter((key) => key in items[0])
  const action = !rooms || options.reviewer
  const sort = filters.sort ?? (rooms ? "date" : columns[0])
  const descending = filters.descending ?? rooms
  return (
    <div className="overflow-x-auto">
      <table className="w-full whitespace-nowrap text-sm">
        <thead className="bg-slate-50">
          <tr>
            {columns.map((key) => {
              const title =
                key === "duration" && !rooms
                  ? "Avg. duration"
                  : key === "id" && !rooms
                    ? "Patient ID"
                    : labels[key]
              const Icon = sort === key ? (descending ? ArrowDown : ArrowUp) : ArrowUpDown
              return (
                <th
                  key={key}
                  aria-sort={
                    update && sort === key ? (descending ? "descending" : "ascending") : undefined
                  }
                >
                  {update ? (
                    <button
                      className="flex items-center gap-1"
                      onClick={() =>
                        update({ sort: key, descending: key === sort ? !descending : false })
                      }
                    >
                      {title}
                      <Icon size={12} />
                    </button>
                  ) : (
                    title
                  )}
                </th>
              )
            })}
            {action && <th className="sticky right-0 bg-slate-50">Action</th>}
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {items.map((row) => (
            <tr key={row.id} className="hover:bg-slate-50">
              {columns.map((key) => (
                <td
                  key={key}
                  className={
                    key === "reason" ? "min-w-40 max-w-64 whitespace-normal break-words" : ""
                  }
                >
                  {cell(key, row[key], options.timezone)}
                </td>
              ))}
              {action && (
                <td className="sticky right-0 bg-white text-xs font-semibold text-primary">
                  {rooms ? (
                    <Link className="flex items-center" to={"/admin/consultations/" + row.id}>
                      View details <ChevronRight size={14} />
                    </Link>
                  ) : (
                    <button onClick={() => history?.(row)}>View history</button>
                  )}
                </td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export function Pager({
  data,
  update,
}: {
  data: VisitPage<unknown>
  update: (values: { page: number }) => void
}) {
  return (
    <footer className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 p-4 text-xs text-slate-600">
      <span>
        {data.total} records · Page {data.page} of{" "}
        {Math.max(1, Math.ceil(data.total / data.page_size))}
      </span>
      <div className="flex gap-2">
        <Button disabled={data.page <= 1} onClick={() => update({ page: data.page - 1 })}>
          Previous
        </Button>
        <Button
          disabled={data.page * data.page_size >= data.total}
          onClick={() => update({ page: data.page + 1 })}
        >
          Next
        </Button>
      </div>
    </footer>
  )
}
