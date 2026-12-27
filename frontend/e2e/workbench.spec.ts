import { readFile } from "node:fs/promises"
import { expect, test, type Page } from "@playwright/test"

const inputs = "../docs/examples/scikg/inputs/"

async function sample(page: Page, name: RegExp) {
  await page.goto("/?view=check")
  await page.getByRole("button", { name: "载入样例" }).click()
  await page.getByRole("dialog").getByRole("button", { name }).click()
}

async function chooseLine(page: Page, line: string) {
  await page.getByRole("button", { name: "选择日志范围" }).click()
  await page.getByLabel("起始行").fill(line)
  await page.getByLabel("结束行").fill(line)
}

async function fits(page: Page) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
}

async function saveReport(page: Page) {
  const download = page.waitForEvent("download")
  await page.getByRole("button", { name: "保存报告" }).click()
  const file = await download
  expect(file.suggestedFilename()).toMatch(/^Spur-scikg-[a-f0-9]{32}\.txt$/)
  return readFile(await file.path(), "utf8")
}

test("load materials, submit, verify a clean report and reopen by task ID", async ({ page }) => {
  const errors: string[] = []
  page.on("pageerror", error => errors.push(error.message))
  await sample(page, /完整导出/)
  await page.getByRole("button", { name: "提交核查" }).click()
  await expect(page.getByRole("heading", { name: "覆盖完整" })).toBeVisible({ timeout: 10000 })
  const task = new URL(page.url()).searchParams.get("task")
  expect(task).toMatch(/^[a-f0-9]{32}$/)
  const id = await page.getByTestId("report-id").textContent()
  await page.reload()
  await expect(page.getByTestId("report-id")).toHaveText(id!)
  await page.getByRole("button", { name: "新建核查" }).click()
  await page.getByRole("button", { name: "按任务号打开" }).click()
  await page.getByLabel("任务号", { exact: true }).fill(task!)
  await page.getByRole("button", { name: "打开任务" }).click()
  await expect(page.getByTestId("report-id")).toHaveText(id!)
  const report = await saveReport(page)
  expect(report).toContain("分子调控网络构建")
  expect(report).toContain("分步组的 48 道开发题")
  expect(report).toContain(id!)
  expect(report).toContain(task!)
  expect(report).toContain("覆盖 48/48")
  expect(report).not.toContain("数据角色诊断")
  expect(errors).toEqual([])
})

test("the three reading methods share the same questions and keep invalid responses", async ({ page }) => {
  const questions = (await readFile(inputs + "questions.csv", "utf8")).trim().split(/\r?\n/).slice(1)
  expect(questions).toHaveLength(48)
  for (const [method, count] of [["直接组", 45], ["示例组", 44], ["完整导出", 43]] as const) {
    await sample(page, new RegExp(method))
    await expect(page.locator(".lines code")).toHaveCount(49)
    const rows = await page.locator(".lines code").allTextContents()
    expect(rows.slice(1).map(line => line.split(",")[0])).toEqual(questions)
    expect(rows.filter(line => line.endsWith(",1"))).toHaveLength(count)
    expect(rows.filter(line => line.endsWith(",0"))).toHaveLength(48 - count)
    await expect(page.getByLabel("核查问题")).toHaveValue(new RegExp(method === "完整导出" ? "分步组" : method))
  }
})

test("window review changes inputs and suggested question without replacing a custom question", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await sample(page, /8 个窗口/)
  const question = page.getByLabel("核查问题")
  await expect(question).toHaveValue(/8 个原文窗口/)
  await expect(page.locator(".lines code")).toHaveCount(9)
  await page.getByRole("button", { name: "移除预期清单" }).click()
  await expect(page.locator(".example-sheet")).toContainText("W01")
  await question.fill("补证后能否回查原文？")
  await page.getByRole("button", { name: "载入样例" }).click()
  await page.getByRole("button", { name: /直接组/ }).click()
  await expect(question).toHaveValue("补证后能否回查原文？")
  await page.getByRole("button", { name: "载入样例" }).click()
  await page.getByRole("button", { name: /8 个窗口/ }).click()
  await page.getByRole("button", { name: "提交核查" }).click()
  await expect(page.getByTestId("report-id")).toBeVisible({ timeout: 10000 })
  await expect(page.getByRole("img", { name: "已覆盖 8 项，应有 8 项" })).toBeVisible()
  await page.getByRole("button", { name: "运行日志", exact: true }).click()
  await expect(page.locator(".lines")).toContainText("B 的表达下降")
  await expect(page.locator(".lines")).toContainText("增强 B 的活性")
  await fits(page)
})

