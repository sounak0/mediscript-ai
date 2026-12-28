export async function health() {
  const response = await fetch(import.meta.env.VITE_API_URL + "/health/ready", {
    signal: AbortSignal.timeout(5000), cache: "no-store"
  })
  if (![200, 503].includes(response.status)) throw Error("API unavailable")
  const { checks } = await response.json()
  if (typeof checks?.postgres !== "boolean" || typeof checks.redis !== "boolean")
    throw Error("Invalid health response")
  return [true, checks.postgres, checks.redis] as boolean[]
}
