import { Activity } from "lucide-react"

export function Brand() {
  return (
    <div className="flex items-center gap-2.5 text-xl font-bold tracking-tight whitespace-nowrap">
      <Activity className="size-9 rounded-xl bg-primary p-1.5 text-white" strokeWidth={2.5} />
      <span>
        MediScribe <span className="text-primary">AI</span>
      </span>
    </div>
  )
}
