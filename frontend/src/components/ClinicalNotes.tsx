import { useNavigate } from "react-router-dom"
import { refreshVisits } from "./RoomAction"
import type { DraftStatus } from "./LiveTranscript"
import { useEffect, useLayoutEffect, useRef, useState } from "react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useForm } from "react-hook-form"
import { BookOpenText, Sparkles } from "lucide-react"
import { api, VersionConflict } from "@/services/api"
import { labels, names, notesSchema, type Notes, type Draft } from "@/features/clinicalNotes"
import { Button } from "./ui/button"

type ReviewCommand = { action: "snapshot" | "approve" | "resolve" | "reject"; path?: string }
type Assistance = { ai?: DraftStatus; review: boolean; viewEvidence: (ids: string[]) => void }

function NoteText({ value, ...props }: React.ComponentProps<"textarea">) {
  const input = useRef<HTMLTextAreaElement>(null)
  useLayoutEffect(() => {
    const el = input.current!
    if (CSS.supports("field-sizing", "content")) return
    function fit() {
      el.style.height = "auto"
      el.style.height = el.scrollHeight + 2 + "px"
    }
    fit()
    const observer = new ResizeObserver(fit)
    observer.observe(el)
    return () => observer.disconnect()
  }, [value])
  return (
    <textarea
      {...props}
      ref={input}
      value={value}
      rows={1}
      className="block w-full resize-none overflow-hidden rounded-md border border-slate-200 px-3 py-2 text-sm leading-5 outline-none [field-sizing:content] focus:border-teal-600 focus:ring-1 focus:ring-teal-600 read-only:bg-slate-50"
    />
  )
}

type EditorProps = {
  initial: Draft | null
  path: string
  onDirty: (dirty: boolean) => void
  reload: () => void
  generated: (draft: Draft) => void
}

