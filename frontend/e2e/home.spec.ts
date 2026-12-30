import { expect, test, type Page } from "@playwright/test"
import { randomUUID } from "node:crypto"
import type { Room, Workbench } from "../src/api"

const headers = { "X-Spur-Client": "v2" }
const button = (page: Page, name: string) => page.getByRole("button", { name, exact: true })
async function get<T>(page: Page, url: string): Promise<T> {
  const r = await page.request.get("/api/" + url, { headers })
  expect(r.ok()).toBeTruthy()
  return r.json()
}
async function create(page: Page, url: string, data: unknown) {
  const r = await page.request.post("/api/" + url, { headers, data })
  expect(r.ok()).toBeTruthy()
  return r.json()
}
const record = () => randomUUID().replaceAll("-", "")
async function sample(page: Page) {
  const info = await get<{ version: string; room_id?: string }>(page, "design-example")
  const id = info.room_id || (await create(page, "design-example", { version: info.version })).room_id
  return get<Room>(page, "rooms/" + id)
}

test("工作台在无课题时可创建课题、键盘关闭并从设置返回", async ({ page }) => {
  await page.goto("/#home")
  await expect(page.getByText("从一个研究问题开始")).toBeVisible()
  await button(page, "新建课题").press("Enter")
  await expect(page.getByRole("dialog")).toBeVisible()
  await page.keyboard.press("Escape")
  await expect(button(page, "新建课题")).toBeFocused()
  await button(page, "工具与设置").press("Enter")
  await button(page, "运行连接").press("Enter")
  await expect(page.getByRole("dialog", { name: "运行连接" })).toBeVisible()
  await page.keyboard.press("Escape")
  await expect(button(page, "工具与设置")).toBeFocused()
  await page.setViewportSize({ width: 320, height: 720 })
  await button(page, "打开导航").press("Enter")
  await button(page, "工具与设置").press("Enter")
  await page.keyboard.press("Tab")
  await expect(button(page, "技能与工具")).toBeFocused()
  await page.keyboard.press("Escape")
  await expect(button(page, "工具与设置")).toBeFocused()
  await page.keyboard.press("Escape")
  await expect(button(page, "打开导航")).toBeFocused()
})

