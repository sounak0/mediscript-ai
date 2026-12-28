import { execFileSync } from "node:child_process"
import { chromium, test, expect, type Page } from "@playwright/test"
import { loadEnv } from "vite"

test.skip(
  process.env.RUN_ROOM_TEST !== "1",
  "Starts a visit. Run against a disposable seeded database.",
)

test("two-party media, consent, rejoin and termination", async () => {
  const browser = await chromium.launch({
    args: ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"],
  })
  test.setTimeout(90000)
  const env = loadEnv("development", "..", ["DEMO_PASSWORD", "FRONTEND_PORT"])
  const origin = "http://localhost:" + env.FRONTEND_PORT
  const patient = await browser.newPage({ permissions: ["camera", "microphone"] })
  const doctor = await browser.newPage()
  for (const page of [patient, doctor]) {
    await page.addInitScript(() => {
      const inspection = {
        peers: [] as RTCPeerConnection[],
        tracks: [] as MediaStreamTrack[],
        sockets: [] as WebSocket[],
        speech: [] as WebSocket[],
        localOnly: true,
      }
      Object.assign(window, { inspection })
      window.RTCPeerConnection = class extends RTCPeerConnection {
        constructor(config?: RTCConfiguration) {
          super(config)
          inspection.peers.push(this)
        }
      }
      window.WebSocket = class extends WebSocket {
        constructor(url: string | URL, protocols?: string | string[]) {
          super(url, protocols)
          if (String(url).includes("/signal")) inspection.sockets.push(this)
          if (String(url).includes("/audio")) inspection.speech.push(this)
        }
      }
      const create = AudioContext.prototype.createMediaStreamSource
      AudioContext.prototype.createMediaStreamSource = function (stream) {
        const [audio] = stream.getAudioTracks()
        if (stream.getTracks().length !== 1 || !inspection.tracks.includes(audio))
          inspection.localOnly = false
        return create.call(this, stream)
      }
      const open = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices)
      navigator.mediaDevices.getUserMedia = async (constraints) => {
        const stream = await open(constraints)
        inspection.tracks.push(...stream.getTracks())
        return stream
      }
    })
  }
  const login = async (page: Page, role: string) => {
    await page.goto(origin)
    await page.getByRole("button", { name: role }).click()
    await page.locator("#password").fill(env.DEMO_PASSWORD)
    await page.getByRole("button", { name: "Sign in" }).click()
  }
  await Promise.all([login(patient, "Patient"), login(doctor, "Doctor")])
  await doctor.getByLabel("Patient search").fill("Mira")
  await expect(doctor.getByText("Mira Kapoor")).toBeVisible()
  await patient.getByRole("button", { name: "Join consultation" }).click()
  await patient
    .getByRole("button", { name: "Mute microphone", exact: true })
    .click({ timeout: 7000 })
  await expect(patient.getByText("Unmute microphone")).toBeVisible()
  await patient.getByText("Turn camera off").click()
  await patient.getByText("Turn camera on").click()
  await patient.getByText("Unmute microphone").click()
  const statusUrl = "**/api/consultations/" + patient.url().split("/").pop()
  await patient.route(statusUrl, (route) =>
    route.fulfill({ status: 404, json: { detail: "Consultation not found" } }),
  )
  await expect(patient.getByText(/Room unavailable/)).toBeVisible({ timeout: 8000 })
  await released(patient)
  await patient.unroute(statusUrl)
  await patient.getByRole("button", { name: "Retry", exact: true }).click()
  await expect(patient.getByRole("button", { name: "Mute microphone", exact: true })).toBeVisible()
  await expect
    .poll(() => patient.locator("video").evaluate((v) => !!(v as HTMLVideoElement).srcObject))
    .toBe(true)
  const stream = await patient
    .locator("video")
    .evaluateHandle((v) => (v as HTMLVideoElement).srcObject as MediaStream)
  const url = patient.url()
  await patient.getByText("Accept", { exact: true }).click()
  await expect(patient.getByText("Withdraw consent")).toBeVisible()
  await patient.getByText("Leave waiting room").click()
  await expect(patient.getByText("Join consultation")).toBeVisible()
  await expect.poll(() => stream.evaluate((s) => s.active)).toBe(false)
  await patient.context().clearPermissions()
  await patient.evaluate(() => {
    navigator.mediaDevices.getUserMedia = async () => {
      throw new DOMException("Permission denied", "NotAllowedError")
    }
  })
  await patient.getByText("Join consultation").click()
  await expect(patient).toHaveURL(url)
  await expect(patient.getByText(/Camera permission denied/)).toBeVisible()
  await expect(patient.getByText(/Microphone permission denied/)).toBeVisible()
  await expect(patient.getByText(/Your choice · Not granted/)).toBeVisible()
  await patient.context().grantPermissions(["camera", "microphone"])
  await patient.reload()
  await patient.getByRole("button", { name: "Mute microphone", exact: true }).click()
  await patient.getByText("Turn camera off").click()
  const start = doctor.getByRole("button", { name: "Start consultation" })
  await expect(start).toBeVisible({ timeout: 12000 })
  await doctor.getByRole("link", { name: "Waiting", exact: true }).click()
  await doctor.getByText("Decline", { exact: true }).click()
  await expect(doctor.getByText(/Your choice · Not granted/)).toBeVisible()
  await start.click()
  const workspace = url.replace("/waiting/", "/consultation/")
  for (const page of [patient, doctor]) {
    await expect(page).toHaveURL(workspace, { timeout: 10000 })
    await expect(page.getByText("Transcription not authorized")).toBeVisible()
    expect(await page.evaluate(() => window.inspection.speech.length)).toBe(0)
    await page.getByText("Accept", { exact: true }).click()
  }
  await expect(patient.getByText("Both participants have consented")).toBeVisible({
    timeout: 10000,
  })
  await expect(patient.getByRole("tab", { name: "Live Transcript" })).toHaveCount(0)
  await doctor.getByRole("tab", { name: "Live Transcript" }).click()
  await expect(doctor.getByRole("log")).toBeVisible()
  if (process.env.RUN_SPEECH_TEST === "1") {
    await expect(doctor.getByText("Ready for speech")).toBeVisible({ timeout: 30000 })
    const speech = execFileSync("espeak-ng", [
      "--stdout",
      "-v",
      "en-us",
      "-s",
      "145",
      "Good morning. Please rest today.",
    ])
    await expect(doctor.getByTestId("audio-stats")).toBeVisible({ timeout: 12000 })
    await doctor.evaluate(async (base64) => {
      // Substitute only the synthetic PCM payload. Keep the authenticated socket and capture clock.
      const context = new OfflineAudioContext(1, 16000, 16000)
      const wav = Uint8Array.from(atob(base64), (c) => c.charCodeAt(0))
      const samples = (await context.decodeAudioData(wav.buffer)).getChannelData(0)
      const ws = window.inspection.speech.at(-1)!
      const send = ws.send.bind(ws)
      let i = 0
      ws.send = (packet) => {
        if (packet instanceof ArrayBuffer) {
          const data = new DataView(packet)
          for (let offset = 20; offset < packet.byteLength; offset += 2)
            data.setInt16(offset, (samples[i++] ?? 0) * 32767, true)
        }
        send(packet)
      }
    }, speech.toString("base64"))
    await expect(doctor.getByRole("log").getByText(/morning/i)).toBeVisible({ timeout: 30000 })
  }
  if (process.env.RUN_DRAFT_TEST === "1") {
    await doctor.getByRole("tab", { name: "Clinical Notes" }).click()
    await expect(doctor.getByText("1 populated field", { exact: false })).toBeVisible({
      timeout: 15000,
    })
    await expect(doctor.getByLabel("Other Rx", { exact: true })).toHaveValue(/rest/i)
    await doctor.getByRole("button", { name: "View evidence for Other Rx" }).click()
    await expect(doctor.locator('article[data-evidence="true"]')).toContainText(/rest/i)
  }
  await doctor.getByRole("tab", { name: "Visit details" }).click()
  const audioStats = (page: Page) => page.getByTestId("audio-stats")
  await expect(audioStats(doctor)).toContainText("DOCTOR", { timeout: 12000 })
  expect(await patient.evaluate(() => window.inspection.speech.length)).toBe(0)
  await patient.getByText("Withdraw consent").click()
  await expect(audioStats(doctor)).toHaveCount(0, { timeout: 5000 })
  await expect(doctor.getByText("Transcription not authorized")).toBeVisible({ timeout: 10000 })
  await expect(doctor.getByText("Consultation in progress")).toBeVisible()
  await expect(patient.getByText("Unmute microphone")).toBeVisible()
  await expect(patient.getByText("Turn camera on")).toBeVisible()
  await patient.getByText("Unmute microphone").click()
  await patient.getByText("Turn camera on").click()
  async function flow(page: Page) {
    await expect
      .poll(
        () =>
          page.evaluate(async () => {
            const pc = window.inspection.peers.at(-1)
            if (pc?.connectionState !== "connected") return false
            const stats = await pc.getStats()
            let audio = false,
              video = false
            stats.forEach((r) => {
              if (r.type !== "inbound-rtp") return
              if (r.kind === "audio" && r.packetsReceived > 0 && r.totalAudioEnergy > 0)
                audio = true
              if (r.kind === "video" && r.framesDecoded > 2) video = true
            })
            return audio && video
          }),
        { timeout: 15000 },
      )
      .toBe(true)
    await expect
      .poll(() =>
        page
          .locator("video[aria-label='Remote video']")
          .evaluate(
            (v) => !(v as HTMLVideoElement).paused && (v as HTMLVideoElement).videoWidth > 0,
          ),
      )
      .toBe(true)
  }
  async function released(page: Page) {
    await expect
      .poll(() =>
        page.evaluate(() => {
          const { tracks, peers, sockets } = window.inspection
          return (
            tracks.length > 0 &&
            tracks.every((t) => t.readyState === "ended") &&
            peers.every((p) => p.connectionState === "closed") &&
            [...sockets, ...window.inspection.speech].every(
              (s) => s.readyState === WebSocket.CLOSED,
            )
          )
        }),
      )
      .toBe(true)
  }
  await Promise.all([flow(patient), flow(doctor)])
  await patient.getByText("Accept", { exact: true }).click()
  for (const [page, role] of [
    [patient, "PATIENT"],
    [doctor, "DOCTOR"],
  ] as const) {
    await expect(audioStats(page)).toContainText(role, { timeout: 10000 })
    await expect(audioStats(page)).toContainText(/Received ([2-9]|[1-9]\d+)/, { timeout: 6000 })
    const processing = await page.evaluate(() => {
      const track = window.inspection.tracks.find((t) => t.kind === "audio")!
      const supported = navigator.mediaDevices.getSupportedConstraints()
      const actual = track.getSettings()
      return (["echoCancellation", "noiseSuppression", "autoGainControl"] as const)
        .filter((key) => supported[key])
        .map((key) => ({ key, requested: track.getConstraints()[key], active: actual[key] }))
    })
    console.log(role, processing)
    for (const option of processing) expect(option.requested).toBe(true)
    expect(await page.evaluate(() => window.inspection.localOnly)).toBe(true)
    expect(
      await page.evaluate(() => window.inspection.tracks.filter((t) => t.kind === "audio").length),
    ).toBe(1)
  }
  await doctor.getByRole("button", { name: "Mute microphone", exact: true }).click()
  await expect(audioStats(doctor)).toHaveCount(0)
  await expect
    .poll(() => doctor.evaluate(() => window.inspection.speech.at(-1)?.readyState))
    .toBe(3)
  await expect(audioStats(patient)).toBeVisible()
  await doctor.getByText("Turn camera off").click()
  const senderStates = () =>
    doctor.evaluate(() =>
      window.inspection.peers
        .at(-1)
        ?.getSenders()
        .map((s) => s.track?.enabled),
    )
  expect(await senderStates()).toEqual([false, false])
  const previous = await doctor.evaluate(() => {
    window.inspection.sockets.at(-1)!.close(4100)
    return window.inspection.peers.length
  })
  await expect
    .poll(() => doctor.evaluate(() => window.inspection.peers.length), { timeout: 10000 })
    .toBeGreaterThan(previous)
  await expect
    .poll(() => doctor.evaluate(() => window.inspection.peers.at(-1)?.connectionState), {
      timeout: 12000,
    })
    .toBe("connected")
  expect(await senderStates()).toEqual([false, false])
  await doctor.getByText("Turn camera on").click()
  await doctor.getByText("Unmute microphone").click()
  await Promise.all([flow(patient), flow(doctor)])
  await patient.getByText("Leave call").click()
  await released(patient)
  await expect(doctor.getByText("Participant disconnected").first()).toBeVisible()
  await patient.getByText("Open workspace").click()
  await Promise.all([flow(patient), flow(doctor)])
  await expect(audioStats(doctor)).toBeVisible({ timeout: 8000 })
  await expect(audioStats(patient)).toBeVisible({ timeout: 8000 })
  await doctor.getByText("End consultation").click()
  await expect(doctor.getByRole("heading", { name: "Consultation review" })).toBeVisible()
  await expect(patient).toHaveURL(origin + "/patient")
  await Promise.all([released(patient), released(doctor)])
  if (process.env.RUN_DRAFT_TEST === "1") {
    await expect(doctor.getByText(/Final draft ready/)).toBeVisible({ timeout: 25000 })
    await expect(doctor).toHaveURL(/\/review\//)
    await doctor.getByLabel("Search transcript").fill("unrelated")
    await expect(doctor.getByText("No matching speech.")).toBeVisible()
    await doctor.getByRole("button", { name: "View evidence for Other Rx" }).click()
    await expect(doctor.locator('article[data-evidence="true"]')).toContainText(/rest/i)
    await doctor.getByLabel("Follow Up", { exact: true }).fill("Synthetic follow-up")
    await expect(doctor.getByText("All changes saved")).toBeVisible()
    const confirm = doctor.getByRole("checkbox")
    await expect(confirm).toBeEnabled()
    await doctor.getByText("Save and continue later").click()
    await expect(doctor).toHaveURL(/doctor\/appointments/)
    await doctor.getByLabel("Status", { exact: true }).selectOption("UNDER_REVIEW")
    await doctor
      .locator(
        'a[href="' + new URL(workspace).pathname.replace("/consultation/", "/review/") + '"]',
      )
      .click()
    await expect(doctor.getByRole("heading", { name: "Consultation review" })).toBeVisible()
    await confirm.check()
    await doctor.getByText("Review and Confirm", { exact: true }).click()
    await expect(doctor.getByText(/Read only/)).toBeVisible()
    await patient.reload()
    await patient
      .getByRole("heading", { name: "Approved consultation summaries" })
      .locator("..")
      .getByRole("button")
      .first()
      .click()
    await expect(patient.getByText("Synthetic follow-up")).toBeVisible()
    await doctor.getByText("Back to dashboard").click()
    await doctor.getByRole("link", { name: "Consultation History" }).click()
    await doctor.getByRole("searchbox", { name: "Patient name", exact: true }).fill("nonexistent")
    await doctor.getByRole("button", { name: "Apply filters" }).click()
    await expect(doctor.getByText("No consultations found.")).toBeVisible()
    await doctor.getByRole("button", { name: "Clear", exact: true }).click()
    for (const page of [patient, doctor]) {
      const download = page.waitForEvent("download")
      await page.getByRole("link", { name: "Download PDF" }).first().click()
      expect((await download).suggestedFilename()).toBe("consultation-summary.pdf")
    }
    await doctor.getByRole("link", { name: "View record" }).first().click()
    await expect(doctor.getByText(/Read only/)).toBeVisible()
  }
  await patient.close()
  await browser.close()
})

