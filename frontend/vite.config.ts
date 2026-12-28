import { defineConfig, loadEnv } from "vite"
import react from "@vitejs/plugin-react"
import tailwindcss from "@tailwindcss/vite"
import { resolve } from "node:path"

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, "..", ["FRONTEND_PORT", "BACKEND_PORT", "VITE_API_URL", "APP_ENV"])
  return {
    plugins: [react(), tailwindcss()],
    resolve: { alias: { "@": resolve("src") } },
    server: { port: Number(env.FRONTEND_PORT || 5173), strictPort: true },
    define: {
      "import.meta.env.VITE_API_URL": JSON.stringify(
        env.VITE_API_URL || "http://localhost:" + (env.BACKEND_PORT || 8000),
      ),
      "import.meta.env.VITE_DEMO": JSON.stringify(
        mode === "development" && (env.APP_ENV || "development") === "development",
      ),
    },
  }
})
