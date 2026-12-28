import { useQuery } from "@tanstack/react-query"
import { api, NotFound, type VisitPage } from "./api"
import type { Filters } from "./admin"

export const dimensions: Record<string, string> = {
  professionalism: "Professionalism",
  empathy: "Empathy",
  symptom_assessment: "Symptom assessment",
  medical_history: "Medical history",
  communication: "Communication",
  diagnosis: "Diagnosis explanation",
  treatment: "Treatment explanation",
  follow_up: "Follow-up & safety",
  closure: "Closure",
}
export type Criteria = Omit<Filters, "status" | "patient_id"> & {
  minimum?: number
  maximum?: number
  review?: string
  simulated?: boolean
  parameter?: string
  day?: string
  metric?: "evaluated" | "coverage" | "flags" | "pending"
  band?: string
  doctor_min?: number
  doctor_max?: number
  page_size?: number
}
export type Metrics = {
  total: number
  evaluated: number
  score: number | null
  flags: number
  pending: number
}
export type Doctor = Omit<Metrics, "pending"> & {
  id: string
  name: string
  specialization: string
  duration: number | null
  coverage: number
}
export type Dimension = { name: string; score: number | null; count: number; low: number }
export type Phrase = { phrase: string; count: number }
export type Dashboard = {
  metrics: Metrics
  doctors?: VisitPage<Doctor>
  parameters: Dimension[]
  trend: { name: string; score: number }[]
  distribution: { name: string; count: number }[]
  comparison?: Doctor[]
  strengths?: Phrase[]
  improvements?: Phrase[]
}
export type Contribution = {
  id: string
  date: string
  patient_id: string
  doctor: string
  score: number | null
  reason?: string
  review: string
  state: string | null
  evaluation_id: string | null
}
type Evidence = {
  segment_ids: string[]
  explanation: string
  omission: boolean
  missing: string
  relevance: string
}
export type Parameter = {
  name: string
  score: number | null
  status: string
  reason: string
  improvement: string
  evidence: Evidence[]
}
type Excerpt = {
  speaker: "DOCTOR" | "PATIENT"
  text: string
  start_time_ms: number
  end_time_ms: number
}
export type Report = {
  segments: Record<string, Excerpt>
  context: Record<string, Excerpt>
  turn_order: (string | null)[]
  id: string
  consultation_id: string
  simulated: boolean
  doctor: { name: string }
  patient: { name: string }
  overall_score: number | null
  evaluation_status: string
  model_name: string
  prompt_version: string
  transcript_revision: number
  reviews: { action: string; comment: string; created_at: string; reviewer: string }[]
  evaluation_details: {
    coverage?: number
    parameters?: Parameter[]
    strengths?: string[]
    improvement_areas?: string[]
    review_flags?: string[]
    summary?: string
  }
}
export const reportPath = (room: string) => "consultations/" + room + "/evaluation"
export function useReport(room: string) {
  const path = reportPath(room)
  return useQuery({
    queryKey: ["admin", path],
    queryFn: async ({ signal }) => {
      try {
        return await api<Report>("/admin/" + path, { method: "POST", signal })
      } catch (e) {
        if (e instanceof NotFound) return null
        throw e
      }
    },
    gcTime: 0,
    refetchOnWindowFocus: false,
    refetchInterval: (q) =>
      ["QUEUED", "PROCESSING"].includes(q.state.data?.evaluation_status ?? "") ? 5000 : false,
  })
}
export const bands = [
  { label: "Excellent", minimum: 9, color: "#08776c", style: "bg-teal-50 text-teal-800" },
  { label: "Good", minimum: 7, color: "#3977b4", style: "bg-blue-50 text-blue-800" },
  { label: "Needs improvement", minimum: 6, color: "#d38b23", style: "bg-amber-50 text-amber-900" },
  { label: "Priority review", minimum: 0, color: "#c45364", style: "bg-rose-50 text-rose-800" },
  { label: "Unrated", minimum: -1, color: "#94a3b8", style: "bg-slate-100 text-slate-600" },
]
export function band(score: number | null) {
  return bands.find((b) => (score ?? -1) >= b.minimum)!
}
