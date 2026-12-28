import { test, expect } from "@playwright/test"
import { loadEnv } from "vite"

test("live services and recovery after API outage", async ({page}) => {
  const port = loadEnv("development", "..", "FRONTEND_PORT").FRONTEND_PORT || 5173
  await page.goto("http://localhost:" + port + "/status")
  await expect(page.getByText("Online", { exact: true })).toHaveCount(3)
  await page.route("**/health/ready", route => route.abort())
  await page.getByRole("button").click()
  await expect(page.getByText("API unreachable")).toBeVisible()
  await page.unroute("**/health/ready")
  await page.getByRole("button").click()
  await expect(page.getByText("All systems operational")).toBeVisible()
})
