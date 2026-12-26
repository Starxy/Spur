import { defineConfig } from "@playwright/test"

const baseURL = process.env.SPUR_BROWSER_TEST_URL
if (!baseURL || !/^http:\/\/127\.0\.0\.1:\d+$/.test(baseURL)) {
  throw new Error("Run python scripts/run_tests.py tests/browser.py inside backend/.")
}
export default defineConfig({
  testDir: "./e2e",
  outputDir: "playwright-report/results",
  workers: 1,
  timeout: 30000,
  use: { baseURL, browserName: "chromium", viewport: { width: 1440, height: 940 } },
})
