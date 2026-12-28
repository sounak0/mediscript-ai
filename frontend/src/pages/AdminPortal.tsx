import { lazy, useEffect, useRef, useState } from "react"
import { Link, NavLink, Navigate, Route, Routes, useLocation, useParams } from "react-router-dom"
import {
  LayoutDashboard,
  ClipboardList,
  Stethoscope,
  Users,
  ShieldCheck,
  ArrowLeft,
} from "lucide-react"
import { Brand } from "@/components/Brand"
import { Logout } from "@/layouts/DoctorLayout"
import { Button } from "@/components/ui/button"
import { TranscriptPanel } from "@/components/LiveTranscript"
import { ReadOnlyNotes } from "@/components/ClinicalNotes"
import {
  Pager,
  Records,
  Feedback,
  cell,
  interval,
  states,
  formatDate,
} from "@/components/AdminRecords"
import type { Account, VisitPage } from "@/services/api"
import { useAdmin, type Filters, type Options, type Detail, type Row } from "@/services/admin"
import { Overview } from "./AdminOverview"

const Assessment = lazy(() =>
  import("@/components/QualityReview").then((m) => ({ default: m.Assessment })),
)

const Quality = lazy(() => import("./Quality"))

const links = [
  ["overview", "Overview", LayoutDashboard],
  ["consultations", "Consultations", ClipboardList],
  ["doctors", "Doctors", Stethoscope],
  ["patients", "Patients", Users],
] as const
type Section = (typeof links)[number][0]
type Props = { options: Options; filters: Filters }
type Update = (values: Filters) => void

function Listing({
  section,
  options,
  filters,
  update,
  history,
}: { section: Section; update: Update; history?: (row: Row) => void } & Props) {
  const { data, isError, refetch } = useAdmin<VisitPage<Row>>(section, filters)
  if (isError || !data) return <Feedback retry={isError ? () => refetch() : undefined} />
  return (
    <section className="panel min-w-0 overflow-hidden">
      {data.items.length ? (
        <Records {...{ options, filters, section, update, history }} items={data.items} />
      ) : (
        <p className="p-8 text-center text-slate-500">No matching consultations or profiles.</p>
      )}
      <Pager data={data} update={update} />
    </section>
  )
}

