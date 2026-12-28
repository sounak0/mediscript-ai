import { useMutation, useQuery } from "@tanstack/react-query"
import { NavLink, useLocation } from "react-router-dom"
import {
  History,
  CalendarDays,
  CalendarRange,
  CalendarCheck2,
  Clock3,
  LayoutDashboard,
  LogOut,
  CircleCheck,
  CalendarArrowUp,
} from "lucide-react"
import { ConsultationHistory } from "@/components/ConsultationHistory"
import { Brand } from "@/components/Brand"
import { Button } from "@/components/ui/button"
import { api, setSession, type Account, type Summary } from "@/services/api"
import { Appointments } from "@/pages/Appointments"

export function Logout() {
  const logout = useMutation({
    mutationFn: () => api<void>("/auth/logout", { method: "POST" }),
    onSuccess: () => setSession(null),
  })
  return (
    <div>
      {logout.isError && (
        <p role="alert" className="text-xs text-red-700">
          Couldn’t sign out. Retry.
        </p>
      )}
      <button
        className="flex items-center gap-3 rounded-lg p-3 font-medium text-slate-600 hover:bg-slate-100"
        disabled={logout.isPending}
        onClick={() => logout.mutate()}
      >
        <LogOut size={18} />
        {logout.isPending ? "Signing out…" : "Logout"}
      </button>
    </div>
  )
}

const cards = [
  ["total", "Total appointments", "Today", CalendarCheck2, "bg-teal-50 text-teal-700"],
  ["waiting", "Waiting patients", "Today", Clock3, "bg-amber-50 text-amber-700"],
  ["completed", "Completed", "Today", CircleCheck, "bg-emerald-50 text-emerald-700"],
  ["upcoming", "Upcoming", "After today", CalendarArrowUp, "bg-blue-50 text-blue-700"],
] as const

export function DoctorLayout({
  user,
  page,
}: {
  user: Account
  page: "Dashboard" | "Appointments" | "Consultation History"
}) {
  const location = useLocation()
  const dashboard = page === "Dashboard"
  const { data, isError, refetch } = useQuery({
    queryKey: ["summary", user.id],
    queryFn: ({ signal }) => api<Summary>("/appointments/summary", { signal }),
    refetchInterval: page === "Consultation History" ? false : 5000,
    staleTime: 3000,
  })
  const initials = user.full_name
    .split(" ")
    .slice(-2)
    .map((n) => n[0])
    .join("")
  return (
    <div className="min-h-dvh lg:flex">
      <aside className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 bg-white px-5 py-4 lg:sticky lg:top-0 lg:h-dvh lg:w-56 lg:shrink-0 lg:flex-col lg:items-stretch lg:justify-start lg:border-r lg:border-b-0 lg:px-4 lg:py-6 xl:w-60">
        <div className="lg:pl-2">
          <Brand />
        </div>
        <nav className="flex flex-wrap gap-1 lg:mt-9 lg:flex-col">
          {(
            [
              ["Dashboard", "/doctor", LayoutDashboard],
              ["Appointments", "/doctor/appointments", CalendarRange],
              ["Consultation History", "/doctor/history", History],
            ] as const
          ).map(([label, path, Icon]) => (
            <NavLink
              key={path}
              to={path}
              end
              className={({ isActive }) =>
                "flex items-center gap-3 rounded-lg px-3 py-3 font-medium " +
                (isActive ? "bg-teal-50 text-primary" : "text-slate-600 hover:bg-slate-50")
              }
            >
              <Icon size={19} />
              {label}
            </NavLink>
          ))}
        </nav>
        <div className="lg:mt-auto lg:border-t lg:border-slate-200 lg:pt-3">
          <Logout />
        </div>
      </aside>
      <div className="min-w-0 flex-1">
        <header className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 bg-white px-5 py-4 sm:px-8">
          <div className="flex items-center gap-2 text-sm text-slate-600">
            <CalendarDays size={17} />
            {data &&
              new Date(data.today + "T12:00:00").toLocaleDateString("en-US", {
                weekday: "long",
                month: "long",
                day: "numeric",
                year: "numeric",
              })}
          </div>
          <div className="flex items-center gap-3">
            <div className="text-right">
              <div className="font-semibold">{user.full_name}</div>
              <div className="text-xs text-slate-500">{data?.specialization}</div>
            </div>
            <div className="grid size-10 place-items-center rounded-full bg-teal-100 font-semibold text-teal-800">
              {initials}
            </div>
          </div>
        </header>
        <main className="mx-auto max-w-[1500px] space-y-6 p-5 sm:p-8">
          <h1 className="text-[26px] font-bold tracking-tight">{page}</h1>
          {isError && (
            <p role="alert">
              Couldn’t load dashboard information. <Button onClick={() => refetch()}>Retry</Button>
            </p>
          )}
          {dashboard && location.state?.freshVisit && (
            <p role="status" className="rounded-lg bg-teal-50 p-3 text-teal-900">
              New appointment scheduled. Ask the patient to join “New consultation” from their
              dashboard, then start it when the status changes to Waiting.
            </p>
          )}
          {dashboard && (
            <section
              aria-label="Appointment summary"
              className="grid grid-cols-2 gap-4 md:grid-cols-4"
            >
              {cards.map(([key, title, subtitle, Icon, color]) => (
                <div key={key} className="panel relative p-4 xl:p-5">
                  <div className="font-medium text-slate-600">{title}</div>
                  <div className="mt-3 flex items-center justify-between">
                    <div>
                      <div className="text-3xl font-semibold tracking-tight">
                        {data?.[key] ?? "—"}
                      </div>
                      <div className="mt-1 text-xs text-slate-500">{subtitle}</div>
                    </div>
                    <Icon className={"size-10 rounded-xl p-2.5 " + color} />
                  </div>
                </div>
              ))}
            </section>
          )}
          {page === "Consultation History" ? (
            <ConsultationHistory user={user} timezone={data?.timezone} />
          ) : data ? (
            <Appointments
              key={dashboard ? data.today : "all"}
              dashboard={dashboard}
              summary={data}
              userId={user.id}
            />
          ) : (
            !isError && <div className="panel h-80 animate-pulse" aria-label="Loading dashboard" />
          )}
        </main>
      </div>
    </div>
  )
}
