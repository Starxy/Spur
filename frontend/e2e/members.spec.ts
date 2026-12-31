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

async function fits(p: Page) {
  for (const width of [320, 390, 1280, 1440]) {
    await p.setViewportSize({ width, height: width < 400 ? 720 : 890 })
    await expect.poll(() => p.locator("main,.page-scroll,.dialog-body,dialog[open],.page,button").evaluateAll(els =>
      els.filter(el => el.clientWidth > 0 && el.scrollWidth > el.clientWidth + 3)
        .map(el => [el.className, el.scrollWidth, el.clientWidth])
    )).toEqual([])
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