function Page({ section, options }: { section: Section; options: Options }) {
  const [filters, set] = useState<Filters>({})
  const [selected, select] = useState<Row>()
  const update: Update = (values) => set((current) => ({ ...current, page: 1, ...values }))
  const invalid = !!(filters.start && filters.end && filters.start > filters.end)
  const title = links.find(([path]) => path === section)![1]
  return (
    <>
      <header>
        <h1 className="text-2xl font-bold tracking-tight">{title}</h1>
        <p className="mt-1 text-sm text-slate-500">
          {section === "overview"
            ? "Consultation activity and operational performance"
            : "Search and browse " + section}{" "}
          · {options.timezone}
        </p>
      </header>
      <div className="flex flex-wrap items-end gap-3">
        {section !== "overview" && (
          <form
            key={filters.search}
            onSubmit={(event) => {
              event.preventDefault()
              update({ search: String(new FormData(event.currentTarget).get("search")) })
            }}
            className="flex gap-1"
          >
            <input
              type="search"
              aria-label="Search records"
              name="search"
              maxLength={150}
              className="field w-44"
              placeholder={"Search " + section}
              defaultValue={filters.search}
              onChange={(e) => {
                if (!e.target.value) update({ search: undefined })
              }}
            />
            <Button>Search</Button>
          </form>
        )}
        {(["start", "end"] as const).map((key) => (
          <label className="grid gap-1 text-xs font-medium text-slate-600" key={key}>
            {key === "start" ? "From" : "To"}
            <input
              type="date"
              className="field"
              value={filters[key] ?? ""}
              onChange={(e) => update({ [key]: e.target.value || undefined })}
            />
          </label>
        ))}
        <select
          className="field max-w-full"
          aria-label="Specialization"
          value={filters.specialization ?? ""}
          onChange={(e) =>
            update({ specialization: e.target.value || undefined, doctor_id: undefined })
          }
        >
          <option value="">All specializations</option>
          {[...new Set(options.doctors.map((d) => d.specialization))].map((s) => (
            <option key={s}>{s}</option>
          ))}
        </select>
        <select
          className="field max-w-full"
          aria-label="Doctor"
          value={filters.doctor_id ?? ""}
          onChange={(e) => update({ doctor_id: e.target.value || undefined })}
        >
          <option value="">All doctors</option>
          {options.doctors
            .filter((d) => !filters.specialization || filters.specialization === d.specialization)
            .map((d) => (
              <option key={d.id} value={d.id}>
                {d.full_name}
              </option>
            ))}
        </select>
        {section === "consultations" && (
          <select
            className="field"
            aria-label="Status"
            value={filters.status ?? ""}
            onChange={(e) => update({ status: e.target.value || undefined })}
          >
            <option value="">All statuses</option>
            {["WAITING", "IN_PROGRESS", "ENDED"].map((s) => (
              <option key={s} value={s}>
                {states[s]}
              </option>
            ))}
          </select>
        )}
        <Button
          onClick={() => {
            set({})
            select(undefined)
          }}
        >
          Reset
        </Button>
      </div>
      {invalid ? (
        <p role="alert">Choose an end date on or after the start date.</p>
      ) : section === "overview" ? (
        <Overview {...{ options, filters }} />
      ) : (
        <Listing
          {...{ section, options, filters, update }}
          history={(row) => {
            select(row)
          }}
        />
      )}
      {selected && !invalid && (
        <History
          key={selected.id}
          options={options}
          filters={{
            start: filters.start,
            end: filters.end,
            specialization: filters.specialization,
            doctor_id: section === "doctors" ? selected.id : filters.doctor_id,
            patient_id: section === "patients" ? selected.id : undefined,
          }}
          row={selected}
          close={() => select(undefined)}
        />
      )}
    </>
  )
}

function History({ options, filters, row, close }: Props & { row: Row; close: () => void }) {
  const [paging, set] = useState<Filters>({})
  return (
    <dialog
      ref={(node) => {
        if (node && !node.open) node.showModal()
      }}
      onClose={close}
      className="m-auto w-[95vw] max-w-6xl space-y-4 rounded-xl bg-slate-50 p-5 text-slate-800 backdrop:bg-slate-950/50"
    >
      <div className="flex items-center justify-between">
        <h2 className="font-semibold">{row.name ?? row.id.slice(0, 8)} · Consultation history</h2>
        <Button onClick={close}>Close</Button>
      </div>
      <Listing
        section="consultations"
        options={options}
        filters={{ ...filters, ...paging }}
        update={(values) => set({ ...paging, page: 1, ...values })}
      />
    </dialog>
  )
}

