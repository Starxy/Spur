import { expect, test, type Page, type TestInfo } from "@playwright/test"

const goal = "图书馆换了上架顺序，同一批书每次都能更快上架吗？下一轮最值得复测什么？"
const times = "批次,原来,现在\r\nR1,21,16\r\nR2,22,27\r\n"
const button = (page: Page, name: string) => page.getByRole("button", { name, exact: true })
const file = (name: string, text: string) => ({ name, mimeType: "text/plain", buffer: Buffer.from(text) })

test("the new study link opens an empty form without starting a study or an inference", async ({ page }) => {
  const writes: string[] = []
  page.on("request", request => {
    if (request.method() === "POST" && request.url().includes("/research/")) writes.push(request.url())
  })
  await page.goto("/?new=study")
  const create = page.getByRole("dialog", { name: "新建课题" })
  await expect(create).toBeVisible()
  await expect(create.getByLabel("课题名称")).toBeFocused()
  await expect(create.getByLabel("研究问题")).toHaveValue("")
  await page.keyboard.press("Escape")
  await expect(create).toHaveCount(0)
  await page.reload()
  await expect(button(page, "切换课题")).toBeVisible()
  await expect(create).toHaveCount(0)
  expect(writes).toHaveLength(0)
})

async function empty(page: Page) {
  await page.goto("/")
  await button(page, "切换课题").click()
  await button(page, "新建课题").click()
  await page.getByLabel("课题名称").fill("还书上架")
  await page.getByLabel("研究问题", { exact: true }).fill(goal)
  await button(page, "创建课题").click()
  await expect(page.getByRole("heading", { name: goal })).toBeVisible()
}

async function inspect(page: Page, info: TestInfo, name: string) {
  for (const [width, height] of [[1280, 720], [390, 844], [320, 650]]) {
    await page.setViewportSize({ width, height })
    await page.evaluate(() => document.fonts.ready)
    const over = await page.locator(".rs-work,.iq,.iq-main,.iq-aside,.iq-files,.iq-evidence,dialog[open]")
      .evaluateAll(nodes => nodes.filter(n => n.scrollWidth > n.clientWidth + 1).map(n => n.className))
    expect(over).toEqual([])
    if (process.env.UI_SCREENSHOTS) await page.screenshot({ path: info.outputPath(name + "-" + width + ".png") })
  }
  await page.setViewportSize({ width: 1280, height: 720 })
}

test("a blank study can delegate with its own files, inspect a line and branch after a correction", async ({ page }, info) => {
  test.setTimeout(65000)
  await empty(page)
  await inspect(page, info, "empty")
  const open = button(page, "交给团队研究")
  await expect(open).toBeVisible()
  await open.press("Enter")
  await expect(button(page, "开始研究")).toBeDisabled()
  await inspect(page, info, "new")
  const input = page.getByLabel("选择材料文件")
  await input.setInputFiles([file("计时.csv", times), file("值班簿.txt", "封面\nR2 遇到检修\n其他班次未登记")])
  await button(page, "开始研究").click()
  await expect(button(page, "停止本轮")).toBeVisible()
  await page.reload()
  await expect(page.getByText("检修期间的数据还要复查。")).toBeVisible({ timeout: 18000 })
  await expect(page.getByText("这批书上架时发生了什么？")).toBeVisible()
  await expect(page.locator(".iq-path button")).toHaveCount(2)
  await inspect(page, info, "needs-input")
  await page.locator(".iq-path button").last().press("Enter")
  await expect(page.locator("#evidence-E2")).toBeFocused()
  const origin = button(page, "值班簿.txt 第 2 行")
  await origin.press("Enter")
  await expect(page.getByRole("dialog")).toContainText("R2 遇到检修")
  await inspect(page, info, "source")
  await page.keyboard.press("Escape")
  await expect(origin).toBeFocused()
  const original = page.url()
  await button(page, "调整材料再研究").click()
  await page.getByLabel("替换计时.csv").setInputFiles(file("计时.csv", times.replace("22,27", "22,20")))
  await button(page, "开始研究").click()
  await expect(page.getByText("每批都变快了。")).toBeVisible({ timeout: 16000 })
  await expect(page.locator(".iq-path button")).toHaveCount(1)
  await expect(page.getByText("这批书上架时发生了什么？")).toHaveCount(0)
  await inspect(page, info, "answered")
  await button(page, "返回看板").click()
  await expect(button(page, "查看团队研究")).toBeFocused()
  await page.goto(original)
  await expect(page.getByText("检修期间的数据还要复查。")).toBeVisible()
})

test("correct an input, recover the same order after a lost response, then hide revoked sources", async ({ page }) => {
  test.setTimeout(45000)
  await page.setViewportSize({ width: 390, height: 844 })
  await empty(page)
  await button(page, "交给团队研究").click()
  await button(page, "粘贴文字").click()
  await expect(page.getByLabel("材料内容")).toBeFocused()
  await page.getByLabel("材料名称").fill("计时.csv")
  await page.getByLabel("材料内容").fill("批次,原来,现在\nX,24")
  await button(page, "添加材料").click()
  await page.getByLabel("选择材料文件").setInputFiles(file("值班簿.txt", "无变更"))
  await button(page, "开始研究").click()
  await expect(page.getByRole("alert")).toContainText("第 1 份材料，第 2 行")
  await page.getByLabel("替换计时.csv").setInputFiles(file("计时.csv", times.replace("22,27", "22,20")))
  const sent: object[] = []
  let denied = false
  await page.route("**/inquiries**", async route => {
    if (route.request().method() === "POST") {
      sent.push(route.request().postDataJSON())
      if (sent.length === 1) {
        const stored = await route.fetch()
        expect(stored.ok()).toBe(true)
        return route.abort()
      }
    }
    if (denied) return route.fulfill({ status: 403, json: {} })
    await route.continue()
  })
  await button(page, "开始研究").click()
  await expect(button(page, "用原请求重试")).toBeVisible()
  expect(sent).toHaveLength(1)
  await button(page, "用原请求重试").click()
  await expect(page.getByText("每批都变快了。")).toBeVisible({ timeout: 14000 })
  expect(sent).toHaveLength(2)
  expect(sent[1]).toEqual(sent[0])
  denied = true
  await button(page, "刷新看板").click()
  await expect(page.getByText("这轮研究暂时无法读取")).toBeVisible()
  await expect(page.getByText(/计时.csv|每批都变快了/)).toHaveCount(0)
  await button(page, "用新材料开始").click()
  await expect(button(page, "开始研究")).toBeDisabled()
  expect(sent).toHaveLength(2)
})
