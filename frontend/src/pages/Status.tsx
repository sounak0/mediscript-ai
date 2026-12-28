import { useEffect, useState } from "react"
import { Brand } from "@/components/Brand"
import { CircleCheck, CircleAlert, Database, Layers, Server, RefreshCw, ShieldCheck } from "lucide-react"
import { Button } from "@/components/ui/button"
import { health } from "@/services/health"

const services = [
  [Server, "FastAPI", "Application server"],
  [Database, "PostgreSQL", "Primary database"],
  [Layers, "Redis", "In-memory cache"],
] as const

export function Status() {
  const [checks, setChecks] = useState<boolean[]>([])
  const [time, setTime] = useState("")
  const [busy, setBusy] = useState(true)
  async function refresh() {
    setBusy(true)
    setChecks(await health().catch(() => [false]))
    setTime(new Date().toLocaleTimeString())
    setBusy(false)
  }
  useEffect(() => { void refresh() }, [])
  const issue = checks.includes(false)
  const Icon = issue ? CircleAlert : CircleCheck
  return <>
    <header className="border-b border-slate-200 bg-white">
      <div className="mx-auto flex max-w-5xl items-center gap-3 px-5 py-5 font-semibold">
        <Brand />
        <span className="ml-auto rounded-md bg-slate-100 px-2 py-1 text-xs text-slate-600">Development</span>
      </div>
    </header>
    <main className="mx-auto max-w-3xl px-5 py-12 sm:py-20">
      <div className="mb-7 flex flex-wrap items-center justify-between gap-4">
        <h1 className="text-3xl font-bold tracking-tight">System status</h1>
        <Button onClick={refresh} disabled={busy}><RefreshCw size={15} className={busy ? "animate-spin" : ""}/>Refresh</Button>
      </div>
      <section aria-live="polite" className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
        <div className={"flex items-center gap-4 p-6 " + (issue ? "bg-amber-50 text-amber-900" : "bg-teal-50 text-teal-900")}>
          <Icon size={32}/>
          <div><h2 className="text-lg font-semibold">{busy ? "Checking services…" : !checks[0] ? "API unreachable" : issue ? "Service disruption" : "All systems operational"}</h2>
          <p className="text-sm">{time && "Last checked at " + time}</p></div>
        </div>
        {services.map(([Symbol, name, detail], i) =>
          <div key={name} className="flex items-center gap-4 border-t border-slate-100 p-5 sm:p-6">
            <Symbol className="size-10 rounded-xl bg-slate-100 p-2.5 text-slate-600"/>
            <div><h3 className="font-semibold">{name}</h3><p className="text-sm text-slate-500">{detail}</p></div>
            <span className={"ml-auto text-sm font-medium " + (checks[i] ? "text-primary" : "text-slate-600")}>
              {busy ? "Checking" : checks[i] === undefined ? "Unknown" : checks[i] ? "Online" : "Offline"}
            </span>
          </div>)}
      </section>
      <p className="mt-6 flex items-center gap-2 text-sm text-slate-500"><ShieldCheck size={17}/>Prototype environment · Synthetic data only</p>
    </main>
  </>
}
