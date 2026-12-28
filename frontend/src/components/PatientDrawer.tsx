import { useEffect, useRef } from "react"
import { useQuery } from "@tanstack/react-query"
import { CalendarDays, UserRound, X } from "lucide-react"
import { Button } from "./ui/button"
import { api, statuses, type Patient, type Visit } from "@/services/api"

export function PatientDrawer({
  visit,
  when,
  close,
  userId,
}: {
  visit: Visit
  when: string
  close: () => void
  userId: string
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    dialog.current?.showModal()
  }, [])
  const { data, isError, refetch } = useQuery({
    queryKey: ["patient", userId, visit.patient.id],
    queryFn: ({ signal }) => api<Patient>("/patients/" + visit.patient.id, { signal }),
  })
  return (
    <dialog
      ref={dialog}
      aria-labelledby="details"
      onClose={close}
      onClick={(e) => {
        if (e.target === dialog.current) close()
      }}
      className="fixed inset-y-0 right-0 left-auto m-0 h-dvh max-h-none w-full max-w-md bg-white text-inherit shadow-xl backdrop:bg-slate-900/30"
    >
      <div className="min-h-full">
        <header className="flex items-center justify-between border-b border-slate-200 p-6">
          <h2 id="details" className="text-lg font-semibold">
            Patient details
          </h2>
          <button
            aria-label="Close details"
            onClick={close}
            className="rounded-lg p-2 hover:bg-slate-100"
          >
            <X size={20} />
          </button>
        </header>
        <div className="space-y-7 p-6">
          <h3 className="flex items-center gap-3 text-xl font-semibold">
            <UserRound className="size-11 rounded-full bg-teal-50 p-2.5 text-primary" />
            {visit.patient.full_name}
          </h3>
          {data ? (
            <dl className="grid grid-cols-3 gap-2 rounded-xl bg-slate-50 p-4">
              {[
                ["Age", visit.age],
                ["Gender", data.gender],
                ["Blood group", data.blood_group],
              ].map(([label, value]) => (
                <div key={label}>
                  <dt className="text-xs text-slate-500">{label}</dt>
                  <dd className="mt-1 font-semibold">{value}</dd>
                </div>
              ))}
            </dl>
          ) : isError ? (
            <p role="alert">
              Couldn’t load patient. <Button onClick={() => refetch()}>Retry</Button>
            </p>
          ) : (
            <div className="h-20 animate-pulse rounded-lg bg-slate-100" />
          )}
          <div className="border-t border-slate-200 pt-6">
            <h3 className="mb-4 flex items-center gap-2 font-semibold">
              <CalendarDays size={17} className="text-primary" />
              Appointment
            </h3>
            <p>{when}</p>
            <p className="mt-1 text-slate-500">{statuses[visit.status]}</p>
          </div>
          <div>
            <h3 className="mb-2 font-semibold">Reason for consultation</h3>
            <p>{visit.reason_for_visit}</p>
          </div>
        </div>
      </div>
    </dialog>
  )
}
