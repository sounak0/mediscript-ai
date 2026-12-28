import { useQuery } from "@tanstack/react-query"
import { api } from "./api"
import type { Segment } from "@/components/LiveTranscript"
import type { Notes } from "@/features/clinicalNotes"

export type Options = {
  timezone: string
  reviewer: boolean
  development: boolean
  doctors: { id: string; full_name: string; specialization: string }[]
}
export type Filters = {
  start?: string
  end?: string
  doctor_id?: string
  specialization?: string
  patient_id?: string
  status?: string
  search?: string
  page?: number
  sort?: string
  descending?: boolean
}
export type Row = { id: string; [key: string]: string | number | null }
export type Detail = {
  doctor: string
  patient: string
  specialization: string
  qualification: string
  gender: string
  date_of_birth: string
  date: string
  status: string
  duration: number | null
  reason: string
  notes: string | null
  segments: Segment[]
  content: Notes
}
type Point = { name: string; count: number; duration?: number | null }
export type Dashboard = {
  metrics: Record<string, number | null>
  daily: Point[]
  hours: Point[]
  doctors: Point[]
  statuses: Point[]
  recent: Row[]
}

export function useAdmin<T>(path: string, filters: Filters = {}, enabled = true) {
  return useQuery({
    enabled,
    queryKey: ["admin", path, filters],
    queryFn: ({ signal }) =>
      api<T>("/admin/" + path, { method: "POST", body: JSON.stringify(filters), signal }),
    gcTime: 0,
    staleTime: 0,
    refetchOnWindowFocus: false,
  })
}
