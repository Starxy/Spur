import { expect, test, type Page } from "@playwright/test"

const headers = { "X-Spur-Client": "v2" }
const id = () => crypto.randomUUID().replaceAll("-", "")
const button = (p: Page, name: string) => p.getByRole("button", { name, exact: true }).last()
const dialog = (p: Page) => p.locator("dialog[open]").last()
const closed = (p: Page) => expect(p.locator("dialog[open]")).toHaveCount(0)

async function post(p: Page, endpoint: string, data: object) {
  const res = await p.request.post("/api/" + endpoint, { headers, data })
  expect(res.ok(), await res.text()).toBeTruthy()
  return res.json()
}

async function project(p: Page, suffix: string) {
  const base = { runtime: "codex", model: "gpt-6.2-sol" }
  const lead = await post(p, "members", {
    ...base, name: "沈言" + suffix, role: "研究主持", color: "sky", tools: ["request_review", "search_material"],
    bio: "擅长跨队列核对、研究设计和证据溯源。", instructions: "每轮核对来源。",
  })
  const peer = await post(p, "members", { ...base, name: "方宁" + suffix, role: "独立复核", tools: ["read_artifact"] })
  const room = await post(p, "rooms", {
    kind: "project", title: "样本一致性核查" + suffix, lead_id: lead.id, members: [
      { member_id: lead.id, revision: 1, tools: ["request_review"], can_ask: true },
      { member_id: peer.id, revision: 1, tools: ["read_artifact"] },
    ],
  })
  const task = await post(p, "rooms/" + room.id + "/questions", {
    id: id(), revision: 1, version: 0, title: "复查两批样本的排除标准", owner_id: lead.id,
  })
  await p.goto("/#person/" + lead.id)
  await expect(p.locator(".person-heading")).toContainText(lead.name)
  return { lead, peer, room, task }
}

async function fits(p: Page, capture?: string) {
  for (const width of [320, 390, 1280, 1440]) {
    await p.setViewportSize({ width, height: width < 400 ? 720 : 890 })
    await expect.poll(() => p.locator("main,.page-scroll,.dialog-body,dialog[open],.page,button").evaluateAll(els =>
      els.filter(el => el.clientWidth > 0 && el.scrollWidth > el.clientWidth + 3)
        .map(el => [el.className, el.scrollWidth, el.clientWidth])
    )).toEqual([])
    if (capture && process.env.SPUR_TEST_SHOTS) {
      await p.evaluate(() => document.fonts.ready)
      await p.screenshot({ path: "../tmp/spur-member-review/" + capture + "-" + width + ".png", animations: "disabled" })
    }
  }
}

test("个人资料和能力配置分开编辑，改名保留负责人和课题授权", async ({ page: p }) => {
  const { lead, room } = await project(p, "甲")
  await button(p, "编辑资料").press("Enter")
  await expect(dialog(p).getByLabel("模型服务")).toHaveCount(0)
  await dialog(p).getByLabel("个人简介").fill("擅长核对排除标准。")
  await dialog(p).getByLabel("名字").fill("沈言修订")
  await fits(p)
  await button(p, "保存设置").click()
  await closed(p)
  await expect(p.locator(".person-heading")).toContainText("沈言修订")
  await expect(p.locator(".person-heading")).toContainText("擅长核对排除标准")
  const actual = await (await p.request.get("/api/rooms/" + room.id, { headers })).json()
  expect(actual.lead_id).toBe(lead.id)
  expect(actual.members[0].can_ask).toBe(true)
  expect(actual.members[0].tools).toEqual(["request_review"])
  expect(actual.epoch).toEqual(1)
  await button(p, "能力配置").click()
  await expect(dialog(p).getByLabel("名字")).toHaveCount(0)
  await expect(dialog(p).getByLabel("模型服务")).toHaveValue("codex")
  await p.keyboard.press("Escape")
})

test("停用前预览负责人和未完成任务，可以分别移交并核对剩余影响", async ({ page: p }) => {
  const { lead, peer, room } = await project(p, "乙")
  await button(p, "停用成员").press("Enter")
  await expect(dialog(p)).toContainText("需要重新分派的任务")
  await expect(dialog(p)).toContainText("复查两批样本的排除标准")
  await expect(dialog(p)).toContainText("负责人变更")
  await fits(p)
  await button(p, "移交任务").click()
  await dialog(p).getByLabel("执行成员").selectOption(peer.id)
  await button(p, "保存任务").press("Enter")
  await closed(p)
  await button(p, "停用成员").click()
  await expect(dialog(p)).not.toContainText("需要重新分派的任务")
  await button(p, "移交负责人").press("Enter")
  await dialog(p).getByLabel("课题负责人").selectOption(peer.id)
  await button(p, "保存设置").click()
  await expect(dialog(p)).toContainText("收回安排文件复核")
  await button(p, "确认更改").click()
  await closed(p)
  await button(p, "停用成员").click()
  await expect(dialog(p)).not.toContainText("负责人变更")
  await button(p, "确认停用").press("Enter")
  await closed(p)
  const after = await (await p.request.get("/api/rooms/" + room.id, { headers })).json()
  expect(after.members.some((m: {member_id: string}) => m.member_id === lead.id)).toBeFalsy()
  expect(after.lead_id).toBe(peer.id)
  expect(after.questions[0].owner_id).toBe(peer.id)
  await button(p, "恢复成员").click()
  await button(p, "确认恢复").click()
  await closed(p)
  const restored = await (await p.request.get("/api/rooms/" + room.id, { headers })).json()
  expect(restored.members).toHaveLength(1)
})