function Editor({
  initial,
  path,
  onDirty,
  reload,
  generated,
  review,
  ai,
  viewEvidence,
}: EditorProps & Assistance) {
  const navigate = useNavigate()
  const cache = useQueryClient()
  const { watch, setValue, reset } = useForm<Notes>({ defaultValues: initial?.content ?? {} })
  const values = watch()
  const approved = initial?.status === "APPROVED"
  const [confirmed, setConfirmed] = useState(false)
  const filled = names.filter((key) => values[key]?.value.trim())
  const critical = filled.filter(
    (key) => key !== "complaint" && values[key]?.review_status !== "REVIEWED",
  )
  const unresolved = filled.some(
    (key) => values[key]?.verification_warning && values[key]?.review_status !== "REVIEWED",
  )
  const count = filled.length
  const errors =
    notesSchema.safeParse(
      Object.fromEntries(
        names
          .filter((key) => values[key] && values[key]?.value !== initial?.content[key]?.value)
          .map((key) => [key, values[key]]),
      ),
    ).error?.issues ?? []
  const snapshot = JSON.stringify(values)
  const [saved, setSaved] = useState(() => ({
    snapshot: JSON.stringify(initial?.content ?? {}),
    version: initial?.version ?? 0,
  }))
  const [status, setStatus] = useState<"idle" | "saving" | "conflict" | "failed">("idle")
  const generation = useMutation({
    mutationFn: () => api<Draft>(path + "/generate?version=" + saved.version, { method: "POST" }),
    onSuccess: generated,
    onError: (error) => {
      if (error instanceof VersionConflict) setStatus("conflict")
    },
    retry: false,
  })
  const decision = useMutation({
    mutationFn: (command: ReviewCommand) =>
      api<Draft>(path + (command.action === "approve" ? "/approve" : "/review"), {
        method: "POST",
        body: JSON.stringify({
          version: saved.version,
          ...(command.action === "approve" ? { confirmed, verified_fields: critical } : command),
        }),
      }),
    onSuccess: (doc, command) => {
      setConfirmed(false)
      if (command.action === "snapshot") {
        navigate("/doctor/appointments")
        return
      }
      if (command.action === "approve") {
        refreshVisits()
        generated(doc)
        void cache.invalidateQueries({ queryKey: ["room"] })
        return
      }
      reset(doc.content)
      setSaved({ snapshot: JSON.stringify(doc.content), version: doc.version })
    },
    onError: (error) => {
      if (error instanceof VersionConflict) setStatus("conflict")
    },
  })
  const dirty = snapshot !== saved.snapshot || status === "saving"
  useEffect(() => {
    if (!ai || ai.version <= saved.version || dirty || generation.isPending || status !== "idle")
      return
    const abort = new AbortController()
    api<Draft>(path, { signal: abort.signal })
      .then((next) => {
        if (!abort.signal.aborted && next.version > saved.version) generated(next)
      })
      .catch(() => {
        if (!abort.signal.aborted) setStatus("conflict")
      })
    return () => abort.abort()
  }, [ai, dirty, generation.isPending, status, saved.version, path, generated])
  useEffect(() => {
    if (dirty) setConfirmed(false)
    onDirty(dirty)
    if (!dirty) return
    const warn = (event: BeforeUnloadEvent) => {
      event.preventDefault()
      event.returnValue = true
    }
    window.addEventListener("beforeunload", warn)
    return () => window.removeEventListener("beforeunload", warn)
  }, [dirty, onDirty])
  // Serialize writes. Edits made during a request are saved against its returned version.
  useEffect(() => {
    if (!dirty || errors.length || status !== "idle") return
    const timer = window.setTimeout(async () => {
      setStatus("saving")
      try {
        const result = await api<Draft>(path, {
          method: saved.version ? "PUT" : "POST",
          body: JSON.stringify({
            content: JSON.parse(snapshot),
            version: saved.version || undefined,
          }),
        })
        setSaved({ snapshot, version: result.version })
        setStatus("idle")
      } catch (error) {
        setStatus(error instanceof VersionConflict ? "conflict" : "failed")
      }
    }, 650)
    return () => window.clearTimeout(timer)
  }, [dirty, errors.length, path, saved.version, snapshot, status])
  const disabled =
    dirty || !!errors.length || status !== "idle" || decision.isPending || !saved.version
  return (
    <form className="panel overflow-hidden" onSubmit={(event) => event.preventDefault()}>
      <div className="space-y-2 border-b border-slate-200 px-4 py-3">
        <div className="flex items-center justify-between text-sm">
          <strong>
            {approved ? "Approved" : review ? "Clinical documentation" : "Draft"}{" "}
            {saved.version > 0 && "· v" + saved.version}
          </strong>
          <span
            role="status"
            className={
              errors.length || status === "conflict" || status === "failed"
                ? "text-red-700"
                : "text-primary"
            }
          >
            {status === "conflict"
              ? "Version conflict"
              : status === "failed"
                ? "Save failed"
                : errors.length
                  ? "Check highlighted fields"
                  : status === "saving"
                    ? "Saving…"
                    : dirty
                      ? "Unsaved changes"
                      : saved.version
                        ? "All changes saved"
                        : "Ready to edit"}
          </span>
        </div>
        <p className="text-xs text-slate-600">
          {count} populated {count === 1 ? "field" : "fields"} · Last AI update{" "}
          {ai?.updated ? new Date(ai.updated).toLocaleTimeString() : "—"}
        </p>
        {!review && (
          <Button
            type="button"
            disabled={dirty || !!errors.length || status !== "idle" || generation.isPending}
            onClick={() => generation.mutate()}
            className="bg-primary text-white hover:bg-teal-800"
          >
            {generation.isPending
              ? "Generating AI draft…"
              : generation.isError
                ? "Retry AI draft"
                : "Generate AI Draft"}
          </Button>
        )}
        {approved && (
          <p className="font-medium text-teal-800">
            Approved on {new Date(initial.approved_at!).toLocaleString()} · Read only
          </p>
        )}
        {generation.isError && status !== "conflict" && (
          <p role="alert" className="text-sm text-amber-800">
            {generation.error.message || "Draft unavailable."} Manual editing is available.
          </p>
        )}
        {status === "failed" && (
          <Button type="button" onClick={() => setStatus("idle")}>
            Retry save
          </Button>
        )}
        {status === "conflict" && (
          <div role="alert" className="space-y-2 text-sm text-amber-800">
            <p>A newer version exists. Autosave paused. Copy any local changes before reloading.</p>
            <Button
              type="button"
              onClick={() => {
                if (window.confirm("Discard unsaved changes and load the saved version?")) reload()
              }}
            >
              Reload latest version
            </Button>
          </div>
        )}
      </div>

      <fieldset className="space-y-3 p-4" disabled={decision.isPending || generation.isPending}>
        {names.map((key) => {
          const item = values[key]
          const label = labels[key]
          const warning = item?.review_status !== "REVIEWED" && item?.verification_warning
          const refs = item?.transcript_segment_ids ?? []
          return (
            <div
              key={key}
              className={
                item?.source === "AI" && ai?.version === saved.version && ai.changes.includes(key)
                  ? "rounded-md bg-teal-50/50"
                  : " "
              }
            >
              <div className="mb-1 flex items-center gap-2 text-sm">
                <label className="font-medium" htmlFor={"note-" + key}>
                  {label}
                </label>
                {item?.source === "AI" && (
                  <span className="flex items-center gap-1 text-xs text-teal-700">
                    <Sparkles size={12} />
                    AI
                  </span>
                )}
                {!!refs.length && (
                  <button
                    type="button"
                    aria-label={"View evidence for " + label}
                    title="View evidence"
                    className="rounded p-1 text-teal-700 hover:bg-teal-50"
                    onClick={() => viewEvidence(refs)}
                  >
                    <BookOpenText size={15} />
                  </button>
                )}
                {review && !approved && item?.source === "AI" && (
                  <button
                    type="button"
                    className="ml-auto text-xs text-slate-500 hover:text-red-700"
                    disabled={disabled}
                    onClick={() => decision.mutate({ action: "reject", path: key })}
                  >
                    Reject
                  </button>
                )}
              </div>
              <NoteText
                id={"note-" + key}
                value={item?.value ?? ""}
                readOnly={approved}
                placeholder={
                  key === "comments" && !approved
                    ? "History, current medications, allergies and vitals · Shared on approval"
                    : undefined
                }
                onChange={(event) => {
                  const value = event.target.value
                  setValue(key, {
                    value: value.trim() ? value : "",
                    state: value.trim() ? "PRESENT" : "MISSING",
                    source: "MANUAL",
                    locked: true,
                    review_status: "UNREVIEWED",
                    transcript_segment_ids: refs,
                    verification_warning: value.trim() ? item?.verification_warning : undefined,
                  })
                }}
              />
              {errors
                .filter((issue) => issue.path[0] === key)
                .map((issue) => (
                  <p key={issue.message} role="alert" className="text-xs text-red-700">
                    {issue.message}
                  </p>
                ))}
              {warning && !approved && (
                <p className="mt-1 text-xs text-amber-900">
                  {warning}{" "}
                  {review && (
                    <button
                      disabled={disabled}
                      type="button"
                      className="font-semibold underline"
                      onClick={() => decision.mutate({ action: "resolve", path: key })}
                    >
                      Resolve warning
                    </button>
                  )}
                </p>
              )}
            </div>
          )
        })}
      </fieldset>
      {initial?.original_notes && (
        <details className="px-4 pb-4 text-sm">
          <summary>Original notes · Doctor only</summary>
          <p className="whitespace-pre-wrap break-words">{initial.original_notes}</p>
        </details>
      )}
      {review && !approved && (
        <div className="space-y-2 rounded-lg bg-slate-50 p-3 text-sm">
          {unresolved && (
            <p className="text-amber-900">Resolve flagged warnings before confirming.</p>
          )}
          <label className="flex items-start gap-2">
            <input
              className="mt-1 accent-teal-700"
              type="checkbox"
              disabled={disabled || unresolved}
              checked={confirmed}
              onChange={(e) => setConfirmed(e.target.checked)}
            />
            <span>
              {critical.length > 0 &&
                "I verified " + critical.map((key) => labels[key]).join(", ") + ". "}
              I confirm all seven fields are ready to share with the patient.
            </span>
          </label>
          <div className="flex flex-wrap gap-2">
            <Button
              type="button"
              disabled={disabled}
              onClick={() => decision.mutate({ action: "snapshot" })}
            >
              Save and continue later
            </Button>
            <Button
              type="button"
              className="bg-primary text-white hover:bg-teal-800"
              disabled={disabled || !confirmed || unresolved}
              onClick={() => decision.mutate({ action: "approve" })}
            >
              Review and Confirm
            </Button>
          </div>
          <p className="text-xs text-slate-600">
            Approval locks this version. Comments are visible to the patient.
          </p>
          {decision.isError && status !== "conflict" && (
            <p role="alert" className="text-red-700">
              Unable to save this action. Check related fields and try again.
            </p>
          )}
        </div>
      )}
    </form>
  )
}

