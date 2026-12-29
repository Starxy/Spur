import { defineConfig } from "vite"
import react from "@vitejs/plugin-react"

export default defineConfig(({ mode }) => ({
  plugins: [react()],
  server: { host: "127.0.0.1" },
  build: {
    license: mode === "desktop" ? { fileName: "frontend-licenses.md" } : false,
    // The desktop protocol loads local fonts and deliberately disallows data: fonts.
    assetsInlineLimit: file => file.endsWith(".woff2") ? false : undefined,
  },
}))
