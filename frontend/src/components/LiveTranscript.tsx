import { useQuery } from "@tanstack/react-query"
import {
  memo,
  useCallback,
  lazy,
  Suspense,
  type ReactNode,
  useEffect,
  useRef,
  useState,
} from "react"
import { Captions, Stethoscope, ClipboardPenLine } from "lucide-react"
import { api, roomSocket } from "@/services/api"

export type DraftStatus = {
  state: string
  version: number
  updated: string | null
  changes: string[]
  skipped_fields: string[]
  incomplete: boolean
  revision: number
}

const ClinicalNotes = memo(lazy(() => import("./ClinicalNotes")))

export type Segment = {
  id: string
  speaker_role: "DOCTOR" | "PATIENT"
  start_time_ms: number
  sequence_number: number
  text: string
}

const labels: Record<string, string> = {
  connecting: "Connecting to transcript…",
  ready: "Ready for speech",
  unclear: "Unclear speech",
  loading: "Loading speech model…",
  unavailable: "Speech model unavailable",
  delayed: "Transcription delayed",
  disconnected: "Transcription worker disconnected",
  failed: "Audio processing failed",
  offline: "Transcript connection lost. Reconnecting…",
  paused: "Paused · Both participants must consent",
}

function timestamp(ms: number) {
  const seconds = Math.floor(ms / 1000)
  return Math.floor(seconds / 60) + ":" + String(seconds % 60).padStart(2, "0")
}

