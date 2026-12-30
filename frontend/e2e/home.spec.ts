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
      title, kind: "project", goal: "对照讨论记录", lead_id: lead.member_id,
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
  await expect(todos).toHaveCount(4)
  const last = todos.last()
  const questionTitle = await last.locator("strong").innerText()
  const selected = design.questions.find(q => q.title === questionTitle)!
  await expect(last).toHaveAttribute("href", "#room/" + design.id + "/question/" + selected.id)
  await last.press("Enter")
  const assignment = page.getByRole("region", { name: "委托研究问题" })
  await expect(assignment.getByLabel("委托内容")).toBeFocused()
  await expect(assignment.locator("h2")).toHaveText(selected.title)
  await expect(assignment.getByLabel("委托内容")).toHaveValue(selected.prompt)
  await expect(assignment.locator(".actions .primary")).toBeInViewport()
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
  await expect(target.locator(".reading-head h2")).toHaveText("本次导出是否完整？")
  await expect(target.locator(".reading-head")).toContainText("正式报告")
  await expect(button(page, "查看原委托")).not.toContainText("本次导出是否完整")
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

test("待委托直接确认草稿，待判断直接读报告并记录结论，保存失败不丢输入", async ({ page }) => {
  const design = await sample(page)
  const peer = design.members.find(m => m.member_id !== design.lead_id)!
  const id = record()
  const title = "两份导出是否完整？"
  const prompt = "查清样本缺失的范围。"
  const room = await create(page, "rooms", {
    title: "从交回记录结论", kind: "project", goal: "确认数据完整性",
    members: [{ member_id: peer.member_id, revision: peer.revision }],
  })
  const path = "rooms/" + room.id
  const read = () => get<Room>(page, path)
  await create(page, path + "/questions", {
    id, version: 0, revision: room.revision, title, prompt, owner_id: peer.member_id,
  })
  await page.goto("/#home")
  await page.getByLabel("筛选课题").selectOption(room.id)
  const link = page.locator(".todo-row").filter({ hasText: title })
  await link.click()
  const body = page.getByLabel("委托内容", { exact: true })
  await expect(body).toBeFocused()
  await expect(body).toHaveValue(prompt)
  for (const width of [1440, 1280, 390, 320]) {
    await page.setViewportSize({ width, height: 720 })
    await expect(body).toBeInViewport()
    await expect(button(page, "指派任务")).toBeInViewport()
    await expect.poll(() => page.locator(".form-body").evaluate(e => e.scrollWidth - e.clientWidth)).toBe(0)
  }
  await button(page, "取消").click()
  await expect(link).toBeFocused()
  expect((await read()).posts).toHaveLength(0)
  await link.press("Enter")
  await body.fill("请只核对 Q48。")
  await button(page, "指派任务").click()
  await expect(page.locator(".official")).toBeVisible()
  const { posts } = await read()
  expect(posts[0]).toMatchObject({ body: "请只核对 Q48。", recipients: [peer.member_id], project_question: { id, version: 1 } })
  await button(page, "返回工作台").click()
  await expect(link).toContainText("待判断")
  await link.click()
  await expect(page.locator(".reading-head h2")).toHaveText(title)
  await expect(page.locator(".report-reader")).toContainText("Q48")
  await button(page, "记录结论").click()
  const conclusion = page.getByLabel("我的结论")
  await expect(conclusion).toBeFocused()
  const answer = "Q48 缺失，暂缓比较。"
  await conclusion.fill(answer)
  await page.route("**/api/rooms/*/questions", route => route.fulfill({ status: 503, json: { message: "保存失败" } }), { times: 1 })
  await button(page, "保存结论").click()
  await expect(page.getByRole("alert")).toContainText("保存失败")
  await expect(conclusion).toHaveValue(answer)
  await button(page, "保存结论").click()
  await expect(page.locator(".my-conclusion")).toContainText(answer)
  await expect(button(page, "继续这个问题")).toHaveCount(0)
  const after = await read()
  expect(after.questions[0]).toMatchObject({ title, prompt, resolution: answer, owner_id: peer.member_id })
  expect(after.posts.map(p => p.id)).toEqual(posts.map(p => p.id))
  await button(page, "返回工作台").click()
  await expect(link).toHaveCount(0)
})

test("待分派可直接选人，另一窗口改分工后原草稿保留且无法按新安排发出", async ({ page }) => {
  const design = await sample(page)
  const [a, b] = design.members
  const room = await create(page, "rooms", {
    title: "未分派的研究问题", kind: "project", goal: "核对方法",
    members: [a, b].map(m => ({ member_id: m.member_id, revision: m.revision })),
  })
  const path = "rooms/" + room.id
  const q = { id: record(), revision: room.revision, version: 0, title: "先查什么？" }
  await create(page, path + "/questions", q)
  await page.goto("/#home")
  await page.getByLabel("筛选课题").selectOption(room.id)
  await page.locator(".todo-row").filter({ hasText: q.title }).click()
  const recipient = page.getByRole("combobox", { name: "接手人" })
  await expect(recipient).toBeFocused()
  const submit = button(page, "指派任务")
  await expect(submit).toBeDisabled()
  await recipient.selectOption(a.member_id)
  const body = page.getByLabel("委托内容")
  await body.fill("保留这段委托要求")
  await expect(submit).toBeEnabled()
  await create(page, path + "/questions", { ...q, version: 1, owner_id: b.member_id })
  await expect(page.getByRole("alert")).toContainText("草稿保留", { timeout: 9000 })
  await expect(body).toHaveValue("保留这段委托要求")
  await expect(submit).toHaveCount(0)
  expect((await get<Room>(page, path)).posts).toHaveLength(0)
})

