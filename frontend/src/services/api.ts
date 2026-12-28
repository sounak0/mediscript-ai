import { QueryCache, QueryClient } from "@tanstack/react-query"

export type Account = {
  id: string
  full_name: string
  email: string
  role: "DOCTOR" | "PATIENT" | "ADMIN"
}
export type Summary = {
  today: string
  timezone: string
  specialization: string
  total: number
  waiting: number
  completed: number
  upcoming: number
}
export const statuses = {
  SCHEDULED: "Scheduled",
  WAITING: "Waiting",
  IN_PROGRESS: "In progress",
  UNDER_REVIEW: "Under review",
  COMPLETED: "Completed",
  CANCELLED: "Cancelled",
}
export type Appointment = {
  consultation_id?: string
  doctor: { id: string; full_name: string; specialization: string }
  id: string
  scheduled_start: string
  scheduled_end: string
  status: keyof typeof statuses
  patient: { id: string; full_name: string }
  reason_for_visit: string
}
export type Visit = Appointment & { age: number; gender: string }
export type Room = {
  started_at: string | null
  ended_at: string | null
  id: string
  status: "WAITING" | "IN_PROGRESS" | "ENDED"
  appointment: Appointment
  my_consent: boolean | null
  both_consented: boolean
}
export type VisitPage<T = Visit> = { items: T[]; total: number; page: number; page_size: number }
export type Patient = { full_name: string; gender: string; blood_group: string }

class SessionExpired extends Error {}
export class ResourceUnavailable extends Error {}
export class NotFound extends ResourceUnavailable {}
export class VersionConflict extends Error {}

export const client = new QueryClient({
  defaultOptions: { queries: { staleTime: 30000, retry: false } },
  queryCache: new QueryCache({
    onError(error) {
      if (error instanceof SessionExpired) setSession(null)
    },
  }),
})

export function setSession(account: Account | null) {
  void client.cancelQueries({ queryKey: ["session"] })
  client.removeQueries({ predicate: (query) => query.queryKey[0] !== "session" })
  client.setQueryData(["session"], account)
}

export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const response = await fetch(import.meta.env.VITE_API_URL + "/api" + path, {
    credentials: "include",
    headers:
      options.method === "POST" || options.method === "PUT"
        ? { "Content-Type": "application/json", "X-CSRF-Protection": "1" }
        : {},
    ...options,
  })
  if (response.status === 401) {
    if (path === "/auth/me") return null as T
    if (path === "/auth/login") throw Error("Incorrect email or password.")
    if (options.method === "POST" || options.method === "PUT") setSession(null)
    throw new SessionExpired()
  }
  if (!response.ok && path.includes("/document/generate") && response.status !== 409) {
    const messages: Record<number, string> = {
      403: "Check access and both participants’ consent.",
      413: "The transcript or draft exceeds the model limit.",
      422: "No usable facts yet. Wait for more finalized speech.",
      425: "Draft already requested. Wait for new speech or reload the saved notes.",
      429: "AI request or token limit reached. Wait a minute before retrying. Provider limits may last longer.",
      502: "No verified draft returned. Check the transcript or try again.",
      503: "AI provider is not configured.",
      504: "Draft generation timed out.",
    }
    throw Error(messages[response.status] ?? "AI drafting unavailable.")
  }
  if (response.status === 404) throw new NotFound("Record unavailable.")
  if (response.status === 403) throw new ResourceUnavailable("Request failed. Please try again.")
  if (response.status === 409) throw new VersionConflict("Conflict")
  if (!response.ok) throw Error("Request failed. Please try again.")
  return response.status === 204 ? (undefined as T) : response.json()
}

export function roomSocket(id: string, channel: "signal" | "audio" | "transcript") {
  const url = new URL(
    import.meta.env.VITE_API_URL + "/api/consultations/" + id + "/" + channel,
    location.href,
  )
  url.protocol = url.protocol === "https:" ? "wss:" : "ws:"
  return new WebSocket(url)
}
