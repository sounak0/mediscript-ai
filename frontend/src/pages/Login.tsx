import { useState, useRef } from "react"
import { useMutation } from "@tanstack/react-query"
import {
  ShieldCheck,
  ArrowRight,
  Eye,
  EyeOff,
  LockKeyhole,
  Mail,
  Stethoscope,
  UserRound,
} from "lucide-react"
import { Button } from "@/components/ui/button"
import { Brand } from "@/components/Brand"
import { api, setSession, type Account } from "@/services/api"

export function Login() {
  const form = useRef<HTMLFormElement>(null)
  const [visible, show] = useState(false)
  const [email, setEmail] = useState("")
  const login = useMutation({
    mutationFn: () =>
      api<Account>("/auth/login", {
        method: "POST",
        body: JSON.stringify(Object.fromEntries(new FormData(form.current!))),
      }),
    onSuccess: setSession,
    gcTime: 0,
  })
  return (
    <main className="grid min-h-dvh place-items-center px-4 py-10">
      <div className="w-full max-w-[430px]">
        <div className="mb-7 flex justify-center">
          <Brand />
        </div>
        <section className="panel p-6 sm:p-9">
          <h1 className="text-2xl font-bold tracking-tight">Welcome back</h1>
          <p className="mt-1.5 text-sm text-slate-500">Sign in to your MediScribe AI account.</p>
          <form
            ref={form}
            className="mt-7 space-y-5"
            onSubmit={(e) => {
              e.preventDefault()
              login.mutate()
            }}
          >
            <label className="block font-medium">
              Email address
              <span className="relative mt-2 block">
                <Mail className="field-icon" size={17} />
                <input
                  className="field w-full pl-10"
                  type="email"
                  autoComplete="username"
                  name="email"
                  placeholder="you@example.com"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  required
                  maxLength={254}
                />
              </span>
            </label>
            <div>
              <label htmlFor="password" className="font-medium">
                Password
              </label>
              <div className="relative mt-2">
                <LockKeyhole className="field-icon" size={17} />
                <input
                  id="password"
                  className="field w-full px-10"
                  type={visible ? "text" : "password"}
                  autoComplete="current-password"
                  name="password"
                  placeholder="Enter your password"
                  maxLength={256}
                  required
                />
                <button
                  type="button"
                  aria-label={visible ? "Hide password" : "Show password"}
                  className="absolute inset-y-0 right-0 px-3 text-slate-500"
                  onClick={() => show(!visible)}
                >
                  {visible ? <EyeOff size={18} /> : <Eye size={18} />}
                </button>
              </div>
            </div>
            {login.isError && (
              <p role="alert" className="text-red-700">
                {login.error.message === "Failed to fetch"
                  ? "Cannot reach the server. Please retry."
                  : login.error.message}
              </p>
            )}
            <Button
              className="h-11 w-full border-primary bg-primary font-semibold text-white hover:bg-teal-800"
              disabled={login.isPending}
            >
              {login.isPending ? "Signing in…" : "Sign in"}
              <ArrowRight size={17} />
            </Button>
          </form>
          {import.meta.env.DEV && import.meta.env.VITE_DEMO && (
            <div className="mt-7 border-t border-slate-200 pt-5">
              <h2 className="text-xs font-semibold tracking-wide text-slate-500 uppercase">
                Demo accounts
              </h2>
              <div className="my-3 grid grid-cols-3 gap-2">
                {(
                  [
                    ["Doctor", "doctor1", Stethoscope],
                    ["Patient", "patient09", UserRound],
                    ["Admin", "admin", ShieldCheck],
                  ] as const
                ).map(([label, alias, Icon]) => (
                  <Button
                    disabled={login.isPending}
                    key={label}
                    onClick={() => {
                      login.reset()
                      setEmail(alias + "@example.test")
                      document.getElementById("password")?.focus()
                    }}
                  >
                    <Icon size={16} className="text-primary" />
                    {label}
                  </Button>
                ))}
              </div>
              <p className="text-xs leading-5 text-slate-500">
                Select a role to fill the email, then enter your local demo password.
              </p>
            </div>
          )}
        </section>
        <p className="mt-6 text-center text-xs text-slate-500">
          Prototype environment · Synthetic data only
        </p>
      </div>
    </main>
  )
}
