const { _electron: electron } = require("../../frontend/node_modules/playwright")
const { expect } = require("../../frontend/node_modules/@playwright/test")
const path = require("node:path")
const os = require("node:os")
const fs = require("node:fs/promises")

async function start(root) {
  const instance = await electron.launch({
    executablePath: require("electron"), args: [path.join(__dirname, "entry.cjs")],
    env: { ...process.env, SPUR_TEST_ROOT: root }, timeout: 20000,
  })
  const page = await instance.firstWindow()
  page.setDefaultTimeout(8000)
  page.on("pageerror", error => console.error(error))
  page.on("console", msg => { if (msg.type() === "error") console.error(msg.text()) })
  return { instance, page }
}

async function run() {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), "spur-test-"))
  let current
  try {
    current = await start(root)
    const { instance, page } = current
    await expect(page.getByText("组建你的科研团队")).toBeVisible()
    expect(page.url()).toBe("spur://desk/")
    expect(await page.evaluate(() => [typeof process, typeof require])).toEqual(["undefined", "undefined"])
    const starter = await page.evaluate(async () => {
      const api = window.spur
      const { value: initial } = await api.scanSkills()
      const { value } = await api.addStarter("coverage")
      const review = await api.reviewSkill(value.slug)
      const bad = await api.openSkills("..")
      return { count: initial.items.length, files: review.value.count, error: bad.error }
    })
    expect(starter).toMatchObject({ count: 0, files: 4, error: expect.stringContaining("技能列表") })
    await page.getByRole("button", { name: /Nora.*统计方法审查/ }).click()
    await page.getByRole("dialog").getByRole("button", { name: "创建成员" }).click()
    await page.locator(".person-heading button").click()
    const editor = page.getByLabel("消息内容")
    await editor.fill("需要哪些数据？")
    await editor.press("Enter")
    await expect(editor).toHaveValue("")
    const draft = "这条计划还没有发出"
    await editor.fill(draft)
    await instance.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0].close())
    await expect(page.locator(".answer .markdown")).toContainText("还需要题号清单")
    expect(await instance.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows().length)).toBe(1)
    await expect(editor).toHaveValue(draft)
    await instance.close()
    current = await start(root)
    await expect(current.page.locator(".answer .markdown")).toContainText("还需要题号清单")
    await expect(current.page.locator(".answer .markdown")).toHaveCount(1)
    console.log("OK: isolated window, role, background answer, retained draft, restart and single delivery")
  } finally {
    await current?.instance.close().catch(() => undefined)
    await fs.rm(root, { recursive: true, force: true, maxRetries: 5 })
  }
}

run().catch(error => { console.error(error); process.exitCode = 1 })
