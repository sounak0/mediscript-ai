import { z } from "zod"

const field = z.object({
  value: z
    .string()
    .max(32000, "Use at most 32,000 characters.")
    .regex(/^[^\0]*$/, "Remove invalid characters."),
  state: z.enum(["PRESENT", "MISSING", "DENIED", "UNCERTAIN"]),
  source: z.enum(["MANUAL", "AI"]),
  locked: z.boolean(),
  review_status: z.enum(["UNREVIEWED", "REVIEWED"]),
  transcript_segment_ids: z.array(z.uuid()),
  verification_warning: z.string().optional(),
})

export const labels = {
  complaint: "Complaint",
  diagnosis: "Diagnosis",
  prescription: "Prescription",
  follow_up: "Follow Up",
  other_rx: "Other Rx",
  comments: "Comments",
  outcome: "Outcome",
} as const
export const names = Object.keys(labels) as (keyof typeof labels)[]
export const notesSchema = z.partialRecord(z.enum(names), field)
export type Notes = z.infer<typeof notesSchema>
export type Draft = {
  content: Notes
  version: number
  status: string
  approved_at?: string
  original_notes?: string
}
