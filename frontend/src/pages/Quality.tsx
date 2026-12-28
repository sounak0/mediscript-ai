import { useState } from "react"
import { Link } from "react-router-dom"
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  Tooltip,
  XAxis,
  YAxis,
  Radar,
  RadarChart,
  PolarGrid,
  PolarAngleAxis,
  PolarRadiusAxis,
} from "recharts"
import {
  ArrowUpRight,
  ArrowLeft,
  ArrowUpDown,
  ArrowUp,
  ArrowDown,
  Search,
} from "lucide-react"
import { Chart, axis, grid } from "./AdminOverview"
import { Button } from "@/components/ui/button"
import { Pager, Feedback, formatDate, interval } from "@/components/AdminRecords"
import { Score, Notice, EvidenceDrawer } from "@/components/QualityReview"
import { type Options, useAdmin } from "@/services/admin"
import type { VisitPage } from "@/services/api"
import {
  band,
  bands,
  dimensions,
  type Contribution,
  type Dashboard,
  type Criteria,
  type Doctor,
} from "@/services/quality"

type Change = (values: Criteria) => void
const metricTitles = {
  evaluated: "Evaluated consultations",
  coverage: "Evaluation coverage",
  flags: "Requires review",
  pending: "Pending evaluations",
} as const
type Drill = Pick<Criteria, "metric" | "parameter" | "day" | "band" | "minimum">
type Open = (drill: Drill) => void
type FilterProps = { filters: Criteria; update: Change }
function FilterBar({
  filters: f,
  update,
  options,
  detail = false,
}: { options: Options; detail?: boolean } & FilterProps) {
  return (
    <div className="flex flex-wrap items-end gap-2">
      {!detail && !f.doctor_id && (
        <>
          <form
            key={f.search}
            onSubmit={(event) => {
              event.preventDefault()
              update({ search: String(new FormData(event.currentTarget).get("name")) })
            }}
            className="flex gap-1"
          >
            <input
              name="name"
              type="search"
              maxLength={150}
              aria-label="Search doctors"
              defaultValue={f.search}
              placeholder="Search doctors"
              className="field w-40"
              onChange={(e) => {
                if (!e.target.value) update({ search: undefined })
              }}
            />
            <Button aria-label="Search">
              <Search size={16} />
            </Button>
          </form>
          <select
            className="field max-w-full"
            aria-label="Specialization"
            value={f.specialization ?? ""}
            onChange={(e) => update({ specialization: e.target.value || undefined })}
          >
            <option value="">All specializations</option>
            {[...new Set(options.doctors.map((d) => d.specialization))].map((s) => (
              <option key={s}>{s}</option>
            ))}
          </select>
        </>
      )}
      {(["start", "end"] as const).map((k) => (
        <label className="grid gap-1 text-xs font-medium text-slate-600" key={k}>
          {k === "start" ? "From" : "To"}
          <input
            type="date"
            className="field"
            value={f[k] ?? ""}
            onChange={(e) => update({ [k]: e.target.value || undefined })}
          />
        </label>
      ))}
      {(detail || !f.doctor_id) &&
        (["minimum", "maximum"] as const).map((k) => (
          <label className="grid gap-1 text-xs font-medium text-slate-600" key={k}>
            {k === "minimum" ? "Min" : "Max"} {detail ? "score" : "average"}
            <input
              type="number"
              min={0}
              max={10}
              step="any"
              placeholder={k === "minimum" ? "0" : "10"}
              className="field w-24"
              value={f[k] ?? ""}
              onChange={(e) =>
                update({ [k]: e.target.value ? Number(e.target.value) : undefined })
              }
            />
          </label>
        ))}
      <select
        aria-label="Review status"
        className="field"
        value={f.review ?? ""}
        onChange={(e) => update({ review: e.target.value || undefined })}
      >
        <option value="">All reviews</option>
        <option value="open">Requires review</option>
        <option value="completed">Completed</option>
        <option value="unflagged">Unflagged</option>
      </select>
      <Button
        onClick={() =>
          update({
            start: undefined,
            end: undefined,
            search: undefined,
            specialization: undefined,
            minimum: undefined,
            maximum: undefined,
            review: undefined,
            doctor_min: undefined,
            doctor_max: undefined,
            day: undefined,
            band: undefined,
            metric: undefined,
          })
        }
      >
        Reset
      </Button>
    </div>
  )
}
function invalid(f: Criteria) {
  return (
    (f.start && f.end && f.start > f.end) ||
    (f.minimum ?? 0) < 0 ||
    (f.maximum ?? 10) > 10 ||
    (f.minimum ?? 0) > (f.maximum ?? 10)
  )
}
const columns = {
  name: "Doctor",
  specialization: "Specialization",
  total: "Consultations",
  evaluated: "Evaluated",
  score: "Avg. quality",
  duration: "Avg. duration",
  coverage: "Coverage",
  flags: "Review flags",
}
function Roster({
  data,
  filters,
  update,
  pick,
}: { data: VisitPage<Doctor>; pick: (id: string) => void } & FilterProps) {
  return (
    <section className="panel overflow-hidden">
      <h2 className="p-5 font-semibold">Doctor performance</h2>
      {!data.items.length ? (
        <p className="p-5">No matching doctors.</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full whitespace-nowrap text-sm">
            <thead className="bg-slate-50">
              <tr>
                {Object.entries(columns).map(([key, title]) => {
                  const active = (filters.sort ?? "name") === key
                  const Icon = active
                    ? filters.descending
                      ? ArrowDown
                      : ArrowUp
                    : ArrowUpDown
                  return (
                    <th
                      key={key}
                      aria-sort={
                        active
                          ? filters.descending
                            ? "descending"
                            : "ascending"
                          : undefined
                      }
                    >
                      <button
                        className="flex items-center gap-1"
                        onClick={() =>
                          update({
                            sort: key,
                            descending: active ? !filters.descending : false,
                          })
                        }
                      >
                        {title}
                        <Icon size={12} />
                      </button>
                    </th>
                  )
                })}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {data.items.map((d) => (
                <tr key={d.id}>
                  <td>
                    <button
                      className="font-semibold text-primary"
                      onClick={() => pick(d.id)}
                    >
                      {d.name}
                    </button>
                  </td>
                  <td>{d.specialization}</td>
                  <td>{d.total}</td>
                  <td>{d.evaluated}</td>
                  <td>
                    <Score label={d.name} value={d.score} onClick={() => pick(d.id)} />
                  </td>
                  <td>{interval(d.duration)}</td>
                  <td>{Math.round(d.coverage)}%</td>
                  <td className={d.flags ? "text-rose-700" : ""}>{d.flags}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <Pager data={data} update={update} />
    </section>
  )
}

function Contributors({ filters, options, update }: { options: Options } & FilterProps) {
  const { data, isError, refetch } = useAdmin<VisitPage<Contribution>>(
    "quality/consultations",
    filters,
  )
  const [selected, set] = useState<Contribution>()
  if (!data || isError) return <Feedback retry={isError ? () => refetch() : undefined} />
  return (
    <section className="panel overflow-hidden">
      {data.items.length ? (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="bg-slate-50">
              <tr>
                <th>Consultation</th>
                <th>Date</th>
                <th>Doctor</th>
                <th>Patient ID</th>
                <th>
                  <button
                    className="flex items-center gap-1"
                    onClick={() => update({ descending: !filters.descending })}
                  >
                    Score{" "}
                    {filters.descending ? <ArrowDown size={14} /> : <ArrowUp size={14} />}
                  </button>
                </th>
                <th>{filters.parameter ? "Reason" : "Review status"}</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {data.items.map((r) => (
                <tr key={r.id}>
                  <td>
                    <Link
                      className="font-mono text-primary"
                      to={"/admin/consultations/" + r.id}
                      state={{ quality: true }}
                    >
                      {r.id.slice(0, 8)}
                    </Link>
                  </td>
                  <td>{formatDate(r.date, options.timezone)}</td>
                  <td>{r.doctor}</td>
                  <td title={r.patient_id} className="font-mono">
                    {r.patient_id.slice(0, 8)}
                  </td>
                  <td>
                    <Score
                      compact
                      label={r.id.slice(0, 8)}
                      value={r.score}
                      onClick={() => set(r)}
                    />
                  </td>
                  <td className="min-w-48">
                    {r.reason ??
                      (r.state === "COMPLETED" ? r.review : (r.state ?? "No evaluation"))}
                  </td>
                  <td>
                    <button
                      className="whitespace-nowrap font-semibold text-primary"
                      onClick={() => set(r)}
                    >
                      View evidence
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="p-6">
          {filters.metric === "pending"
            ? "No pending evaluations match these filters."
            : "No matching consultations."}
        </p>
      )}
      <Pager data={data} update={update} />
      {selected && (
        <EvidenceDrawer
          room={selected.id}
          evaluationId={selected.evaluation_id}
          parameter={filters.parameter}
          close={() => set(undefined)}
        />
      )}
    </section>
  )
}

function Charts({
  data,
  open,
  pick,
  individual,
}: {
  data: Dashboard
  open: Open
  pick: (id: string) => void
  individual: boolean
}) {
  const points = data.parameters.map((p) => ({
    ...p,
    label: dimensions[p.name],
    fill: band(p.score).color,
  }))
  const dist = bands.map((b) => ({
    name: b.label,
    fill: b.color,
    count: data.distribution.find((d) => d.name === b.label)?.count ?? 0,
  }))
  const comparison = data.comparison?.map((d) => ({ ...d, fill: band(d.score).color }))
  const trend = data.trend.map((t) => ({ ...t, label: t.name.slice(5) }))
  return (
    <div className="grid gap-4 xl:grid-cols-2">
      <Chart title="Quality trend · out of 10">
        {trend.length ? (
          <AreaChart
            data={trend}
            margin={{ left: -24, right: 20, top: 8 }}
            onClick={(e) => {
              const point = trend[Number(e.activeTooltipIndex)]
              if (point) open({ day: point.name, minimum: 0 })
            }}
            className="cursor-pointer"
          >
            {grid}
            <XAxis {...axis} dataKey="label" />
            <YAxis {...axis} domain={[0, 10]} />
            <Tooltip formatter={(v) => Number(v).toFixed(2)} />
            <Area
              dataKey="score"
              name="Average"
              stroke="#08776c"
              fill="#ccfbf1"
              strokeWidth={2}
              dot={{ r: 4 }}
            />
          </AreaChart>
        ) : null}
      </Chart>
      {individual ? (
        <Chart title="Parameter profile">
          {data.metrics.evaluated ? (
            <RadarChart data={points} outerRadius="60%">
              <PolarGrid />
              <PolarAngleAxis
                dataKey="label"
                tick={{ fontSize: 10 }}
                onClick={(_, i) => open({ parameter: points[i].name })}
                className="cursor-pointer"
              />
              <PolarRadiusAxis domain={[0, 10]} tick={false} axisLine={false} />
              <Radar
                dataKey="score"
                stroke="#08776c"
                fill="#14b8a6"
                fillOpacity={0.25}
                dot={({ cx, cy, index }) => (
                  <circle
                    key={index}
                    cx={cx}
                    cy={cy}
                    r={5}
                    fill={points[index].fill}
                    cursor="pointer"
                    onClick={() => open({ parameter: points[index].name })}
                  />
                )}
              />
              <Tooltip formatter={(v) => Number(v).toFixed(2)} />
            </RadarChart>
          ) : null}
        </Chart>
      ) : (
        <>
          <Chart title="Parameter averages">
            {data.metrics.evaluated ? (
              <BarChart layout="vertical" data={points}>
                <XAxis {...axis} type="number" domain={[0, 10]} />
                <YAxis
                  {...axis}
                  dataKey="label"
                  type="category"
                  width={158}
                  interval={0}
                />
                <Tooltip formatter={(v) => Number(v).toFixed(2)} />
                <Bar
                  name="Average"
                  dataKey="score"
                  radius={[0, 4, 4, 0]}
                  cursor="pointer"
                  onClick={(_, i) => open({ parameter: points[i].name })}
                />
              </BarChart>
            ) : null}
          </Chart>
          <Chart title="Score distribution">
            {data.metrics.total ? (
              <BarChart data={dist} layout="vertical">
                <XAxis {...axis} type="number" allowDecimals={false} />
                <YAxis {...axis} type="category" dataKey="name" width={126} />
                <Tooltip />
                <Bar
                  dataKey="count"
                  name="Consultations"
                  maxBarSize={22}
                  radius={[0, 5, 5, 0]}
                  cursor="pointer"
                  onClick={(_, i) => open({ band: dist[i].name })}
                />
              </BarChart>
            ) : null}
          </Chart>
          <Chart title="Doctor comparison · top 10">
            {comparison?.length ? (
              <BarChart data={comparison} layout="vertical">
                <XAxis {...axis} type="number" domain={[0, 10]} />
                <YAxis {...axis} type="category" dataKey="name" width={105} />
                <Tooltip formatter={(v) => Number(v).toFixed(2)} />
                <Bar
                  dataKey="score"
                  name="Average"
                  maxBarSize={26}
                  radius={[0, 5, 5, 0]}
                  cursor="pointer"
                  onClick={(_, i) => pick(comparison[i].id)}
                />
              </BarChart>
            ) : null}
          </Chart>
        </>
      )}
    </div>
  )
}

function Profile({ data, open }: { data: Dashboard; open: Open }) {
  return (
    <>
      <section className="panel overflow-hidden">
        <h2 className="p-5 font-semibold">Parameter breakdown</h2>
        <div className="overflow-x-auto">
          <table className="w-full whitespace-nowrap">
            <thead className="bg-slate-50">
              <tr>
                <th>Parameter</th>
                <th>Average score</th>
                <th>Evaluated</th>
                <th>Below 6</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {data.parameters.map((p) => (
                <tr
                  key={p.name}
                  className={p.score !== null && p.score < 6 ? "bg-rose-50" : ""}
                >
                  <td>
                    <button
                      className="font-semibold text-primary"
                      onClick={() => open({ parameter: p.name })}
                    >
                      {dimensions[p.name]}
                    </button>
                  </td>
                  <td>
                    <div className="flex items-center gap-3">
                      <div className="hidden h-2 w-32 rounded-full bg-slate-100 md:block">
                        <div
                          className="h-full rounded-full"
                          style={{
                            background: band(p.score).color,
                            width: (p.score ?? 0) * 10 + "%",
                          }}
                        />
                      </div>
                      <Score
                        label={dimensions[p.name]}
                        value={p.score}
                        onClick={() => open({ parameter: p.name })}
                      />
                    </div>
                  </td>
                  <td>{p.count}</td>
                  <td>{p.low}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      <div className="grid gap-4 md:grid-cols-2">
        {(
          [
            ["Recurring strengths", data.strengths],
            ["Recurring improvement areas", data.improvements],
          ] as const
        ).map(([title, items]) => (
          <section key={title} className="panel space-y-3 p-5">
            <h3 className="font-semibold">{title}</h3>
            {items?.length ? (
              items.map((item) => (
                <p key={item.phrase}>
                  {item.phrase} · {item.count} consultations
                </p>
              ))
            ) : (
              <p>No repeated feedback yet.</p>
            )}
          </section>
        ))}
      </div>
    </>
  )
}
function Summary({
  filters,
  update,
  pick,
  open,
}: FilterProps & { pick: (id: string) => void; open: Open }) {
  const { data, isError, refetch } = useAdmin<Dashboard>("quality/dashboard", filters)
  if (!data || isError) return <Feedback retry={isError ? () => refetch() : undefined} />
  const m = data.metrics
  const individual = !!filters.doctor_id
  return (
    <>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-5">
        <section className="panel space-y-2 p-4">
          <h2 className="text-xs font-medium text-slate-500">Average quality score</h2>
          <Score
            label="Average quality score"
            value={m.score}
            onClick={() => open({ minimum: m.evaluated ? 0 : undefined })}
          />
        </section>
        {(
          [
            ["evaluated", m.evaluated],
            ["coverage", m.total ? Math.round((m.evaluated / m.total) * 100) + "%" : "—"],
            ["flags", m.flags],
            ["pending", m.pending],
          ] as const
        ).map(([metric, value]) => (
          <button
            type="button"
            key={metric}
            onClick={() => open({ metric })}
            className="panel cursor-pointer space-y-2 p-4 text-left hover:border-primary focus-visible:ring-2 focus-visible:ring-primary"
          >
            <span className="flex items-center justify-between gap-1 text-xs font-medium text-slate-500">
              {metricTitles[metric]} <ArrowUpRight size={15} aria-hidden="true" />
            </span>
            <span className="block text-xl font-bold tabular-nums">{value}</span>
          </button>
        ))}
      </div>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-xs text-slate-500">
          Coverage · rated consultations out of {m.total} ended visits
        </p>
        <Button onClick={() => open({})}>View consultations</Button>
      </div>
      {individual && m.evaluated < 5 && (
        <p className="rounded-lg bg-amber-50 p-3 text-amber-900">
          Insufficient sample size · Fewer than five rated consultations.
        </p>
      )}
      {!m.evaluated && (
        <p className="panel p-4 text-slate-600">
          No rated consultations for this selection.{" "}
          {filters.simulated ? "" : "Check the date range or evaluation source."}
        </p>
      )}
      <Charts {...{ data, pick, open, individual }} />
      {individual ? (
        <Profile data={data} open={open} />
      ) : (
        data.doctors && <Roster data={data.doctors} {...{ filters, update, pick }} />
      )}
    </>
  )
}

export default function Quality({ options }: { options: Options }) {
  const [root, setRoot] = useState<Criteria>({})
  const [doctor, setDoctor] = useState<Criteria>()
  const [drill, setDrill] = useState<Criteria>()
  const filters = drill ?? doctor ?? root
  const update: Change = (values) =>
    (drill ? setDrill : doctor ? setDoctor : setRoot)({ ...filters, page: 1, ...values })
  const pick = (id: string) =>
    setDoctor({
      doctor_id: id,
      simulated: root.simulated,
      start: root.start,
      end: root.end,
      review: root.review,
    })
  const open: Open = (values) =>
    setDrill({
      ...filters,
      page: 1,
      sort: undefined,
      descending: false,
      doctor_min: filters.minimum,
      doctor_max: filters.maximum,
      minimum: undefined,
      maximum: undefined,
      ...values,
    })
  const name = options.doctors.find((d) => d.id === filters.doctor_id)?.full_name
  return (
    <>
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div className="space-y-1">
          {(doctor || drill) && (
            <button
              className="mb-2 flex items-center gap-1 font-medium text-primary"
              onClick={() => (drill ? setDrill(undefined) : setDoctor(undefined))}
            >
              <ArrowLeft size={16} />
              {drill && doctor ? name : "Quality Assessment"}
            </button>
          )}
          <h1 className="text-2xl font-bold tracking-tight">
            {drill
              ? drill.parameter
                ? dimensions[drill.parameter]
                : drill.metric
                  ? metricTitles[drill.metric]
                  : (drill.day ?? drill.band ?? "Consultations")
              : (name ?? "Quality Assessment")}
          </h1>
          <Notice simulated={!!filters.simulated} />
        </div>
        {options.development && !doctor && !drill && (
          <select
            aria-label="Evaluation source"
            className="field"
            value={root.simulated ? "demo" : "actual"}
            onChange={(e) => setRoot({ simulated: e.target.value === "demo" })}
          >
            <option value="actual">LLM evaluations</option>
            <option value="demo">Simulated demo</option>
          </select>
        )}
      </header>
      <FilterBar {...{ filters, update, options }} detail={!!drill} />
      {invalid(filters) ? (
        <p role="alert">Choose an ordered date range and scores from 0 to 10.</p>
      ) : drill ? (
        <Contributors {...{ filters, options, update }} />
      ) : (
        <Summary {...{ filters, update, pick, open }} />
      )}
    </>
  )
}
