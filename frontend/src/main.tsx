import { lazy, Suspense } from "react"
import { createRoot } from "react-dom/client"
import { QueryClientProvider, useQuery } from "@tanstack/react-query"
import { BrowserRouter, Navigate, Route, Routes, useMatch } from "react-router-dom"
import { api, client, type Account } from "./services/api"
import { Status } from "./pages/Status"
import { Login } from "./pages/Login"
import { DoctorLayout } from "./layouts/DoctorLayout"
import { Button } from "./components/ui/button"
import { PatientDashboard } from "./pages/PatientDashboard"
import { ConsultationRoom } from "./pages/ConsultationRoom"
import "./index.css"

const AdminPortal = lazy(() => import("./pages/AdminPortal"))

function Portal() {
  const review = useMatch("/review/:id")
  const waiting = useMatch("/waiting/:id")
  const workspace = useMatch("/consultation/:id")
  const {
    data: user,
    isPending,
    isError,
    refetch,
  } = useQuery({
    queryKey: ["session"],
    queryFn: ({ signal }) => api<Account | null>("/auth/me", { signal }),
  })
  if (isPending) return <main className="grid min-h-dvh place-items-center">Checking session…</main>
  if (isError && user === undefined)
    return (
      <main className="m-auto max-w-sm space-y-4 py-24 text-center">
        Cannot reach the server. <Button onClick={() => refetch()}>Retry</Button>
      </main>
    )
  if (!user)
    return (
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route path="*" element={<Navigate to="/login" replace />} />
      </Routes>
    )
  if (user.role === "ADMIN")
    return (
      <Suspense fallback={<main className="p-8">Loading portal…</main>}>
        <AdminPortal user={user} />
      </Suspense>
    )
  const room = waiting ?? workspace ?? (user.role === "DOCTOR" ? review : null)
  if (room?.params.id)
    return (
      <ConsultationRoom
        key={user.id + ":" + room.params.id}
        id={room.params.id}
        user={user}
        review={!!review}
        waiting={!!waiting}
      />
    )
  if (user.role === "PATIENT")
    return (
      <Routes>
        <Route path="/patient" element={<PatientDashboard user={user} />} />
        <Route path="*" element={<Navigate to="/patient" replace />} />
      </Routes>
    )
  return (
    <Routes>
      <Route path="/doctor" element={<DoctorLayout user={user} page="Dashboard" />} />
      <Route
        path="/doctor/appointments"
        element={<DoctorLayout user={user} page="Appointments" />}
      />
      <Route
        path="/doctor/history"
        element={<DoctorLayout user={user} page="Consultation History" />}
      />
      <Route path="*" element={<Navigate to="/doctor" replace />} />
    </Routes>
  )
}

createRoot(document.getElementById("root")!).render(
  <QueryClientProvider client={client}>
    <BrowserRouter>
      <Routes>
        <Route path="/status" element={<Status />} />
        <Route path="*" element={<Portal />} />
      </Routes>
    </BrowserRouter>
  </QueryClientProvider>,
)
