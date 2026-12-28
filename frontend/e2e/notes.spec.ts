import { test, expect } from "@playwright/test"
import { loadEnv } from "vite"

test.skip(process.env.RUN_ROOM_TEST !== "1", "Requires a fresh disposable seeded stack.")
test.use({
  launchOptions: { args: ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"] },
})

test("manual clinical notes autosave, restore, validate and detect conflicts without consent", async ({
  page,
}) => {
  const env = loadEnv("development", "..", ["DEMO_PASSWORD", "FRONTEND_PORT", "BACKEND_PORT"])
  const origin = "http://localhost:" + env.FRONTEND_PORT
  const api = "http://localhost:" + env.BACKEND_PORT + "/api"
  const headers = { "X-CSRF-Protection": "1", Origin: origin }
  async function login(alias: string) {
    const response = await page.request.post(api + "/auth/login", {
      headers,
      data: { email: alias + "@example.test", password: env.DEMO_PASSWORD },
    })
    expect(response.ok()).toBe(true)
  }
  await login("patient10")
  const visits = await (await page.request.get(api + "/appointments")).json()
  const room = await (
    await page.request.post(api + "/appointments/" + visits.items[0].id + "/join", { headers })
  ).json()
  const path = api + "/consultations/" + room.id
  await login("doctor1")
  expect((await page.request.post(path + "/start", { headers })).ok()).toBe(true)
  let writes = 0
  page.on("request", (req) => {
    if (req.url() === path + "/document" && ["POST", "PUT"].includes(req.method())) writes++
  })
  const segment = crypto.randomUUID()
  await page.route(path + "/transcript", (route) =>
    route.fulfill({
      json: [
        {
          id: segment,
          start_time_ms: 17000,
          sequence_number: 1,
          speaker_role: "PATIENT",
          text: "Mild symptoms.",
        },
      ],
    }),
  )
  await page.goto(origin + "/consultation/" + room.id)
  const notes = page.getByRole("tab", { name: "Clinical Notes" })
  await notes.click()
  await expect(page.locator("form textarea")).toHaveCount(7)
  const symptoms = page.getByLabel("Complaint", { exact: true })
  await symptoms.first().pressSequentially("Demo complaint")
  const saved = page.getByText("All changes saved")
  await expect(saved).toBeVisible()
  expect(writes).toBe(1)
  // Hold one save open while a second edit arrives. Both must survive the reload.
  let release!: () => void
  const hold = new Promise<void>((resolve) => {
    release = resolve
  })
  await page.route(
    path + "/document",
    async (route) => {
      await hold
      await route.continue()
    },
    { times: 1 },
  )
  await page.getByLabel("Follow Up", { exact: true }).first().fill("Two days")
  await expect(page.getByText("Saving…")).toBeVisible()
  await symptoms.first().fill("Revised complaint")
  release()
  await expect(saved).toBeVisible()
  expect(writes).toBe(3)
  const meds = page.getByLabel("Prescription", { exact: true })
  const height = await meds.evaluate((el) => el.clientHeight)
  await meds.fill("First example\nSecond example")
  await expect.poll(() => meds.evaluate((el) => el.clientHeight)).toBeGreaterThan(height)
  await page.getByRole("tab", { name: "Live Transcript" }).click()
  await notes.click()
  await expect(saved).toBeVisible()
  await page.reload()
  await notes.click()
  await expect(symptoms.first()).toHaveValue("Revised complaint")
  await expect(page.getByLabel("Follow Up", { exact: true }).first()).toHaveValue("Two days")
  await expect(meds).toHaveValue("First example\nSecond example")
  const comments = page.getByLabel("Comments", { exact: true })
  await comments.fill("x".repeat(32001))
  await expect(page.getByText("Use at most 32,000 characters.")).toBeVisible()
  await page.route(path + "/document", (route) => route.fulfill({ status: 503 }), { times: 1 })
  await comments.fill("96")
  await expect(page.getByText("Save failed")).toBeVisible()
  await expect(comments).toHaveValue("96")
  await page.getByText("Retry save").click()
  await expect(saved).toBeVisible()
  const doc = await (await page.request.get(path + "/document")).json()
  expect(doc.content.comments.locked).toBe(true)
  doc.content.comments.value = "98"
  expect(
    (
      await page.request.put(path + "/document", {
        headers,
        data: { version: doc.version, content: doc.content },
      })
    ).ok(),
  ).toBe(true)
  await comments.fill("97")
  await expect(page.getByText("Version conflict")).toBeVisible()
  await expect(comments).toHaveValue("97")
  page.once("dialog", (dialog) => dialog.accept())
  await page.getByText("Reload latest version").click()
  await expect(comments).toHaveValue("98")
  const generate = path + "/document/generate?version=*"
  await page.route(generate, (route) => route.fulfill({ status: 429 }), { times: 1 })
  await page.getByRole("button", { name: "Generate AI Draft" }).click()
  await expect(page.getByText(/AI request or token limit reached/)).toBeVisible()
  await expect(comments).toBeEditable()
  const latest = await (await page.request.get(path + "/document")).json()
  latest.version++
  latest.content.diagnosis = {
    value: "Mild",
    state: "PRESENT",
    locked: false,
    source: "AI",
    review_status: "UNREVIEWED",
    transcript_segment_ids: [segment],
    verification_warning: "Verify severity.",
  }
  await page.route(generate, (route) => route.fulfill({ json: latest }), { times: 1 })
  await page.getByText("Retry AI draft").click()
  await expect(page.locator("form").getByText("AI", { exact: true })).toBeVisible()
  await expect(page.getByText("Verify severity.")).toBeVisible()
  await expect(symptoms.first()).toHaveValue("Revised complaint")
  await page.getByRole("button", { name: "View evidence for Diagnosis" }).click()
  const highlighted = page.locator('article[data-evidence="true"]')
  await expect(highlighted).toContainText("Patient")
  await expect(highlighted).toContainText("0:17")
  await expect(highlighted).toContainText("Mild symptoms.")
  await page.request.post(path + "/end", { headers })
})
