import {
  Bar,
  BarChart,
  Area,
  AreaChart,
  CartesianGrid,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
  Legend,
} from "recharts"
import {
  ClipboardList,
  CheckCircle2,
  Activity,
  CalendarX,
  Hourglass,
  Stethoscope,
  Users,
  Clock,
  FileClock,
} from "lucide-react"
import { useAdmin, type Options, type Filters, type Dashboard } from "@/services/admin"
import { Feedback, Records, states, interval } from "@/components/AdminRecords"

const cards = [
  ["total", "Total consultations", ClipboardList],
  ["completed", "Completed consultations", CheckCircle2],
  ["ongoing", "Ongoing consultations", Activity],
  ["cancelled", "Cancelled appointments", CalendarX],
  ["waiting", "Waiting patients", Hourglass],
  ["active", "Active doctors", Stethoscope],
  ["unique", "Unique patients", Users],
  ["duration", "Avg. consultation duration", Clock],
  ["documentation", "Avg. documentation time", FileClock],
] as const
const colors: Record<string, string> = {
  WAITING: "#d99638",
  IN_PROGRESS: "#5279be",
  ENDED: "#0d9488",
}
export function Chart({
  title,
  children,
  wide = false,
}: {
  title: string
  children: React.ReactElement | null
  wide?: boolean
}) {
  return (
    <section className={"panel min-w-0 p-5 " + (wide ? "xl:col-span-2" : "")}>
      <h2 className="mb-5 font-semibold">{title}</h2>
      {children ? (
        <ResponsiveContainer width="100%" height={205}>
          {children}
        </ResponsiveContainer>
      ) : (
        <div className="grid h-[205px] place-items-center text-sm text-slate-500">
          No data for this selection
        </div>
      )}
    </section>
  )
}
export const axis = { tick: { fontSize: 11, fill: "#64748b" }, tickLine: false, axisLine: false }
export const grid = <CartesianGrid vertical={false} stroke="#e6edf3" strokeDasharray="4 4" />
export function Overview({ filters, options }: { filters: Filters; options: Options }) {
  const { data, isError, refetch } = useAdmin<Dashboard>("overview", filters)
  if (isError || !data) return <Feedback retry={isError ? () => refetch() : undefined} />
  const { metrics, daily, statuses, doctors, hours, recent } = data
  const dates = daily.map((d) => ({
    ...d,
    name: new Date(d.name + "T00:00:00").toLocaleDateString("en-GB", {
      day: "numeric",
      month: "short",
      year: "2-digit",
    }),
    minutes: d.duration == null ? null : Number((d.duration / 60).toFixed(2)),
  }))
  return (
    <>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3">
        {cards.map(([key, title, Icon]) => (
          <section className="panel flex items-center gap-3 p-4" key={key}>
            <Icon
              size={38}
              className={
                "hidden shrink-0 rounded-xl p-2 sm:block " +
                (key === "cancelled"
                  ? "bg-rose-50 text-rose-700"
                  : key === "waiting"
                    ? "bg-amber-50 text-amber-700"
                    : key === "ongoing"
                      ? "bg-blue-50 text-blue-700"
                      : "bg-teal-50 text-teal-700")
              }
            />
            <div>
              <h2 className="text-xs font-medium text-slate-500">{title}</h2>
              <p className="mt-1 text-xl font-bold tracking-tight tabular-nums">
                {key === "duration" || key === "documentation"
                  ? interval(metrics[key])
                  : metrics[key]}
              </p>
            </div>
          </section>
        ))}
      </div>
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        <Chart title="Daily consultation volume" wide>
          {dates.length ? (
            <AreaChart data={dates} margin={{ left: -25, right: 15, top: 8 }}>
              {grid}
              <XAxis {...axis} dataKey="name" minTickGap={28} />
              <YAxis {...axis} allowDecimals={false} />
              <Tooltip />
              <Area
                name="Consultations"
                dataKey="count"
                stroke="#0d9488"
                fill="#ccfbf1"
                strokeWidth={2.5}
                dot={{ r: 3 }}
              />
            </AreaChart>
          ) : null}
        </Chart>
        <Chart title="Consultation status">
          {statuses.length ? (
            <PieChart>
              <Pie
                data={statuses.map((s) => ({ ...s, fill: colors[s.name], name: states[s.name] }))}
                dataKey="count"
                nameKey="name"
                innerRadius={48}
                outerRadius={76}
                paddingAngle={2}
              />
              <Legend iconType="circle" iconSize={8} />
              <Tooltip />
            </PieChart>
          ) : null}
        </Chart>
        <Chart title="Consultations by doctor">
          {doctors.length ? (
            <BarChart data={doctors} layout="vertical" margin={{ right: 12 }}>
              <XAxis {...axis} type="number" allowDecimals={false} />
              <YAxis {...axis} type="category" width={95} dataKey="name" />
              <Tooltip />
              <Bar
                dataKey="count"
                name="Consultations"
                fill="#277d90"
                maxBarSize={26}
                radius={[0, 5, 5, 0]}
              />
            </BarChart>
          ) : null}
        </Chart>
        <Chart title="Average duration · minutes">
          {dates.some((d) => d.minutes != null) ? (
            <AreaChart data={dates} margin={{ left: -24, right: 15, top: 8 }}>
              {grid}
              <XAxis {...axis} dataKey="name" />
              <YAxis {...axis} />
              <Tooltip />
              <Area
                dataKey="minutes"
                name="Minutes"
                fill="#dbeafe"
                stroke="#5279be"
                strokeWidth={2}
                dot={{ r: 3 }}
              />
            </AreaChart>
          ) : null}
        </Chart>
        <Chart title="Peak consultation hours">
          {hours.length ? (
            <BarChart
              data={hours.map((h) => ({ ...h, name: String(h.name).padStart(2, "0") + ":00" }))}
              margin={{ left: -30 }}
            >
              {grid}
              <XAxis {...axis} dataKey="name" />
              <YAxis {...axis} allowDecimals={false} />
              <Tooltip />
              <Bar
                name="Starts"
                dataKey="count"
                fill="#0d9488"
                maxBarSize={32}
                radius={[5, 5, 0, 0]}
              />
            </BarChart>
          ) : null}
        </Chart>
      </div>
      <section className="panel overflow-hidden">
        <h2 className="p-5 font-semibold">Recent consultations</h2>
        {recent.length ? (
          <Records options={options} filters={filters} items={recent} />
        ) : (
          <p className="px-5 pb-5 text-slate-500">No consultations found.</p>
        )}
      </section>
    </>
  )
}
