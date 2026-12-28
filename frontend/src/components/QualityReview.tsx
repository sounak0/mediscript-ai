import { useState } from "react"
import { Link, useNavigate } from "react-router-dom"
import { useMutation, useQueryClient } from "@tanstack/react-query"
import { ArrowUpRight, X } from "lucide-react"
import { api } from "@/services/api"
import { band, dimensions, reportPath, useReport, type Report } from "@/services/quality"
import { Button } from "./ui/button"
import { Feedback } from "./AdminRecords"
import { TranscriptLine } from "./LiveTranscript"

export function Score({
  value,
  onClick,
  label,
  compact = false,
}: {
  value: number | null
  onClick: () => void
  label: string
  compact?: boolean
}) {
  const b = band(value)
  return (
    <button
      type="button"
      onClick={onClick}
      title={b.label}
      aria-label={label + " · " + (value?.toFixed(2) ?? "Unrated") + " · " + b.label}
      className={
        "inline-flex items-center gap-1 whitespace-nowrap rounded-lg px-2.5 py-1.5 text-xs font-semibold tabular-nums hover:underline " +
        b.style
      }
    >
      {value === null ? (
        "Unrated"
      ) : (
        <>
          <span className="text-sm">{Number(value.toFixed(2))}</span>
          {!compact && <span>/10 · {b.label}</span>}
        </>
      )}
      <ArrowUpRight size={13} />
    </button>
  )
}
export function Notice({ simulated }: { simulated: boolean }) {
  return (
    <p className="text-xs text-slate-600">
      <strong className={simulated ? "text-amber-800" : "text-primary"}>
        {simulated ? "Simulated demo · No LLM ratings" : "AI-assisted assessments"}
      </strong>{" "}
      · Human oversight required
    </p>
  )
}
const actions = {
  FLAG: "Flag for review",
  COMMENT: "Add comment",
  CONFIRM: "Confirm",
  DISPUTE: "Dispute",
  COMPLETE: "Complete review",
}
function HumanReview({ report }: { report: Report }) {
  const [comment, set] = useState("")
  const client = useQueryClient()
  const path = reportPath(report.consultation_id)
  const save = useMutation({
    mutationFn: (action: string) =>
      api<void>("/admin/" + path + "/review", {
        method: "POST",
        body: JSON.stringify({ evaluation_id: report.id, action, comment }),
      }),
    onSuccess: async () => {
      set("")
      await client.invalidateQueries({ queryKey: ["admin", path] })
      await client.invalidateQueries({
        predicate: (q) => String(q.queryKey[1]).startsWith("quality/"),
      })
    },
  })
  return (
    <section className="panel space-y-3 p-5">
      <h2 className="font-semibold">Human review</h2>
      {report.reviews.map((event, i) => (
        <div key={i} className="border-l-2 border-teal-600 pl-3 text-sm">
          <strong>{event.action}</strong> · {event.reviewer} ·{" "}
          {new Date(event.created_at).toLocaleString()}
          <p className="whitespace-pre-wrap break-words">{event.comment}</p>
        </div>
      ))}
      <textarea
        className="field h-20 w-full py-2"
        aria-label="Review comment"
        placeholder="Add a review comment"
        maxLength={2000}
        value={comment}
        onChange={(event) => set(event.target.value)}
      />
      <div className="flex flex-wrap gap-2">
        {Object.entries(actions).map(([key, label]) => (
          <Button
            key={key}
            disabled={save.isPending || (key === "COMMENT" && !comment.trim())}
            onClick={() => save.mutate(key)}
          >
            {label}
          </Button>
        ))}
      </div>
      {save.isError && (
        <p role="alert">Could not save this decision. Refresh the evaluation and retry.</p>
      )}
    </section>
  )
}

