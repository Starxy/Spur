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
      await p.screenshot({ path: process.env.SPUR_TEST_SHOTS + "/" + capture + "-" + width + ".png", animations: "disabled" })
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
  const waiting = await send("模拟研究取舍")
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
  await button(p, "停用成员").click()
  const original = dialog(p).locator(".impact-work a").filter({ hasText: "模拟研究取舍" })
  await expect(original).toHaveAttribute("href", "#room/" + room.id + "/tasks/" + waiting.id + "/" + waiting.id)
  await original.press("Enter")
  await expect(p).toHaveURL(new RegExp("/tasks/" + waiting.id + "/"))
  await p.goBack()
  await closed(p)
  await expect(button(p, "停用成员")).toBeEnabled()
  await button(p, "停用成员").click()
  await original.click()
  await expect(p.locator(".room")).toContainText("模拟研究取舍")
  await p.goBack()
  await closed(p)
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

async function permissions(p: Page) {
  const skill = await post(p, "skills", { name: "方法学复核", description: "核验样本规模", body: "列出纳入排除条件。" })
  const base = { runtime: "codex", model: "gpt-6.2-sol" }
  const lead = await post(p, "members", {
    ...base, name: "林溪", role: "科研文献与证据分析", color: "leaf",
    tools: ["request_review", "search_material", "search_literature", "run_python", "write_output"],
    environment: "python", skills: [skill.id], instructions: "结论要逐项列证。",
  })
  const author = await post(p, "members", { ...base, name: "裴言", role: "实验复算" })
  const peer = await post(p, "members", {
    ...base, name: "陈葵", role: "独立复核", tools: ["read_artifact", "replay_python"],
  })
  await p.setContent("<main>Participants n = 63. Exclusions n = 4.</main>")
  const pdf = await p.pdf({ format: "A4" })
  const upload = await p.request.post("/api/materials", {
    headers: { ...headers, "Content-Type": "application/octet-stream", "X-Spur-Filename": "cohort.pdf" }, data: pdf,
  })
  expect(upload.ok(), await upload.text()).toBeTruthy()
  const file = await upload.json()
  const room = await post(p, "rooms", {
    kind: "project", title: "联合时钟对照研究", lead_id: lead.id, members: [
      { member_id: lead.id, revision: 1, tools: ["request_review", "search_material", "search_literature"],
        materials: [file.id], can_ask: true, skills: [skill.id] },
      { member_id: peer.id, revision: 1, tools: ["read_artifact", "replay_python"], can_ask: true },
      { member_id: author.id, revision: 1 },
    ],
  })
  await p.goto("/#person/" + lead.id)
  await expect(p.locator(".person-heading")).toContainText(lead.name)
  return { lead, peer, room, file }
}