test("撤销工具会列出阻塞和排队消息，取消不改变授权，过期清单不能直接保存", async ({ page: p }) => {
  const { lead } = await project(p, "丙")
  const chat = await post(p, "chats", { member_id: lead.id })
  const path = "chats/" + chat.id
  const send = (body: string) => post(p, path + "/messages", { id: id(), revision: 1, body })
  const conversation = async () => (await p.request.get("/api/" + path, { headers })).json()
  await send("模拟连接中断")
  await expect.poll(async () => (await conversation()).turns[0].status).toBe("blocked")
  await send("等前一项完成后再核对")
  await button(p, "能力配置").click()
  await dialog(p).locator(".member-permissions > summary").click()
  await dialog(p).locator("summary").filter({ hasText: "研究工具与复核" }).click()
  await dialog(p).getByLabel("检索材料", { exact: true }).uncheck()
  await button(p, "保存设置").click()
  await expect(dialog(p)).toContainText("将停止的工作 · 2")
  await expect(dialog(p)).toContainText("等前一项完成后再核对")
  await p.keyboard.press("Escape")
  expect((await conversation()).member.tools).toContain("search_material")
  await button(p, "保存设置").click()
  await expect(dialog(p)).toContainText("将停止的工作 · 2")
  await send("跨窗口新增的任务")
  await button(p, "确认调整").click()
  await expect(dialog(p).getByRole("alert")).toContainText("受影响的工作已变化")
  expect((await conversation()).revision).toBe(1)
  await p.keyboard.press("Escape")
  await button(p, "保存设置").click()
  await expect(dialog(p)).toContainText("将停止的工作 · 3")
  await expect(dialog(p)).toContainText("跨窗口新增的任务")
  await fits(p)
  await button(p, "确认调整").click()
  await closed(p)
  const after = await conversation()
  expect(after.member.tools).not.toContain("search_material")
  expect(after.session_id).not.toBe(chat.session_id)
  expect(after.turns[2].status).toBe("cancelled")
})

const tab = (p: Page, name: string) => p.getByRole("tab", { name, exact: true })

test("成员主页按本人汇总待办、成果和发出的记忆，浏览原文后返回当前页签", async ({ page: p }) => {
  const { lead, peer, room } = await project(p, "丁")
  const path = "rooms/" + room.id
  const record = await post(p, "memories", {
    id: id(), version: 0, body: "优先核对入组人群和研究时间。", room_id: room.id, room_revision: 1,
  })
  const send = (body: string, extras = {}) => post(p, path + "/posts", {
    kind: "brief", revision: 1, id: id(), recipients: [lead.id], body, ...extras,
  })
  await post(p, path + "/questions", {
    id: id(), revision: 1, version: 0, title: "核对访视日期", owner_id: lead.id, blocker: "等待补充原始记录",
  })
  await post(p, path + "/questions", {
    id: id(), revision: 1, version: 0, title: "另一位成员的工作", owner_id: peer.id,
  })
  const first = await send("核对版本差异", {
    memories: [{ id: record.id, version: record.version }], goal: { question: "核对版本差异" },
  })
  const activity = async () => (await p.request.get("/api/members/" + lead.id + "/activity", { headers })).json()
  await expect.poll(async () => (await activity()).items.length).toBe(1)
  await send("模拟研究取舍")
  await expect.poll(async () => (await activity()).help.length).toBe(2)
  const chat = await post(p, "chats", { member_id: lead.id, title: "队列筛选与样本来源" })
  const turn = id()
  await post(p, "chats/" + chat.id + "/messages", { id: turn, revision: 1, body: "整理访视清单" })
  await p.reload()
  const home = p.locator(".member-home")
  await expect(home).toContainText("等待补充原始记录")
  await expect(home).toContainText("先核对 Q48")
  await expect(home).toContainText("复查两批样本的排除标准")
  await expect(home).not.toContainText("另一位成员的工作")
  await fits(p, "overview")
  await tab(p, "概览").press("ArrowRight")
  await expect(tab(p, "工作记录")).toHaveAttribute("aria-selected", "true")
  await home.getByRole("link").filter({ hasText: "整理访视清单" }).click()
  await expect(p.locator("#turn-" + turn)).toBeFocused()
  await p.goBack()
  await expect(home.getByRole("link").filter({ hasText: "整理访视清单" })).toBeFocused()
  await tab(p, "研究成果").click()
  const report = p.getByRole("link").filter({ hasText: "先核对 Q48" })
  await expect(report).toContainText("正式报告")
  await fits(p, "results")
  await report.press("Enter")
  await expect(p).toHaveURL(new RegExp("#room/" + room.id + "/tasks/" + first.id + "/"))
  await expect(p.locator(".room")).toContainText("先核对 Q48")
  await p.goBack()
  await expect(report).toBeFocused()
  await tab(p, "记忆").click()
  await expect(home).toContainText("优先核对入组人群")
  await expect(home).toContainText("第 1 版")
  await fits(p, "memory")
  await tab(p, "概览").click()
  await home.getByRole("link").filter({ hasText: "复查两批" }).click()
  await expect(p).toHaveURL(new RegExp("/plan/"))
  await expect(p.locator(".room")).toContainText("复查两批")
  await p.goBack()
  await home.getByRole("link").filter({ hasText: "113" }).click()
  await expect(p.locator(".room")).toContainText("先做哪一步")
  await p.goBack()
  await p.goto("/#person/" + peer.id)
  await expect(home).toContainText("另一位成员的工作")
  await expect(home).not.toContainText("等待补充原始记录")
  await tab(p, "记忆").click()
  await expect(home).toContainText("还没有随委托")
  await expect(home).not.toContainText("优先核对入组人群")
})