function Context({ report, ids }: { report: Report; ids: string[] }) {
  const room = report.consultation_id
  const rows = report.turn_order.map((id, i) => {
    if (!id) return null
    const source = report.segments[id] ?? report.context[id]
    return { ...source, id, sequence_number: i + 1, speaker_role: source.speaker }
  })
  const cited = new Set(ids)
  const positions = rows.flatMap((r, i) => (r && cited.has(r.id) ? [i] : []))
  if (!positions.length || positions.length !== cited.size)
    return <p>Source segments unavailable.</p>
  const visible = new Set(positions.flatMap((i) => [i - 1, i, i + 1]))
  return (
    <section className="space-y-3">
      <h3 className="font-semibold">Supporting conversation</h3>
      {rows.map((row, i) =>
        row && visible.has(i) ? (
          <div key={row.id}>
            {i > 0 && !visible.has(i - 1) && <p className="text-center text-slate-400">…</p>}
            <TranscriptLine row={row} highlight={cited.has(row.id)} />
          </div>
        ) : null,
      )}
      <Button asChild>
        <Link to={"/admin/consultations/" + room} state={{ evidence: ids }}>
          View Full Conversation <ArrowUpRight size={15} />
        </Link>
      </Button>
    </section>
  )
}

function Finding({ report, initial }: { report: Report; initial?: string }) {
  const navigate = useNavigate()
  const params = report.evaluation_details.parameters ?? []
  const [name, set] = useState(
    initial ??
      [...params].filter((p) => p.score !== null).sort((a, b) => a.score! - b.score!)[0]?.name,
  )
  const p = params.find((p) => p.name === name)
  return (
    <div className="space-y-5">
      <Notice simulated={report.simulated} />
      <div>
        <p className="text-xs text-slate-500">
          Consultation · {report.consultation_id.slice(0, 8)}
        </p>
        <h2 className="text-lg font-bold">{report.doctor.name}</h2>
      </div>
      {!initial && (
        <div className="space-y-2">
          <Score
            label="Open overall assessment"
            value={report.overall_score}
            onClick={() =>
              navigate("/admin/consultations/" + report.consultation_id, {
                state: { quality: true },
              })
            }
          />
          <p>{report.evaluation_details.summary}</p>
        </div>
      )}
      <Link
        className="font-medium text-primary underline"
        to={"/admin/consultations/" + report.consultation_id}
        state={{ quality: true }}
      >
        Open evaluation & review
      </Link>
      {p ? (
        <>
          <select
            className="field w-full"
            aria-label="Parameter"
            value={p.name}
            onChange={(e) => set(e.target.value)}
          >
            {params.map((item) => (
              <option key={item.name} value={item.name}>
                {dimensions[item.name]}
              </option>
            ))}
          </select>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="font-semibold">{dimensions[p.name]}</h3>
            <Score
              value={p.score}
              label="Show supporting evidence"
              onClick={() => document.getElementById("support")?.scrollIntoView()}
            />
          </div>
          <div className="space-y-2 rounded-xl bg-slate-50 p-4">
            <h3 className="font-semibold">
              {report.simulated ? "Simulated assessment" : "AI assessment"}
            </h3>
            <p>{p.reason}</p>
            {p.evidence.map((ev, i) => (
              <div key={i}>
                {ev.explanation !== p.reason && <p>{ev.explanation}</p>}
                {ev.omission && (
                  <div className="mt-2 space-y-1 text-amber-900">
                    <p>
                      <strong>Missing</strong> · {ev.missing}
                    </p>
                    <p>
                      <strong>Why it mattered</strong> · {ev.relevance}
                    </p>
                  </div>
                )}
              </div>
            ))}
          </div>
          {p.improvement && (
            <p>
              <strong>Improvement suggestion</strong>
              <br />
              {p.improvement}
            </p>
          )}
          <div id="support">
            {p.evidence.length ? (
              <Context report={report} ids={p.evidence.flatMap((item) => item.segment_ids)} />
            ) : (
              <p>No supporting excerpts available.</p>
            )}
          </div>
        </>
      ) : (
        <p>{report.evaluation_status.replaceAll("_", " ")}</p>
      )}
    </div>
  )
}