test("按课题与工作方式检查三层权限，对照上次真实回执，分派前可改模型和检查协作者", async ({ page: p }) => {
  const { lead, peer, room } = await permissions(p)
  const row = (name: string) => p.locator(".capability-table tbody tr").filter({
    has: p.getByRole("rowheader", { name, exact: true }),
  })
  const active = (name: string) => row(name).locator("td").last()
  await tab(p, "能力与权限").press("Enter")
  await expect(active("Python 复算")).toContainText("运行实验脚本")
  await expect(active("文献检索")).toContainText("未提供材料")
  await p.getByLabel("检查范围").selectOption(room.id)
  await expect(row("Python 复算").locator("td")).toHaveText(["运行实验脚本", "未授权", "未启用受控复算"])
  await expect(active("阅读 PDF")).toContainText("1 份附件")
  await expect(active("文献检索")).toContainText("检索授权题录")
  await expect(active("技能版本")).toContainText("方法学复核 v1")
  await expect(active("咨询其他成员")).toContainText("本轮不开放")
  await expect(active("独立文件复核")).toContainText("本轮不开放")
  await p.getByLabel("工作方式").selectOption("brief")
  await expect(active("咨询其他成员")).toContainText("可咨询 2 位成员")
  await expect(active("独立文件复核")).toContainText("安排复核")
  await fits(p, "capabilities")
  await p.getByLabel("工作方式").selectOption("message")
  await expect(active("技能版本")).toHaveText("无")
  await expect(active("阅读 PDF")).toContainText("1 份附件")
  await expect(active("文献检索")).toContainText("本轮不启用")
  await button(p, "重新自检").press("Enter")
  await expect(button(p, "重新自检")).toBeEnabled()
  const details = async () => (await p.request.get("/api/rooms/" + room.id, { headers })).json()
  expect((await details()).posts).toHaveLength(0)
  await button(p, "分派任务").click()
  await dialog(p).getByRole("button", { name: new RegExp(room.title) }).click()
  await button(p, "负责人自主协作").click()
  const preview = dialog(p).locator(".preflight")
  await expect(preview).toContainText("模型可用")
  await preview.locator(":scope > summary").click()
  await expect(active("独立文件复核")).toContainText("安排复核")
  await dialog(p).getByLabel("检查成员").selectOption(peer.id)
  await expect(active("Python 复算")).toContainText("复跑送审脚本")
  await dialog(p).getByLabel("检查成员").selectOption(lead.id)
  await dialog(p).locator(".turn-engine").selectOption("agy/gemini-4-neon")
  await expect(active("模型连接")).toContainText("gemini-4-neon")
  await fits(p, "preflight")
  await preview.locator(":scope > summary").click()
  await dialog(p).locator("textarea").first().fill("核对两个版本的纳入标准")
  expect((await details()).posts).toHaveLength(0)
  await button(p, "交给负责人").press("Enter")
  await expect(p.locator(".room")).toContainText("先核对 Q48")
  await p.goBack()
  await expect(tab(p, "能力与权限")).toHaveAttribute("aria-selected", "true")
  await p.getByLabel("检查范围").selectOption(room.id)
  await p.getByLabel("工作方式").selectOption("brief")
  await expect(active("模型连接")).toContainText("gpt-6.2-sol")
  const receipt = p.locator("details").filter({ hasText: "最近一次发送回执" })
  await receipt.locator("summary").click()
  await expect(receipt).toContainText("gemini-4-neon")
  await expect(receipt).toContainText("方法学复核 v1")
  await expect(receipt).toContainText("附件 1 份")
  await receipt.getByRole("link", { name: "打开这轮工作" }).press("Enter")
  await expect(p).toHaveURL(new RegExp("#room/" + room.id + "/tasks/"))
  await p.goBack()
  await expect(p.getByLabel("检查范围")).toHaveValue(room.id)
  await expect(p.getByLabel("工作方式")).toHaveValue("brief")
  await expect(receipt.getByRole("link", { name: "打开这轮工作" })).toBeFocused()
  await receipt.getByRole("link", { name: "打开这轮工作" }).press("Enter")
  await expect(p.locator(".room")).toContainText("先核对 Q48")
  await p.goBack()
  await expect(p.getByLabel("检查范围")).toHaveValue(room.id)
  await expect(receipt.getByRole("link", { name: "打开这轮工作" })).toBeFocused()
  await p.goto("/#person/" + peer.id)
  await tab(p, "能力与权限").press("Enter")
  await p.getByLabel("检查范围").selectOption(room.id)
  await p.getByLabel("工作方式").selectOption("review")
  await expect(active("联网搜索")).toContainText("本轮不启用")
  await expect(active("终端")).not.toContainText("常规终端")
  await expect(active("咨询其他成员")).toContainText("本轮不开放")
  await expect(active("独立文件复核")).toContainText("读取送审文件")
})

