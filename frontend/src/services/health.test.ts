import { afterEach, expect, it, vi } from "vitest"
import { health } from "./health"

afterEach(() => { vi.unstubAllGlobals() })

it("retains dependency results on 503", async () => {
  vi.stubGlobal("fetch", async () => Response.json({ checks: { postgres: false, redis: true } }, { status: 503 }))
  expect(await health()).toEqual([true, false, true])
})

it("rejects invalid health data", async () => {
  vi.stubGlobal("fetch", async () => Response.json({ checks: {} }))
  await expect(health()).rejects.toThrow()
})