test("vessel links keep their original question, materials and report", async ({ page }) => {
  await page.goto("/?study=vessel&view=check")
  await expect(page.getByLabel("核查问题")).toHaveValue(/甲、乙两组视野/)
  await page.getByRole("button", { name: "载入样例" }).click()
  await page.getByRole("button", { name: /完整导出/ }).click()
  await expect(page.locator(".lines")).toContainText("乙-远")
  await page.getByRole("button", { name: "提交核查" }).click()
  await expect(page.getByTestId("report-id")).toBeVisible({ timeout: 10000 })
  await expect(page.getByRole("img", { name: "已覆盖 4 项，应有 4 项" })).toBeVisible()
  await page.getByRole("link", { name: "与团队讨论" }).click()
  await expect(page.getByTestId("report-id")).toBeVisible()
  expect(new URL(page.url()).searchParams.get("study")).toBe("vessel")
})

test("upload three files on a narrow screen, consent to just line 3 and verify originals", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 })
  const requests: string[] = []
  page.on("request", req => { if (req.url().endsWith("/diagnosis")) requests.push(req.postData()!) })
  await page.goto("/?view=check")
  await page.getByLabel("核查问题").fill("核实缺失的分步组原答 Q48")
  await page.getByLabel("选择预期清单").setInputFiles(inputs + "questions.csv")
  await page.getByLabel("选择结果导出").setInputFiles(inputs + "partial.csv")
  await page.getByLabel("选择运行日志").setInputFiles(inputs + "partial.txt")
  await expect(page.getByText("3 / 3")).toBeVisible()
  await fits(page)
  await page.getByRole("button", { name: "提交核查" }).click()
  await expect(page.getByRole("img", { name: "已覆盖 47 项，应有 48 项" })).toBeVisible()
  await chooseLine(page, "5")
  const confirm = page.getByRole("button", { name: "授权并诊断一次" })
  await expect(confirm).toBeDisabled()
  await page.getByRole("button", { name: "取消" }).click()
  await chooseLine(page, "3")
  const dialog = page.getByRole("dialog")
  await expect(dialog).toContainText("Q48 skipped: 未找到原答文件")
  await expect(dialog).not.toContainText("Q47 written")
  expect(requests).toEqual([])
  await confirm.click()
  await expect(page.getByTestId("report-id")).toBeVisible({ timeout: 12000 })
  await expect(page.getByRole("heading", { name: "暂缓比较" })).toBeVisible()
  await page.getByRole("button", { name: "清单第 49 行" }).click()
  await expect(page.locator(".highlight[data-line='49'] code")).toHaveText("Q48")
  await page.getByRole("button", { name: /导出第 2–48 行/ }).click()
  const exported = page.locator(".highlight code")
  await expect(exported).toHaveCount(47)
  await expect(exported.first()).toHaveText("Q01,1")
  await expect(exported.last()).toHaveText("Q47,1")
  await page.getByRole("button", { name: /日志第 3 行/ }).click()
  const line = page.locator(".highlight[data-line='3'] code")
  await expect(line).toHaveText("Q48 skipped: 未找到原答文件")
  await expect(line).toBeInViewport()
  const download = page.waitForEvent("download")
  await page.getByRole("button", { name: "下载原件" }).click()
  const file = await download
  expect(await readFile(await file.path())).toEqual(await readFile(inputs + "partial.txt"))
  await page.getByText("验收与执行记录").click()
  await expect(page.getByText("判断编号")).toBeVisible()
  const report = await saveReport(page)
  expect(report).toContain("暂缓比较")
  expect(report).toContain("覆盖 47/48")
  expect(report).toContain("Q48 skipped: 未找到原答文件")
  expect(report).toContain("日志第 3 行")
  expect(report).not.toContain("Q47 written")
  await fits(page)
  await page.getByRole("button", { name: "打开导航" }).click()
  await page.getByRole("button", { name: "新建核查" }).click()
  await page.getByRole("button", { name: "打开导航" }).click()
  await page.getByRole("button", { name: /核实缺失的分步组原答 Q48/ }).click()
  await expect(line).toHaveText("Q48 skipped: 未找到原答文件")
  expect(requests).toHaveLength(1)
  expect(JSON.parse(requests[0])).toMatchObject({ first: 3, last: 3, consent: "one_local_request" })
})