test("模型不可用时分派前有处理入口，调整课题后能保留原始要求再核对", async ({ page: p }) => {
  const { lead, room } = await project(p, "庚")
  const settings = {
    name: lead.name, role: lead.role, instructions: lead.instructions, color: lead.color, model: "unknown-model",
    runtime: lead.runtime, tools: lead.tools, revision: 1, disabled: false,
  }
  const change = await p.request.put("/api/members/" + lead.id, { headers, data: settings })
  expect(change.ok()).toBeTruthy()
  await p.reload()
  await button(p, "分派任务").click()
  await dialog(p).getByRole("button", { name: new RegExp(room.title) }).click()
  const form = p.getByRole("dialog", { name: "发起委托" })
  await form.locator("textarea").first().fill("保留这段核对要求")
  await expect(form.locator(".preflight summary").first()).toContainText("当前账号没有成员所选模型")
  await form.locator(".preflight summary").first().click()
  await expect(form.locator(".preflight").getByRole("button", { name: "检查连接" })).toBeVisible()
  await form.locator(".preflight").getByRole("button", { name: "调整课题授权" }).click()
  await dialog(p).getByLabel("课题负责人").selectOption("")
  await button(p, "保存设置").click()
  await button(p, "确认更改").click()
  await expect(button(p, "指派任务")).toBeDisabled()
  await button(p, "保留要求，按新分工重新核对").click()
  await expect(form.locator("textarea").first()).toHaveValue("保留这段核对要求")
  await form.locator(".turn-engine").selectOption("codex/gpt-6.2-sol")
  await expect(form.locator(".preflight summary").first()).toContainText("模型可用")
  await p.keyboard.press("Escape")
  await closed(p)
  const result = await (await p.request.get("/api/rooms/" + room.id, { headers })).json()
  expect(result.posts).toHaveLength(0)
})

test("手动技能按委托中点名的版本启用，检查只发送配置编号", async ({ page: p }) => {
  const files = [
    ["SKILL.md", "---\nname: sample-audit\ndescription: Verify the sample count.\n---\nCompare the counts."],
    ["agents/openai.yaml", "interface:\n  display_name: 样本计数核查\npolicy:\n  allow_implicit_invocation: false\n"],
  ].map(([path, content]) => ({ path: "sample-audit/" + path, data: Buffer.from(content).toString("base64") }))
  const preview = (await post(p, "skill-import", { files })).items[0]
  const selected = [{ slug: preview.slug, checksum: preview.sha256 }]
  const skill = (await post(p, "skill-import", { files, selected })).saved[0]
  const member = await post(p, "members", {
    name: "邵雯", role: "数据核查", runtime: "codex", model: "gpt-6.2-sol", skills: [skill.id],
  })
  const room = await post(p, "rooms", {
    kind: "project", title: "抽样核验", members: [{ member_id: member.id, revision: 1, skills: [skill.id] }],
  })
  await p.goto("/#person/" + member.id)
  const reads: string[] = []
  p.on("request", req => {
    if (req.url().includes("/capabilities")) reads.push(req.method() + " " + decodeURIComponent(req.url()))
  })
  await button(p, "分派任务").click()
  await dialog(p).getByRole("button", { name: new RegExp(room.title) }).click()
  const form = dialog(p)
  await form.locator(".preflight > summary").click()
  const row = form.getByRole("row").filter({ hasText: "技能版本" })
  const active = row.getByRole("cell").last()
  await expect(active).toHaveText("无")
  await expect(form.locator(".preflight")).toContainText("需在消息中点名的技能")
  const text = form.getByLabel("委托内容")
  await text.fill("整理未发出的原始草稿 $sample-auditor")
  await expect(active).toHaveText("无")
  await text.fill("整理未发出的原始草稿 $sample-audit 先核对。")
  await expect(active).toHaveText("样本计数核查 v1")
  await expect(form.locator(".preflight")).toContainText("读取技能")
  await text.fill("整理未发出的原始草稿")
  await expect(active).toHaveText("无")
  expect(reads.length).toBeGreaterThan(1)
  expect(reads.every(s => s.startsWith("GET ") && !s.includes("草稿") && !s.includes("sample-audit"))).toBe(true)
  expect(reads.some(s => s.includes(skill.id))).toBe(true)
  await p.keyboard.press("Escape")
  await closed(p)
  expect((await (await p.request.get("/api/rooms/" + room.id, { headers })).json()).posts).toHaveLength(0)
})