export function LiveTranscript({
  id,
  consent,
  review = false,
  children,
  onDirty,
}: {
  id: string
  consent: boolean
  review?: boolean
  children: ReactNode
  onDirty: (dirty: boolean) => void
}) {
  const [evidence, setEvidence] = useState<string[]>([])
  const [notice, setNotice] = useState("")
  const {
    data: draft,
    refetch,
    isError: statusError,
  } = useQuery({
    queryKey: ["draft-status", id],
    queryFn: ({ signal }) => api<DraftStatus>("/consultations/" + id + "/draft-status", { signal }),
    staleTime: 0,
    gcTime: 0,
    refetchInterval: (query) =>
      review && (!query.state.data || ["processing", "queued"].includes(query.state.data.state))
        ? 1500
        : false,
  })
  const finishing =
    review && !statusError && (!draft || ["processing", "queued"].includes(draft.state))
  const [tab, setTab] = useState(review ? 2 : 0)
  const [editing, setEditing] = useState(review)
  const open = review || tab === 1
  const [search, setSearch] = useState("")
  const [state, setState] = useState("connecting")
  const [segments, setSegments] = useState<Segment[]>([])
  const list = useRef<HTMLDivElement>(null)
  const viewEvidence = useCallback((ids: string[]) => {
    setSearch("")
    setEvidence(ids)
    setTab(1)
  }, [])
  useEffect(() => {
    if (review) {
      if (finishing) return
      const controller = new AbortController()
      api<Segment[]>("/consultations/" + id + "/transcript", { signal: controller.signal })
        .then(setSegments)
        .catch(() => {
          if (!controller.signal.aborted) setState("offline")
        })
      return () => controller.abort()
    }
    let stopped = false
    let controller: AbortController
    let retry: number
    let socket: WebSocket
    function merge(rows: Segment[]) {
      setSegments((current) => {
        const unique = new Map(current.map((row) => [row.id, row]))
        for (const row of rows) unique.set(row.id, row)
        return Array.from(unique.values()).sort(
          (a, b) =>
            a.start_time_ms - b.start_time_ms ||
            a.speaker_role.localeCompare(b.speaker_role) ||
            a.sequence_number - b.sequence_number,
        )
      })
    }
    function connect() {
      controller = new AbortController()
      const ws = roomSocket(id, "transcript")
      socket = ws
      ws.onmessage = ({ data }) => {
        if (stopped) return
        const event = JSON.parse(data)
        if (event.type === "ready") {
          void refetch()
          api<Segment[]>("/consultations/" + id + "/transcript", { signal: controller.signal })
            .then(merge)
            .catch(() => ws.close())
        } else if (event.type === "segment") merge([event.segment])
        else if (event.type === "status") setState(event.state)
        else if (event.type === "ai_started") setNotice("AI is drafting…")
        else if (event.type === "review_warning")
          setNotice("Verification required · Check flagged fields")
        else if (event.type === "ai_failed") {
          setNotice(
            event.code === 429
              ? "AI limit reached. Wait a minute before retrying or continue manually."
              : event.code === 409
                ? "Outdated draft discarded."
                : "AI draft unavailable. Continue manually.",
          )
          void refetch()
        } else if (event.type === "ai_completed") {
          setNotice((current) =>
            current.startsWith("Verification") ? current : "AI draft updated",
          )
          void refetch()
        } else if (event.type === "draft_updated") setNotice("Clinical notes updated")
      }
      ws.onclose = () => {
        controller.abort()
        if (stopped) return
        setState("offline")
        retry = window.setTimeout(connect, 2500)
      }
    }
    connect()
    return () => {
      stopped = true
      controller.abort()
      window.clearTimeout(retry)
      socket.close()
    }
  }, [id, refetch, review, finishing])
  useEffect(() => {
    if (evidence.length && open) {
      list.current?.querySelector('[data-evidence="true"]')?.scrollIntoView({ block: "center" })
    } else if (!review && list.current) list.current.scrollTop = list.current.scrollHeight
  }, [segments, open, evidence, review])
  const status = consent ? state : "paused"
  const warning = !review && !["ready", "connecting", "paused", "unclear"].includes(status)
  return (
    <div
      className={
        review
          ? "grid items-start gap-5 lg:grid-cols-[minmax(0,0.9fr)_minmax(0,1.1fr)]"
          : "space-y-5"
      }
    >
      {!review && (
        <div
          role="tablist"
          aria-label="Consultation"
          className="flex rounded-xl border border-slate-200 bg-white p-1"
        >
          {["Visit details", "Live Transcript", "Clinical Notes"].map((name, index) => {
            const Icon = [Stethoscope, Captions, ClipboardPenLine][index]
            return (
              <button
                key={name}
                role="tab"
                aria-selected={tab === index}
                onClick={() => {
                  setEvidence([])
                  setTab(index)
                  if (index === 2) setEditing(true)
                }}
                className="flex flex-1 items-center justify-center gap-1 rounded-lg px-1 py-2.5 text-xs font-semibold text-slate-600 aria-selected:bg-teal-50 aria-selected:text-primary"
              >
                <Icon className="hidden xl:block" size={15} />
                {name}
              </button>
            )
          })}
        </div>
      )}
      {review && (
        <p role="status" className="panel p-4 text-sm lg:col-span-2">
          {draft?.incomplete && (
            <strong className="block text-amber-800">
              Incomplete transcription · Verify missing or unclear speech manually.
            </strong>
          )}
          {statusError
            ? "Could not verify final drafting status. Check notes manually."
            : !draft || draft.state === "queued"
              ? "Finishing transcription…"
              : draft.state === "processing"
                ? "Preparing final draft…"
                : draft.state === "completed"
                  ? "Final draft ready for doctor review."
                  : draft.state === "no_consent"
                    ? "AI drafting skipped without consent."
                    : "Final AI draft unavailable. Check the notes manually."}
        </p>
      )}
      {!review && (notice || draft?.state === "processing") && (
        <p className="text-sm text-slate-700" role="status">
          {notice || "AI is drafting…"}
        </p>
      )}
      {!!draft?.skipped_fields?.length && (
        <p
          role="status"
          className="rounded-lg bg-amber-50 p-3 text-sm text-amber-900 lg:col-span-2"
        >
          Check the transcript manually. AI skipped unsupported or conflicting information in{" "}
          {draft.skipped_fields.map((field) => field.replaceAll("_", " ")).join(", ")}.
        </p>
      )}
      {tab === 0 && children}
      {editing && !finishing && (
        <div className={review ? "min-w-0 lg:order-2" : ""} hidden={!review && tab !== 2}>
          <Suspense fallback={<p>Loading clinical notes…</p>}>
            <ClinicalNotes
              id={id}
              onDirty={onDirty}
              review={review}
              ai={draft}
              viewEvidence={viewEvidence}
            />
          </Suspense>
        </div>
      )}
      {(open || warning) && (
        <TranscriptPanel
          segments={segments}
          review={review}
          search={search}
          onSearch={setSearch}
          clearEvidence={() => setEvidence([])}
          evidence={evidence}
          list={list}
          state={state}
          status={status}
          warning={warning}
          open={open}
        />
      )}
    </div>
  )
}

