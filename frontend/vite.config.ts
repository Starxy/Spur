import { defineConfig } from "vite"
import react from "@vitejs/plugin-react"

export default defineConfig(({ mode }) => ({
  plugins: [react()],
  server: { host: "127.0.0.1" },
  build: { license: mode === "desktop" ? { fileName: "frontend-licenses.md" } : false },
}))