export function EvidenceDrawer({
  room,
  evaluationId,
  parameter,
  close,
  report,
}: {
  room: string
  evaluationId?: string | null
  parameter?: string
  close: () => void
  report?: Report
}) {
  return (
    <dialog
      aria-label="Consultation evidence"
      ref={(node) => {
        if (node && !node.open) node.showModal()
      }}
      onClose={close}
      className="fixed inset-y-0 right-0 left-auto m-0 h-dvh max-h-none w-full max-w-xl overflow-y-auto bg-white p-6 leading-6 text-slate-800 shadow-xl backdrop:bg-slate-950/40"
    >
      <div className="mb-4 flex items-center justify-between border-b border-slate-200 pb-3">
        <h2 className="text-lg font-bold">Consultation evidence</h2>
        <Button aria-label="Close evidence" onClick={close}>
          <X size={16} />
        </Button>
      </div>
      {report ? (
        <Finding report={report} initial={parameter} />
      ) : (
        <LoadFinding room={room} evaluationId={evaluationId} parameter={parameter} />
      )}
    </dialog>
  )
}
function LoadFinding({
  room,
  parameter,
  evaluationId,
}: {
  room: string
  parameter?: string
  evaluationId?: string | null
}) {
  const { data, isError, refetch } = useReport(room)
  if (isError || data === undefined)
    return <Feedback retry={isError ? () => refetch() : undefined} />
  if (data && data.id !== evaluationId)
    return <p>The evaluation changed. Reload the consultation list.</p>
  return data ? <Finding report={data} initial={parameter} /> : <p>No evaluation is available.</p>
}

export function Assessment({ room }: { room: string }) {
  const { data, isError, refetch } = useReport(room)
  const [selected, select] = useState<string>()
  const retry = useMutation({
    mutationFn: () => api("/admin/" + reportPath(room) + "/retry", { method: "POST" }),
    onSuccess: () => refetch(),
  })
  if (isError || data === undefined)
    return <Feedback retry={isError ? () => refetch() : undefined} />
  if (!data)
    return <p className="panel p-6">No evaluation is available for this transcript revision.</p>
  const d = data.evaluation_details
  const params = d.parameters ?? []
  return (
    <div className="space-y-4">
      <section className="panel space-y-3 p-5">
        <h1 className="font-bold">
          Consultation · {room.slice(0, 8)} · {data.doctor.name} · {data.patient.name}
        </h1>
        <Notice simulated={data.simulated} />
        <div className="flex flex-wrap items-center gap-3">
          <h2 className="text-lg font-bold">Overall quality</h2>
          <Score
            value={data.overall_score}
            label="Overall consultation score"
            onClick={() => select("overall")}
          />
          <span className="text-xs text-slate-500">
            {data.evaluation_status.replaceAll("_", " ")} · {Math.round((d.coverage ?? 0) * 100)}%
            parameter coverage
          </span>
        </div>
        <p>{d.summary}</p>
        <p className="text-xs text-slate-500">
          {data.model_name} · {data.prompt_version} · Transcript revision {data.transcript_revision}
        </p>
        {data.evaluation_status === "FAILED" && (
          <Button disabled={retry.isPending} onClick={() => retry.mutate()}>
            Retry evaluation
          </Button>
        )}
        {retry.isError && <p role="alert">Unable to retry evaluation.</p>}
      </section>
      {params.length > 0 && (
        <section className="panel grid gap-4 p-5 md:grid-cols-3">
          {(
            [
              ["Strengths", d.strengths],
              ["Improvement areas", d.improvement_areas],
              ["Review flags", d.review_flags],
            ] as const
          ).map(([title, items]) => (
            <div key={title}>
              <h3 className="mb-2 font-semibold">{title}</h3>
              {items?.length ? items.map((item, i) => <p key={i}>{item}</p>) : "None recorded"}
            </div>
          ))}
        </section>
      )}
      {["COMPLETED", "INSUFFICIENT_EVIDENCE"].includes(data.evaluation_status) && (
        <HumanReview report={data} />
      )}
      <div className="grid gap-3 lg:grid-cols-2">
        {params.map((p) => (
          <section key={p.name} className="panel space-y-2 p-5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="font-semibold">{dimensions[p.name]}</h3>
              <Score label={dimensions[p.name]} value={p.score} onClick={() => select(p.name)} />
            </div>
            {p.status !== "APPLICABLE" && (
              <p className="text-xs text-slate-500">{p.status.replaceAll("_", " ")}</p>
            )}
            <p>{p.reason}</p>
            {p.improvement && <p className="text-slate-600">Suggestion · {p.improvement}</p>}
            {!!p.evidence.length && (
              <button className="font-semibold text-primary" onClick={() => select(p.name)}>
                View evidence
              </button>
            )}
          </section>
        ))}
      </div>
      {selected && (
        <EvidenceDrawer
          room={room}
          report={data}
          parameter={selected === "overall" ? undefined : selected}
          close={() => select(undefined)}
        />
      )}
    </div>
  )
}