test("从成员主页选课题后预选执行成员，明确指派才发送", async ({ page: p }) => {
  const { room, peer } = await project(p, "戊")
  await p.goto("/#person/" + peer.id)
  await expect(p.locator(".person-heading")).toContainText(peer.name)
  await button(p, "分派任务").press("Enter")
  await dialog(p).getByRole("button", { name: new RegExp(room.title) }).click()
  await expect(dialog(p).getByLabel("执行成员")).toHaveValue(peer.id)
  const detail = async () => (await p.request.get("/api/rooms/" + room.id, { headers })).json()
  expect((await detail()).posts).toHaveLength(0)
  await dialog(p).locator("textarea").first().fill("复核纳入排除标准")
  await fits(p, "assignment")
  await button(p, "指派任务").click()
  await expect(p).toHaveURL(new RegExp("#room/" + room.id + "/tasks/"))
  await expect(p.locator(".room")).toContainText("缺少 Q48")
  const data = await detail()
  expect(data.posts[0].recipients).toEqual([peer.id])
  await p.goBack()
  await expect(p.locator(".member-home")).toContainText("缺少 Q48")
  await expect(p.locator(".member-home")).toContainText("任务结果")
})

test("新成员可先核对加入课题的最小授权，取消和浏览不派发任务", async ({ page: p }) => {
  const { room } = await project(p, "己")
  const fresh = await post(p, "members", {
    name: "苏楠", role: "数据质量和复现检查", bio: "记录每份材料的来源和处理时间。".repeat(20),
    tools: ["search_material", "write_output"], model: "gpt-6.2-sol", runtime: "codex",
  })
  const detail = async () => (await p.request.get("/api/rooms/" + room.id, { headers })).json()
  await p.goto("/#person/" + fresh.id)
  await expect(p.locator(".person-heading")).toContainText(fresh.name)
  await expect(p.locator(".member-home")).toContainText("暂无进行中的工作")
  await fits(p, "empty")
  await button(p, "展开简介").click()
  await expect(button(p, "收起简介")).toHaveAttribute("aria-expanded", "true")
  await button(p, "收起简介").press("Enter")
  const invite = async () => {
    await button(p, "分派任务").click()
    await expect(dialog(p)).toContainText("先邀请加入课题")
    await dialog(p).getByRole("button", { name: new RegExp(room.title) }).press("Enter")
    await expect(dialog(p)).toContainText("苏楠")
  }
  await invite()
  await p.keyboard.press("Escape")
  await closed(p)
  expect((await detail()).members).toHaveLength(2)
  await invite()
  await button(p, "保存设置").click()
  await button(p, "确认更改").click()
  await closed(p)
  const after = await detail()
  expect(after.members[2]).toMatchObject({
    member_id: fresh.id, materials: [], tools: [], skills: [], can_ask: false, terminal: "off",
  })
  expect(after.posts).toHaveLength(0)
  await expect(p.locator(".member-room")).toContainText(room.title)
  await p.setViewportSize({ width: 320, height: 720 })
  await button(p, "返回成员列表").click()
  await p.getByPlaceholder("查找成员、职责或简介").fill("处理时间")
  await expect(p.locator(".member-row")).toHaveCount(1)
  await p.locator(".member-row .list-row").click()
  await expect(p.locator(".person-heading")).toContainText("苏楠")
})