export function TranscriptPanel({
  segments,
  review = true,
  search,
  onSearch,
  clearEvidence = () => {},
  evidence = [],
  list,
  state = "",
  status = "",
  warning = false,
  open = true,
}: {
  segments: Segment[]
  review?: boolean
  search: string
  onSearch: (text: string) => void
  clearEvidence?: () => void
  evidence?: string[]
  list?: React.Ref<HTMLDivElement>
  state?: string
  status?: string
  warning?: boolean
  open?: boolean
}) {
  const term = search.trim().toLowerCase()
  const visible = term ? segments.filter((row) => row.text.toLowerCase().includes(term)) : segments
  return (
    <section
      className={review ? "panel min-w-0 overflow-hidden lg:order-1" : "panel overflow-hidden"}
    >
      {review && (
        <div className="space-y-3 p-4">
          <h2 className="font-semibold">Consultation transcript</h2>
          <input
            aria-label="Search transcript"
            placeholder="Search transcript"
            className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            type="search"
            value={search}
            onChange={(event) => {
              clearEvidence()
              onSearch(event.target.value)
            }}
          />
          {term && <p className="text-xs text-slate-600">{visible.length} matching segments</p>}
        </div>
      )}
      <p
        role="status"
        className={
          warning
            ? "bg-amber-50 px-5 py-3 text-sm text-amber-900"
            : "bg-teal-50 px-5 py-3 text-sm text-primary"
        }
      >
        {review && state === "offline"
          ? "Transcript unavailable. Reload to retry."
          : evidence.length
            ? "Supporting conversation · Highlighted below"
            : review
              ? "Finalized conversation"
              : labels[status]}
        {warning && " · Call unaffected"}
      </p>
      {open && (
        <div
          ref={list}
          role="log"
          aria-label="Final transcript"
          className={(review ? "max-h-[65vh]" : "max-h-96") + " space-y-5 overflow-y-auto p-5"}
        >
          {!visible.length && (
            <p className="text-sm text-slate-500">
              {term
                ? "No matching speech."
                : review
                  ? "No finalized speech available."
                  : "Finalized speech will appear here."}
            </p>
          )}
          {visible.map((row) => (
            <TranscriptLine key={row.id} row={row} highlight={evidence.includes(row.id)} />
          ))}
        </div>
      )}
    </section>
  )
}

export function TranscriptLine({ row, highlight }: { row: Segment; highlight: boolean }) {
  return (
    <article
      data-evidence={highlight}
      className="rounded-lg p-2 data-[evidence=true]:bg-amber-100 data-[evidence=true]:ring-1 data-[evidence=true]:ring-amber-400"
    >
      <div className="mb-1.5 flex items-center gap-2 text-xs">
        <span
          className={
            row.speaker_role === "DOCTOR"
              ? "rounded bg-teal-50 px-2 py-1 font-semibold text-teal-800"
              : "rounded bg-indigo-50 px-2 py-1 font-semibold text-indigo-800"
          }
        >
          {row.speaker_role === "DOCTOR" ? "Doctor" : "Patient"}
        </span>
        <span className="tabular-nums text-slate-500">{timestamp(row.start_time_ms)}</span>
      </div>
      <p className="break-words leading-6 text-slate-800">{row.text}</p>
    </article>
  )
}
