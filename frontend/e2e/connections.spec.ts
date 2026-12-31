import { expect, test, type Page } from "@playwright/test"
import type { Workbench } from "../src/api"

async function state(page: Page): Promise<Workbench> {
  return page.evaluate(async () => (await fetch("/api/state", { headers: { "X-Spur-Client": "v2" } })).json())
}

const welcome = (page: Page) => page.getByRole("heading", { name: "欢迎使用 Spur" })
const begin = (page: Page) => page.getByRole("button", { name: "开始使用", exact: true })

test("未安装或服务不可用时保留安装和重试入口，不能创建无效团队", async ({ page }) => {
  await page.route("**/api/state", async route => {
    const response = await route.fetch()
    const data: Workbench = await response.json()
    data.runtimes.codex.state = "missing"
    data.runtimes.agy.state = "no_models"
    await route.fulfill({ response, json: data })
  })
  await page.goto("/")
  await expect(page.getByRole("link", { name: "Codex 安装指南" })).toHaveAttribute("href", /^https:\/\/developers\.openai\.com\//)
  await expect(page.getByText("已登录，当前账号没有可用模型")).toBeVisible()
  await expect(begin(page)).toBeDisabled()
  const checked = page.waitForRequest("**/runtimes/agy/check")
  await page.getByRole("button", { name: "重新检测" }).click()
  await checked
  await page.getByRole("button", { name: "稍后连接" }).click()
  await expect(welcome(page)).toHaveCount(0)
  await page.getByRole("button", { name: "工具与设置" }).click()
  await page.getByRole("button", { name: "运行连接" }).click()
  await expect(welcome(page)).toBeVisible()
  expect((await state(page)).members).toEqual([])
})

test("一个服务仍在检查也可以开始，登录失败可重试", async ({ page }) => {
  await page.route("**/api/state", async route => {
    const response = await route.fetch()
    const data: Workbench = await response.json()
    Object.assign(data.runtimes.codex, { state: "checking", checking: true })
    await route.fulfill({ response, json: data })
  })
  await page.route("**/api/runtimes/agy/login", route =>
    route.fulfill({ status: 409, json: { message: "登录未完成，请重试。" } }), { times: 1 })
  await page.goto("/")
  const google = page.getByRole("button", { name: "使用 Google 登录" })
  await google.click()
  await expect(page.getByRole("alert")).toContainText("登录未完成")
  await expect(begin(page)).toBeDisabled()
  await google.click()
  await expect(page.getByText("正在检测安装和登录状态…")).toBeVisible()
  await expect(begin(page)).toBeEnabled()
  await expect(page.getByRole("alert")).toHaveCount(0)
  await page.request.post("/api/test/disconnect/agy", { headers: { "X-Spur-Client": "v2" }, data: {} })
})

test("只登录 agy，按实际模型建立一次团队，重启后原成员和讨论仍可用", async ({ page }, testInfo) => {
  await page.goto("/")
  await expect(welcome(page)).toBeVisible()
  await expect(page.getByText("本机已登录，需为 Spur 单独授权")).toBeVisible()
  await expect(begin(page)).toBeDisabled()
  const sizes = [[320, 640], [390, 760], [1280, 800], [1440, 900]]
  async function capture(stage: string) {
    for (const [width, height] of sizes) {
      await page.setViewportSize({ width, height })
      await expect(begin(page)).toBeInViewport({ ratio: 1 })
      expect(await page.locator(".first-connection").evaluate(el => el.scrollWidth <= el.clientWidth)).toBeTruthy()
      await page.screenshot({ path: testInfo.outputPath(stage + "-" + width + ".png") })
    }
  }
  await page.evaluate(() => document.fonts.ready)
  await capture("login")
  await page.getByRole("button", { name: "使用 Google 登录" }).press("Enter")
  await expect(page.getByText("已连接，1 个模型可用")).toBeVisible()
  await capture("ready")
  expect((await state(page)).members).toHaveLength(0)
  await begin(page).click()
  await expect(page.getByRole("heading", { name: "工作台", exact: true })).toBeVisible()
  const saved = await state(page)
  expect(saved.members).toHaveLength(4)
  expect(saved.rooms).toEqual([])
  expect(saved.materials).toEqual([])
  expect(saved.members.every(m => m.runtime === "agy" && m.model === "account-agy" && m.environment === "standard")).toBeTruthy()
  expect(saved.chats).toHaveLength(0)
  await page.reload()
  await expect(page.getByText("从第一个课题开始")).toBeVisible()
  await page.getByRole("button", { name: "新建课题", exact: true }).click()
  const editor = page.getByRole("dialog", { name: "新建课题" })
  await editor.getByLabel("课题名称").fill("自建讨论")
  await editor.getByRole("button", { name: "邀请评议团队" }).click()
  await expect(editor.getByLabel("课题负责人")).toHaveValue(saved.members[0].id)
  await expect(editor.getByRole("checkbox", { checked: true })).toHaveCount(4)
  const creation = page.waitForResponse(r => r.url().endsWith("/api/rooms") && r.request().method() === "POST")
  await editor.getByRole("button", { name: "创建课题" }).click()
  const room = await (await creation).json()
  for (const m of room.members) {
    expect(m.skills).toEqual(saved.members.find(p => p.id === m.member_id)?.skills)
    expect(m.tools).toEqual(["search_material"])
    expect(m.materials).toEqual([])
  }
  await expect(page.getByLabel("消息类型").locator("option[value=panel]")).toHaveText("独立评议")
  await expect(welcome(page)).toHaveCount(0)
  await expect(page.getByRole("button", { name: "点名沈言" })).toHaveAttribute("aria-pressed", "true")
  const input = page.getByLabel("群消息内容")
  await input.fill("能一起核对吗？")
  await input.press("Enter")
  await expect(input).toHaveValue("")
  await expect(page.getByText(/还需要题号清单|暂缓扩大规模|已核对|先核对 Q48/).first()).toBeVisible()
  await page.goto("/#members")
  await page.getByRole("button", { name: "创建成员", exact: true }).click()
  await expect(page.getByLabel("模型服务")).toHaveValue("agy")
  await expect(page.getByLabel("模型", { exact: true })).toHaveValue("account-agy")
  await page.keyboard.press("Escape")
  await page.getByRole("button", { name: "工具与设置" }).click()
  await page.getByRole("button", { name: "运行连接" }).click()
  await page.getByRole("button", { name: "使用 ChatGPT 登录" }).click()
  await expect(page.getByText("已连接，1 个模型可用")).toHaveCount(2)
  await page.keyboard.press("Escape")
  expect((await state(page)).members).toEqual(saved.members)

  // Expiry after configuration affects the saved recipients even if Codex remains connected.
  const disconnect = async () => {
    const res = await page.request.post("/api/test/disconnect/agy", { headers: { "X-Spur-Client": "v2" }, data: {} })
    expect(res.ok()).toBeTruthy()
    await page.reload()
    await expect(welcome(page)).toHaveCount(0)
  }
  await disconnect()
  await expect(page.locator(".member-row").getByRole("button", { name: "登录 Antigravity" })).toHaveCount(4)
  await page.goto("/#room/" + room.id)
  await expect(page.locator(".plan-member").getByRole("button", { name: "登录 Antigravity" })).toHaveCount(4)
  await input.fill("登录后保留这段草稿")
  const login = page.locator(".login-notice").getByRole("button", { name: "登录 Antigravity" })
  await login.click()
  await expect(page.locator(".login-notice")).toHaveCount(0)
  await expect(input).toHaveValue("登录后保留这段草稿")
  expect((await state(page)).members).toEqual(saved.members)
  await page.goto("/#members")
  await page.locator(".member-row").filter({ hasText: "沈言" }).getByRole("button", { name: /单聊/ }).first().click()
  await expect(page.getByLabel("消息内容", { exact: true })).toBeVisible()
  await disconnect()
  await page.setViewportSize({ width: 320, height: 650 })
  await login.click()
  await expect(page.locator(".login-notice")).toHaveCount(0)
  expect((await state(page)).members).toEqual(saved.members)
})