test("一个课题且尚无委托时，直接从标题进入，返回后焦点仍在入口", async ({ page }) => {
  const title = "同一批次的测量能否支持跨地区比较"
  const created = await create(page, "rooms", { title, kind: "project", goal: "查清覆盖范围", members: [] })
  await page.goto("/")
  await expect(page).toHaveURL(/#home$/)
  await expect(page.getByLabel("筛选课题")).toHaveCount(0)
  await expect(page.getByText("暂时没有需要你处理的事。")).toBeVisible()
  const entry = page.getByRole("link", { name: "进入课题 · " + title })
  for (const width of [1440, 1280, 390, 320]) {
    await page.setViewportSize({ width, height: 780 })
    await expect(entry).toBeInViewport()
    await expect(entry).toHaveText(title)
    expect(await entry.evaluate(el => el.scrollWidth <= el.clientWidth + 1)).toBe(true)
  }
  await entry.press("Enter")
  await expect(page).toHaveURL(new RegExp("#room/" + created.id + "$"))
  await expect(button(page, "添加问题")).toBeVisible()
  await button(page, "返回工作台").press("Enter")
  await expect(entry).toBeFocused()
})

test("先看不同课题的请示、计划和报告，定位原文再返回，浏览不会触发投递", async ({ page }) => {
  const design = await sample(page)
  const lead = design.members.find(m => m.member_id === design.lead_id)!
  const project = async (title: string, body: string) => {
    const room = await create(page, "rooms", {
      title, kind: "project", goal: "对照组会记录", lead_id: lead.member_id,
      members: [{ member_id: lead.member_id, revision: lead.revision }],
    })
    await create(page, "rooms/" + room.id + "/posts", {
      id: record(), revision: room.revision, kind: "brief", body, recipients: [lead.member_id],
    })
    return room.id as string
  }
  const a = await project("台站时钟的共同样本", "模拟研究取舍")
  const b = await project("跨批次质量控制", "只交给负责人看的原始委托")
  await expect.poll(async () => {
    const data = await get<Workbench>(page, "state")
    return [data.rooms.find(r => r.id === a)?.decisions, data.rooms.find(r => r.id === b)?.reports]
  }).toEqual([1, 1])
  const log = await get<Room>(page, "rooms/" + b)
  const report = log.posts.find(p => p.kind === "submit_report")!
  const request = (await get<Room>(page, "rooms/" + a)).posts.find(p => p.kind === "request_decision")!
  const conversation = await create(page, "chats", { member_id: lead.member_id })
  const messages: string[] = []
  page.on("request", req => { if (req.method() !== "GET") messages.push(req.url()) })
  await page.goto("/")
  await expect(page).toHaveURL(/#home$/)
  const todos = page.locator(".todo-row")
  const reports = page.locator(".home-report")
  await expect(todos).toHaveCount(3)
  await expect(todos.first()).toContainText(request.body)
  await expect(reports.first()).toContainText("正式报告")
  await expect(reports.first()).toContainText("Q48")
  await expect(page.locator(".home-feed")).not.toContainText("只交给负责人")
  await expect(page.getByRole("main")).not.toContainText("运行连接")
  const filter = page.getByLabel("筛选课题")
  for (const width of [1440, 1280, 920, 800, 390, 320]) {
    await page.setViewportSize({ width, height: width <= 390 ? 760 : 860 })
    await expect(reports.first()).toBeInViewport()
    await expect.poll(() => page.evaluate(() =>
      [...document.querySelectorAll<HTMLElement>("main,.home-sheet,.home-heading,.todo-row,.home-body,.home-report,.home-projects,button")]
        .filter(el => el.clientWidth && el.scrollWidth > el.clientWidth + 1).map(el => el.className)
    )).toEqual([])
  }
  await todos.first().press("Enter")
  await expect(page.locator("#post-" + request.id)).toBeFocused()
  await expect(page.locator(".proposals button")).toHaveCount(2)
  await button(page, "返回工作台").press("Enter")
  await expect(todos.first()).toBeFocused()
  await button(page, "查看全部").press("Enter")
  const last = todos.last()
  await last.press("Enter")
  await expect(page.locator(".plan-item .question-name:focus")).toHaveCount(1)
  await page.goBack()
  await expect(todos).toHaveCount(4)
  await expect(last).toBeFocused()
  await filter.selectOption(b)
  await expect(todos).toHaveCount(0)
  await expect(page.locator(".enter-project")).toHaveText("跨批次质量控制")
  await expect(page.locator(".home-heading")).toBeVisible()
  await expect.poll(() => page.locator(".home-heading").evaluate(el => el.scrollWidth - el.clientWidth)).toBe(0)
  await page.getByRole("link", { name: "报告与决定" }).press("Enter")
  await expect(page.locator(".report-list .official")).toBeVisible()
  await button(page, "返回工作台").press("Enter")
  await expect(filter).toHaveValue(b)
  await expect(page.getByRole("link", { name: "报告与决定" })).toBeFocused()
  await reports.first().press("Enter")
  await expect(page.locator("#post-" + report.id)).toBeFocused()
  await expect(page.locator("aside.context")).toBeHidden()
  await button(page, "查看原委托").click()
  await expect(page).toHaveURL(new RegExp("#room/" + b + "/tasks/" + report.root_id + "$"))
  await button(page, "概览").click()
  await expect(page.locator(".plan-sheet")).toBeVisible()
  await page.goBack()
  await expect(page).toHaveURL(new RegExp("#room/" + b + "/tasks/" + report.root_id + "$"))
  await page.goForward()
  await button(page, "返回工作台").click()
  await expect(filter).toHaveValue(b)
  await expect(reports.first()).toBeFocused()
  await page.goto("/#chat/" + conversation.id)
  await expect(page.getByLabel("消息内容", { exact: true })).toBeVisible()
  expect(messages).toEqual([])
  expect((await get<Room>(page, "rooms/" + b)).posts.map(p => p.id)).toEqual(log.posts.map(p => p.id))
})

test("读取失败能重试，原有链接不被后台刷新抢走", async ({ page }) => {
  const room = await sample(page)
  await page.route("**/api/inbox**", route => route.fulfill({ status: 503, json: { message: "合成断线" } }))
  await page.goto("/#home")
  await expect(page.getByRole("alert")).toContainText("暂时无法读取")
  await page.unroute("**/api/inbox**")
  await button(page, "重试").press("Enter")
  await expect(page.locator(".todo-row").first()).toBeVisible()
  // Start from an independent URL, without a preceding inbox history entry.
  await page.goto("about:blank")
  await page.goto("/#room/" + room.id + "/discussion")
  await expect(page.locator(".room-tabs [aria-current]")).toHaveText("群聊")
  await page.reload()
  await expect(page.locator(".room-tabs [aria-current]")).toHaveText("群聊")
  await page.setViewportSize({ width: 390, height: 790 })
  await button(page, "概览").click()
  await button(page, "打开导航").click()
  await button(page, "工作台").click()
  await expect(page.locator(".home-feed")).toBeVisible()
  await page.goBack()
  await expect(page.locator(".plan-sheet")).toBeVisible()
  await button(page, "打开导航").click()
  await expect(page.getByRole("navigation")).toBeVisible()
})

test("多条记录只打开选中的请示或报告，能回到原列表且不发送消息", async ({ page }) => {
  const design = await sample(page)
  const lead = design.members.find(m => m.member_id === design.lead_id)!
  const room = await create(page, "rooms", {
    title: "季度样本复查", kind: "project", goal: "核对覆盖范围", lead_id: lead.member_id,
    members: [{ member_id: lead.member_id, revision: lead.revision }],
  })
  const path = "rooms/" + room.id
  for (const body of ["本次导出是否完整？", "模拟研究取舍", "第二次导出能否纳入比较？"]) {
    await create(page, path + "/posts", {
      id: record(), revision: room.revision, kind: "brief", body, recipients: [lead.member_id],
    })
  }
  const read = () => get<Room>(page, path)
  await expect.poll(async () => (await read()).posts.length, { timeout: 12000 }).toBe(6)
  const original = await read()
  const report = original.posts.find(p => p.kind === "submit_report")!
  const request = original.posts.find(p => p.kind === "request_decision")!
  const sent: string[] = []
  page.on("request", req => { if (req.method() !== "GET") sent.push(req.url()) })
  await page.goto("/#home")
  const link = page.locator('a.home-report[href$="' + report.id + '"]')
  await link.press("Enter")
  const target = page.locator("#post-" + report.id)
  await expect(target).toBeFocused()
  await expect(page.locator(".handoff")).toHaveCount(1)
  await expect(page.locator(".report-reader")).not.toContainText(request.body)
  await expect(target).toContainText("本次导出是否完整")
  for (const width of [1440, 1280, 390, 320]) {
    await page.setViewportSize({ width, height: 720 })
    await expect(button(page, "继续这个问题")).toBeInViewport()
    await expect(button(page, "查看原委托")).toBeInViewport()
    await expect.poll(() => target.evaluate(e => e.scrollWidth - e.clientWidth)).toBe(0)
  }
  await button(page, "全部记录").click()
  const rows = page.locator(".report-row")
  await expect(rows).toHaveCount(3)
  await expect(rows.first()).toContainText(request.body)
  await expect(page.locator(".handoff")).toHaveCount(0)
  await rows.first().press("Enter")
  await expect(page.locator("#post-" + request.id)).toBeFocused()
  await expect(page.locator(".proposals button")).toHaveCount(2)
  await expect(page.locator(".official")).toHaveCount(0)
  await page.goBack()
  await expect(rows.first()).toBeFocused()
  await page.goForward()
  await button(page, "返回工作台").click()
  await expect(link).toBeFocused()
  await page.goto("/#room/" + room.id + "/reports/" + record())
  await expect(page.locator(".note")).toContainText("未找到这条记录")
  await expect(rows).toHaveCount(3)
  expect(sent).toEqual([])
})

test("追加报告失败时保留当前列表，重试后能打开更早的交回", async ({ page }) => {
  const room = await sample(page)
  const reports = Array.from({ length: 6 }, (_, i) => ({
    room_id: room.id, epoch: room.epoch, id: record(), root_id: record(),
    author: "Nora", color: "indigo", kind: "submit_result", created_at: "2026-01-01T00:00:00Z",
    text: "第 " + (6 - i) + " 次核对的直接交回",
  }))
  let fail = true
  await page.route("**/api/inbox**", route => {
    const limit = Number(new URL(route.request().url()).searchParams.get("limit"))
    if (limit > 5 && fail) return route.fulfill({ status: 503, json: { message: "合成断线" } })
    return route.fulfill({ json: {
      decisions: [], issues: [], questions: [], review: [], reports: reports.slice(0, limit), more: limit < reports.length,
    } })
  })
  await page.goto("/#home")
  const list = page.locator(".home-report")
  await expect(list).toHaveCount(5)
  await expect(list.first()).toContainText("直接交回")
  await button(page, "查看更早的报告").press("Enter")
  await expect(page.getByRole("alert")).toContainText("暂时无法读取更早的报告")
  await expect(list).toHaveCount(5)
  fail = false
  await button(page, "重试").press("Enter")
  await expect(list).toHaveCount(6)
  await expect(list.last()).toContainText("第 1 次核对")
  await expect(list.last()).toHaveAttribute("href", "#room/" + room.id + "/reports/" + reports[5].id)
  await expect(button(page, "查看更早的报告")).toHaveCount(0)
})