test("原接手人离开后可以直接换人，保存分工回到委托草稿，退出不发送", async ({ page }) => {
  const [a, b] = (await sample(page)).members
  const members = [a, b].map(m => ({ member_id: m.member_id, revision: m.revision }))
  const project = { title: "恢复分工", kind: "project", goal: "核查名单", members }
  const room = await create(page, "rooms", project)
  const path = "rooms/" + room.id
  const q = { id: record(), revision: room.revision, version: 0, title: "最新名单", prompt: "核对参与人数", owner_id: a.member_id }
  await create(page, path + "/questions", q)
  const change = await page.request.put("/api/" + path, {
    headers, data: { ...project, revision: room.revision, members: members.slice(1) },
  })
  expect(change.ok()).toBeTruthy()
  await page.goto("/#home")
  await page.getByLabel("筛选课题").selectOption(room.id)
  const link = page.locator(".todo-row").filter({ hasText: q.title })
  await link.click()
  await button(page, "更换接手人").click()
  await page.getByRole("combobox", { name: "接手人" }).selectOption(b.member_id)
  await button(page, "保存问题").click()
  const body = page.getByLabel("委托内容")
  await expect(body).toHaveValue(q.prompt)
  await expect(page.locator(".recipient")).toContainText(b.name)
  await expect(button(page, "指派任务")).toBeEnabled()
  await body.press("Escape")
  await expect(link).toBeFocused()
  const updated = await get<Room>(page, path)
  expect(updated.questions[0].owner_id).toBe(b.member_id)
  expect(updated.posts).toHaveLength(0)
})

test("没有参与成员时可在原页添加，分工生效后才能委托", async ({ page }) => {
  const [person] = (await sample(page)).members
  const room = await create(page, "rooms", { title: "新课题分工", kind: "project", goal: "核查纳入条件", members: [] })
  const path = "rooms/" + room.id
  const q = { id: record(), revision: room.revision, version: 0, title: "核对试验材料" }
  await create(page, path + "/questions", q)
  await page.goto("/#room/" + room.id + "/question/" + q.id)
  await button(page, "添加成员").click()
  await page.getByLabel("邀请" + person.name, { exact: true }).check()
  await button(page, "保存设置").click()
  await button(page, "确认更改").click()
  await expect(page.getByLabel("委托内容")).toHaveValue(q.title)
  await page.getByRole("combobox", { name: "接手人" }).selectOption(person.member_id)
  await expect(button(page, "指派任务")).toBeEnabled()
  await button(page, "取消").click()
  await expect(page.locator(".plan-sheet")).toContainText(q.title)
  expect((await get<Room>(page, path)).posts).toHaveLength(0)
})

test("概览、群聊提醒和任务列表优先显示请示，能直接查看对应的请示和交回", async ({ page }) => {
  const design = await sample(page)
  const lead = design.members.find(m => m.member_id === design.lead_id)!
  const room = await create(page, "rooms", {
    title: "进展与下一步", kind: "project", goal: "核对各组的记录", lead_id: lead.member_id,
    members: [{ member_id: lead.member_id, revision: lead.revision }],
  })
  const path = "rooms/" + room.id
  const read = () => get<Room>(page, path)
  for (const body of ["模拟研究取舍", "本轮模拟成员失败", "核对缺失记录"]) {
    await create(page, path + "/posts", {
      id: record(), revision: room.revision, kind: "brief", body, recipients: [lead.member_id],
    })
  }
  await expect.poll(async () => (await read()).posts.some(p => p.kind === "submit_report")).toBeTruthy()
  const posts = (await read()).posts
  const request = posts.find(p => p.kind === "request_decision")!
  const result = posts.find(p => p.kind === "submit_report")!
  const writes: string[] = []
  page.on("request", req => { if (req.method() !== "GET") writes.push(req.url()) })
  await page.goto("/#room/" + room.id)
  const tasks = page.locator(".recent-task")
  await expect(tasks).toHaveCount(3)
  await expect(tasks.first()).toContainText(request.body)
  await expect(tasks.nth(1)).toContainText("执行失败")
  await expect(page.locator(".plan-main")).not.toContainText("还没有研究问题")
  await expect(button(page, "添加问题")).toBeVisible()
  for (const width of [1440, 1280, 390, 320]) {
    await page.setViewportSize({ width, height: 720 })
    await expect(tasks.first()).toBeInViewport()
    await expect.poll(() => tasks.evaluateAll(els => els.some(e => e.scrollWidth > e.clientWidth + 1))).toBeFalsy()
  }
  await tasks.first().press("Enter")
  await expect(page.locator("#post-" + request.id)).toBeFocused()
  await expect(page.locator(".report-reader")).toBeVisible()
  await button(page, "概览").click()
  await tasks.last().click()
  await expect(page.locator("#post-" + result.id)).toBeFocused()
  await button(page, "群聊").click()
  await page.locator(".activity-strip").click()
  await expect(page.locator("#post-" + request.id)).toBeFocused()
  await page.getByRole("button", { name: /^委托与任务/ }).click()
  await expect(page.locator(".task-section h3")).toHaveText(["待处理 2", "历史委托 1"])
  await page.locator(".tasks .list-row").first().click()
  await expect(page.locator("#post-" + request.id)).toBeFocused()
  await expect(page.locator(".task-scroll")).toBeVisible()
  expect(writes).toEqual([])
})
