import { defineConfig } from "@playwright/test"

// Each suite owns a separate service and temporary database. A newly added
// fixture must never populate the workbench used for the first-run checks.
const suites = [
  { name: "workbench", port: "18967", testMatch: /workbench\.spec\.ts$/ },
  { name: "workflows", port: "18968", testMatch: /workflow\.spec\.ts$/ },
  { name: "resources", port: "18969", testMatch: /resources\.spec\.ts$/ },
  { name: "research", port: "18970", testMatch: /research\.spec\.ts$/ },
  { name: "planning", port: "18971", testMatch: /planning\.spec\.ts$/ },
  { name: "autonomy", port: "18972", testMatch: /autonomy\.spec\.ts$/ },
  { name: "home", port: "18973", testMatch: /home\.spec\.ts$/ },
  { name: "connections", port: "18974", testMatch: /connections\.spec\.ts$/ },
  { name: "members", port: "18975", testMatch: /members\.spec\.ts$/ },
]
const address = (port: string) => "http://127.0.0.1:" + port

export default defineConfig({
  testDir: "./e2e",
  outputDir: "test-results",
  workers: 1,
  timeout: 45000,
  use: { browserName: "chromium", viewport: { width: 1440, height: 900 }, locale: "zh-CN" },
  projects: suites.map(({ port, ...suite }) => ({ ...suite, use: { baseURL: address(port) } })),
  webServer: suites.map(({ name, port }) => ({
    cwd: "../backend",
    command:
      process.platform === "win32"
        ? ".venv\\Scripts\\python.exe -X utf8 -m tests.simulator"
        : ".venv/bin/python -X utf8 -m tests.simulator",
    env: { SPUR_TEST_PORT: port, SPUR_TEST_SETUP: name === "connections" ? "1" : "0" },
    url: address(port),
    reuseExistingServer: false,
  })),
})