test("lost model response remains unknown across refresh without another dispatch", async ({ page }) => {
  await sample(page, /缺少一项/)
  await page.getByRole("button", { name: "提交核查" }).click()
  await chooseLine(page, "2")
  await page.getByRole("button", { name: "授权并诊断一次" }).click()
  const message = page.getByText(/尚不能确认原调用结果/)
  await expect(message).toBeVisible({ timeout: 10000 })
  const operation = await page.getByText(/^操作号 /).textContent()
  await page.reload()
  await expect(message).toBeVisible()
  await page.getByRole("button", { name: "刷新" }).click()
  await expect(page.getByText(/^操作号 /)).toHaveText(operation!)
  await expect(page.getByRole("button", { name: "选择日志范围" })).toHaveCount(0)
  await expect(page.getByTestId("report-id")).toHaveCount(0)
  await expect(page.getByRole("button", { name: "保存报告" })).toHaveCount(0)
})

for (const action of ["下载原件", "保存报告"]) {
  test("revocation at " + action + " hides the report, sources and stale recent title", async ({ page }) => {
    await sample(page, /完整导出/)
    const title = "撤权后应清除这个标题 " + action
    await page.getByLabel("核查问题").fill(title)
    await page.getByRole("button", { name: "提交核查" }).click()
    await expect(page.getByTestId("report-id")).toBeVisible({ timeout: 10000 })
    await expect(page.getByRole("button", { name: title })).toBeVisible()
    await expect(page.locator(".lines code").first()).toBeVisible()
    let files = 0
    page.on("download", () => files++)
    await page.route("**/tasks", route => route.fulfill({ status: 200, json: { tasks: [] } }))
    await page.route("**/tasks/*", route => route.fulfill({ status: 403 }))
    await page.route("**/artifacts/*/content", route => route.fulfill({ status: 403 }))
    await page.getByRole("button", { name: action, exact: true }).click()
    await expect(page.getByRole("heading", { name: "无法读取任务" })).toBeVisible()
    await expect(page.getByText(title)).toHaveCount(0)
    await expect(page.getByTestId("report-id")).toHaveCount(0)
    await expect(page.locator(".lines")).toHaveCount(0)
    expect(files).toBe(0)
  })
}

test("48 rows can cover 46 IDs and have both duplicates and extra records", async ({ page }) => {
  await sample(page, /重复与额外项/)
  await page.getByRole("button", { name: "提交核查" }).click()
  await expect(page.getByRole("img", { name: "已覆盖 46 项，应有 48 项" })).toBeVisible()
  await expect(page.locator(".issue strong")).toHaveText(["Q47", "Q48"])
  await page.getByRole("button", { name: "重复 1" }).click()
  await expect(page.locator(".issue strong")).toHaveText(["Q46"])
  await page.getByRole("button", { name: "48", exact: true }).click()
  await expect(page.locator(".highlight code")).toHaveText("Q46,1")
  await page.getByRole("button", { name: "额外 1" }).click()
  await expect(page.locator(".issue strong")).toHaveText(["Q49"])
  await expect(page.getByTestId("report-id")).toHaveCount(0)
})

test("invalid expected IDs point to the offending line and cannot be delivered", async ({ page }) => {
  await sample(page, /完整导出/)
  await page.getByRole("button", { name: "移除预期清单" }).click()
  await page.getByRole("button", { name: "提交核查" }).click()
  await expect(page.getByRole("alert")).toContainText("请先选齐三份材料")
  await page.getByLabel("选择预期清单").setInputFiles("../docs/examples/r17/inputs/E-dup.csv")
  await page.getByRole("button", { name: "提交核查" }).click()
  await expect(page.getByText(/预期 ID 重复，首次出现在第 3 行/)).toBeVisible()
  await expect(page.locator(".highlight[data-line='4'] code")).toHaveText("D02")
  await expect(page.getByTestId("report-id")).toHaveCount(0)
})

test("loss of an intake response can be retried with the original request key", async ({ page }) => {
  await sample(page, /完整导出/)
  const keys: string[] = []
  await page.route("**/analyses", async route => {
    keys.push(route.request().headers()["idempotency-key"])
    if (keys.length === 1) {
      expect((await route.fetch()).status()).toBe(202)
      return route.abort()
    }
    return route.continue()
  })
  await page.getByLabel("核查问题").fill("确认回执丢失后恢复同一任务")
  await page.getByRole("button", { name: "提交核查" }).click()
  await page.getByRole("button", { name: "用原请求重试" }).click()
  await expect(page.getByTestId("report-id")).toBeVisible({ timeout: 10000 })
  expect(keys).toHaveLength(2)
  expect(keys[0]).toBeTruthy()
  expect(keys[0]).toEqual(keys[1])
  await expect(page.getByRole("button", { name: /确认回执丢失后/ })).toHaveCount(1)
})