export default function ClinicalNotes({
  id,
  onDirty,
  ...assist
}: Assistance & {
  id: string
  onDirty: (dirty: boolean) => void
}) {
  const cache = useQueryClient()
  const path = "/consultations/" + id + "/document"
  const { data, isError, refetch } = useQuery({
    queryKey: ["document", id],
    queryFn: ({ signal }) => api<Draft | null>(path, { signal }),
    staleTime: Infinity,
    gcTime: 0,
  })
  if (data === undefined)
    return (
      <div className="panel p-4">
        {isError ? (
          <Button onClick={() => void refetch()}>Retry loading notes</Button>
        ) : (
          "Loading clinical notes…"
        )}
      </div>
    )
  return (
    <Editor
      {...assist}
      key={data?.version ?? 0}
      initial={data}
      path={path}
      onDirty={onDirty}
      generated={(draft) => cache.setQueryData(["document", id], draft)}
      reload={() => void refetch()}
    />
  )
}

export function ReadOnlyNotes({ content }: { content: Notes }) {
  return (
    <section className="panel space-y-4 p-5">
      <h2 className="font-semibold">Clinical notes</h2>
      {names.map((key) => (
        <label key={key} className="block space-y-1 text-xs font-semibold text-slate-600">
          {labels[key]}
          <NoteText readOnly value={content[key]?.value || ""} placeholder="Not recorded" />
        </label>
      ))}
    </section>
  )
}
