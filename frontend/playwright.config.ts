import { defineConfig } from "@playwright/test"

const port = "18967"
const baseURL = "http://127.0.0.1:" + port

export default defineConfig({
  testDir: "./e2e",
  outputDir: "test-results",
  workers: 1,
  timeout: 45000,
  use: { baseURL, browserName: "chromium", viewport: { width: 1440, height: 900 }, locale: "zh-CN" },
  webServer: {
    cwd: "../backend",
    command:
      process.platform === "win32"
        ? ".venv\\Scripts\\python.exe -X utf8 -m tests.simulator"
        : ".venv/bin/python -m tests.simulator",
    env: { SPUR_TEST_PORT: port },
    url: baseURL,
    reuseExistingServer: false,
  },
})
