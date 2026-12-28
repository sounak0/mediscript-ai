import { useMutation } from "@tanstack/react-query"
import { useNavigate } from "react-router-dom"
import { api, client, type Room, type Appointment } from "@/services/api"
import { Button } from "./ui/button"

export function refreshVisits(refetchType: "active" | "none" = "none") {
  void client.invalidateQueries({ queryKey: ["visits"], refetchType })
  void client.invalidateQueries({ queryKey: ["summary"], refetchType })
}

export function RoomAction({ visit, doctor = false }: { visit: Appointment; doctor?: boolean }) {
  const navigate = useNavigate()
  const active = visit.status === "IN_PROGRESS"
  const enter = useMutation({
    mutationFn: () =>
      api<Room>(
        doctor
          ? "/consultations/" + visit.consultation_id + "/start"
          : "/appointments/" + visit.id + "/join",
        { method: "POST" },
      ),
    onSuccess(room) {
      navigate((doctor ? "/consultation/" : "/waiting/") + room.id)
      refreshVisits()
    },
    onError: () => refreshVisits("active"),
  })
  const fresh = useMutation({
    mutationFn: () =>
      api<Room>("/consultations/" + visit.consultation_id + "/end?new_appointment=true", {
        method: "POST",
      }),
    onSuccess() {
      refreshVisits("active")
      navigate("/doctor", { state: { freshVisit: true } })
    },
    onError: () => refreshVisits("active"),
  })
  return (
    <div>
      <Button
        className={
          "border-primary bg-primary text-white hover:bg-teal-800 " +
          (doctor ? "mb-1 px-2 py-1 text-xs" : "")
        }
        disabled={enter.isPending || fresh.isPending}
        onClick={() =>
          active ? navigate("/consultation/" + visit.consultation_id) : enter.mutate()
        }
      >
        {enter.isPending
          ? "Opening…"
          : active
            ? doctor
              ? "Resume consultation"
              : "Open workspace"
            : doctor
              ? "Start consultation"
              : "Join consultation"}
      </Button>
      {doctor && active && (
        <button
          type="button"
          disabled={fresh.isPending}
          className="block pb-1 text-xs font-semibold text-primary hover:underline"
          onClick={() => {
            if (
              window.confirm(
                "End the current consultation and schedule a new one now? The existing record will be kept for review. The patient must join again and both participants must consent again for transcription.",
              )
            )
              fresh.mutate()
          }}
        >
          {fresh.isPending ? "Scheduling…" : "New consultation"}
        </button>
      )}
      {fresh.isError && (
        <p role="alert">Couldn’t schedule a new consultation. Check the appointment status.</p>
      )}
      {enter.isError && (
        <p role="alert" className="text-xs text-red-700">
          Couldn't open room. Check the appointment and retry.
        </p>
      )}
    </div>
  )
}