function Review({ options }: { options: Options }) {
  const { id } = useParams()
  const location = useLocation()
  const [quality, show] = useState(!!location.state?.quality)
  const [evidence, highlight] = useState<string[]>(location.state?.evidence ?? [])
  const list = useRef<HTMLDivElement>(null)
  const { data, isError, refetch } = useAdmin<Detail>("consultations/" + id, {}, !quality)
  const [search, set] = useState("")
  useEffect(() => {
    if (data && !quality && evidence.length)
      list.current?.querySelector('[data-evidence="true"]')?.scrollIntoView({ block: "center" })
  }, [data, quality, evidence])
  return (
    <>
      <Link className="flex items-center gap-2 font-medium text-primary" to="/admin/consultations">
        <ArrowLeft size={16} />
        Consultations
      </Link>
      <div className="flex flex-wrap gap-2">
        {["Conversation & notes", "Quality Assessment"].map((name, i) => (
          <Button
            key={name}
            aria-pressed={quality === !!i}
            className="aria-pressed:bg-primary aria-pressed:text-white"
            onClick={() => show(!!i)}
          >
            {name}
          </Button>
        ))}
      </div>
      {quality ? (
        <Assessment room={id!} />
      ) : isError || !data ? (
        <Feedback retry={isError ? () => refetch() : undefined} />
      ) : (
        <>
          <section className="panel space-y-3 p-5">
            <div className="flex flex-wrap items-center gap-3">
              <h1 className="text-xl font-bold">Consultation · {id?.slice(0, 8)}</h1>
              {cell("status", data.status, options.timezone)}
              {cell("notes", data.notes, options.timezone)}
            </div>
            <p>
              {formatDate(data.date, options.timezone)} · {interval(data.duration)} · Read only
            </p>
            <div className="grid gap-3 sm:grid-cols-2">
              <p>
                <strong>{data.doctor}</strong> · {data.qualification} · {data.specialization}
              </p>
              <p>
                <strong>{data.patient}</strong> · {data.gender} · Born {data.date_of_birth}
              </p>
            </div>
            <p className="break-words">{data.reason}</p>
          </section>

          <div className="grid items-start gap-5 xl:grid-cols-2">
            <TranscriptPanel
              segments={data.segments}
              search={search}
              onSearch={set}
              list={list}
              evidence={evidence}
              clearEvidence={() => highlight([])}
            />
            <ReadOnlyNotes content={data.content} />
          </div>
        </>
      )}
    </>
  )
}

export default function AdminPortal({ user }: { user: Account }) {
  const { data, isError, refetch } = useAdmin<Options>("options")
  const location = useLocation()
  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[224px_minmax(0,1fr)]">
      <aside className="flex flex-col gap-5 bg-[#10263f] p-4 text-white lg:sticky lg:top-0 lg:h-dvh lg:py-7">
        <div className="px-2 [&_span_span]:text-teal-300">
          <Brand />
          <p className="mt-3 text-[10px] font-bold tracking-[.2em] text-slate-400 uppercase">
            Admin portal
          </p>
        </div>
        <nav className="flex flex-wrap gap-1 lg:flex-col">
          {links.map(([path, label, Icon]) => (
            <NavLink
              key={path}
              to={"/admin/" + path}
              className="flex items-center gap-3 rounded-lg px-3 py-3 font-medium text-slate-300 hover:bg-white/10 aria-[current=page]:bg-teal-700 aria-[current=page]:text-white"
            >
              <Icon size={17} />
              {label}
            </NavLink>
          ))}
          {data?.reviewer && (
            <NavLink
              to="/admin/quality"
              className="flex items-center gap-3 rounded-lg px-3 py-3 font-medium text-slate-300 hover:bg-white/10 aria-[current=page]:bg-teal-700 aria-[current=page]:text-white"
            >
              <ShieldCheck size={17} />
              Quality Assessment
            </NavLink>
          )}
        </nav>
        <div className="mt-auto flex items-center justify-between border-t border-white/10 pt-3 lg:block [&_button]:text-slate-200 [&_button:hover]:bg-white/10">
          <p className="px-3 text-xs text-slate-300">{user.full_name}</p>
          <Logout />
        </div>
      </aside>
      <main className="mx-auto w-full min-w-0 max-w-[1650px] space-y-5 p-4 sm:p-7">
        {!data || isError ? (
          <Feedback retry={isError ? () => refetch() : undefined} />
        ) : (
          <Routes>
            {links.map(([section]) => (
              <Route
                key={section}
                path={"/admin/" + section}
                element={<Page key={section} options={data} section={section} />}
              />
            ))}
            {data.reviewer && <Route path="/admin/quality" element={<Quality options={data} />} />}
            {data.reviewer && (
              <Route
                path="/admin/consultations/:id"
                element={<Review key={location.key} options={data} />}
              />
            )}
            <Route path="*" element={<Navigate replace to="/admin/overview" />} />
          </Routes>
        )}
      </main>
    </div>
  )
}