declare global {
  interface Window {
    inspection: {
      peers: RTCPeerConnection[]
      tracks: MediaStreamTrack[]
      sockets: WebSocket[]
      speech: WebSocket[]
      localOnly: boolean
    }
  }
}

test("a fresh consultation keeps the previous record and requires new consent", async ({
  page,
}) => {
  const env = loadEnv("development", "..", ["DEMO_PASSWORD", "FRONTEND_PORT", "BACKEND_PORT"])
  const origin = "http://localhost:" + env.FRONTEND_PORT
  const api = "http://localhost:" + env.BACKEND_PORT + "/api"
  const headers = { "X-CSRF-Protection": "1", Origin: origin }
  async function login(alias: string) {
    expect(
      (
        await page.request.post(api + "/auth/login", {
          headers,
          data: { email: alias + "@example.test", password: env.DEMO_PASSWORD },
        })
      ).ok(),
    ).toBe(true)
  }
  await login("patient12")
  const appointments = api + "/appointments?active_only=true"
  const visit = (await (await page.request.get(appointments)).json()).items[0]
  const join = async (id: string) =>
    (await page.request.post(api + "/appointments/" + id + "/join", { headers })).json()
  const previous = await join(visit.id)
  await login("doctor1")
  const path = api + "/consultations/" + previous.id
  expect((await page.request.post(path + "/start", { headers })).ok()).toBe(true)
  await page.goto(origin + "/doctor/appointments")
  await page.getByLabel("Patient search").fill(visit.patient.full_name)
  await expect(page.getByRole("button", { name: "Resume consultation" })).toBeVisible()
  page.once("dialog", (dialog) => dialog.accept())
  await page.getByRole("button", { name: "New consultation", exact: true }).click()
  await expect(page.getByText(/New appointment scheduled/)).toBeVisible()
  expect((await (await page.request.get(path)).json()).status).toBe("ENDED")
  await login("patient12")
  await page.goto(origin + "/patient")
  await expect(page.getByText("New consultation", { exact: false })).toBeVisible()
  const next = (await (await page.request.get(appointments)).json()).items[0]
  expect(next.id).not.toBe(visit.id)
  const fresh = await join(next.id)
  expect(fresh.id).not.toBe(previous.id)
  expect(fresh.both_consented).toBe(false)
})
