import { fileURLToPath, URL } from "node:url"
import react from "@vitejs/plugin-react"
import { defineConfig } from "vite"

const here = (relative: string) => fileURLToPath(new URL(relative, import.meta.url))

export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    fs: { allow: [here("."), here("../docs/examples/r17/inputs")] },
    proxy: { "/api": "http://127.0.0.1:8000" },
  },
})
