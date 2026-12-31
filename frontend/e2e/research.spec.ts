import { project } from "./project"
import { expect, test, type Page } from "@playwright/test"
import type { Conversation, Member, Room } from "../src/api"

const headers = { "X-Spur-Client": "v2" }

async function create<T>(page: Page, path: string, data: object): Promise<T> {
  const response = await page.request.post("/api/" + path, { headers, data })
  expect(response.ok()).toBeTruthy()
  return response.json()
}

async function upload(page: Page, name: string, content: string) {
  const response = await page.request.post("/api/materials", {
    headers: { ...headers, "X-Spur-Filename": encodeURIComponent(name) },
    data: Buffer.from(content),
  })
  expect(response.ok()).toBeTruthy()
  return (await response.json()).id as string
}

async function fit(p: Page, width: number) {
  await p.setViewportSize({ width, height: width > 500 ? 900 : 730 })
  const overflow = await p
    .locator("body,main,.page-scroll,.dialog-body,.transcript,.compose-zone,.table-profile,.research-records,button")
    .evaluateAll((items) =>
      items.filter((e) => e.clientWidth && e.scrollWidth - e.clientWidth > 3).map((e) => e.className)
    )
  expect(overflow).toEqual([])
}

async function direct(page: Page, name: string, note = false) {
  const person = await create<Member>(page, "members", {
    name, role: "核对观测样本", model: "gpt-6.2-sol", runtime: "codex",
    tools: ["search_literature", "inspect_tables", ...(note ? ["record_finding"] : [])],
  })
  const chat = await create<Conversation>(page, "chats", { member_id: person.id })
  const materials = [
    await upload(page, "观测记录.json", JSON.stringify([
      { title: "🧪 sensor" }, { title: "Synthetic cohort", abstract: "Observatory data" },
    ])),
    await upload(page, "台站 A.csv", 'id,visit,score\n01,A,1\n02,A,2\n03,A,3\n04,A,0'),
    await upload(page, "台站 B.csv", 'id,visit,score\r\n01,A,5\r\n02,A,NA\r\n03,B,2\r\n04,A,1'),
    await upload(page, "台站 C.csv", 'id,visit,score\n01,A,7\n02,A,2\n03,A,0\n04,A,1'),
  ]
  const access = await page.request.put("/api/chats/" + chat.id + "/access", { headers, data: { materials, revision: 1 } })
  expect(access.ok()).toBeTruthy()
  await page.goto("/#chat/" + chat.id)
  const box = page.getByLabel("消息内容", { exact: true })
  await page.getByLabel("工作模式", { exact: true }).selectOption("controlled")
  await box.fill("模拟查先例和核对样本")
  await box.press("Enter")
  await expect(page.locator(".answer .markdown")).toContainText("数值齐全的记录有 2 组。")
  return chat
}

test("空名册和课题页不展示示例入口，已有课题仍可查看委托，确认前不投递", async ({ page: p }) => {
  await p.goto("/#members")
  await expect(p.locator(".welcome")).toBeVisible()
  await expect(p.locator(".welcome")).not.toContainText("示例")
  await p.goto("/#rooms")
  await expect(p.locator(".room-start")).toBeVisible()
  await expect(p.locator(".rooms")).not.toContainText("示例")
  for (const width of [1440, 1280, 390, 320]) await fit(p, width)
  for (const url of ["/api/example", "/api/design-example"]) {
    expect((await p.request.get(url, { headers })).status()).toBe(404)
    expect((await p.request.post(url, { headers, data: {} })).status()).toBe(404)
  }
  const room_id = await project(p)
  await p.reload()
  await p.locator(".room-list button").first().click()
  await expect(p).toHaveURL(new RegExp("#room/" + room_id + "$"))
  await expect(p.getByText("已有委托草稿")).toHaveCount(0)
  await p.getByRole("button", { name: "发起委托", exact: true }).click()
  const box = p.getByRole("textbox", { name: "委托内容" })
  await expect(box).toHaveValue("")
  await box.fill("核对两次测量的差异")
  await p.getByRole("button", { name: "直接指派", exact: true }).click()
  await p.getByRole("button", { name: "负责人自主协作", exact: true }).click()
  await expect(box).toHaveValue("核对两次测量的差异")
  await expect(p.getByLabel("允许自动跟进")).not.toBeChecked()
  await fit(p, 320)
  await p.keyboard.press("Escape")
  const room = await (await p.request.get("/api/rooms/" + room_id, { headers })).json()
  expect(room.posts).toEqual([])
})

test("任务里发起独立评议，收到定稿后综合，重新打开可看原文", async ({ page: p }) => {
  const id = await project(p)
  const detail = async (): Promise<Room> => (await p.request.get("/api/rooms/" + id, { headers })).json()
  const room = await detail()
  await p.goto("/#room/" + id + "/plan/" + room.questions[0].id)
  const input = p.getByLabel("任务讨论内容")
  await input.fill("两个来源指向同一项观察时，应怎样调整判断？")
  await p.getByLabel("消息类型").selectOption("panel")
  await expect(p.locator(".group-zone")).toContainText("仅附共同材料（2 份）")
  await expect(p.getByLabel("工作模式")).toHaveCount(0)
  await p.getByRole("button", { name: "选择评议人" }).click()
  const picker = p.getByRole("dialog", { name: "点名成员" })
  await expect(picker.getByRole("checkbox", { name: /综合/ })).toBeDisabled()
  await picker.getByRole("checkbox", { name: /潘雨/ }).uncheck()
  await expect(picker.getByRole("button", { name: /确定/ })).toBeDisabled()
  await p.keyboard.press("Escape")
  for (const width of [1440, 390, 320]) await fit(p, width)
  await p.getByRole("button", { name: "发起独立评议" }).click()
  await expect(p.getByText("汇总了 2 份意见。")).toBeVisible({ timeout: 15000 })
  const sent = (await detail()).posts.at(-1)!
  expect(sent.panel_lead).toEqual(room.lead_id)
  expect(sent.deliveries.map(t => t.attempts?.[0].scope.panel_role)).toEqual(["reviewer", "reviewer", "chair"])
  expect(sent.deliveries.at(-1)?.attempts?.[0].scope.opinions).toHaveLength(2)
  await p.reload()
  await expect(p.getByText("独立意见", { exact: true })).toHaveCount(2)
  await expect(p.getByText("综合建议", { exact: true })).toBeVisible()
  await expect(p.getByLabel("消息类型")).toHaveValue("message")
  await expect(input).toHaveValue("")
  await p.locator(".panel-opinion summary").first().click()
  await expect(p.locator(".panel-opinion[open]")).toContainText("单独作答")
  await p.getByLabel("消息类型").selectOption("panel")
  await expect(input).toHaveValue("")
  await input.fill("哪条异议改变了建议？")
  await fit(p, 320)
  await p.getByRole("button", { name: "带入上轮建议" }).click()
  await expect(input).toHaveValue("上轮综合建议\n> 汇总了 2 份意见。\n\n哪条异议改变了建议？")
  expect((await detail()).posts).toHaveLength(1)
  await p.getByRole("button", { name: "发起独立评议" }).click()
  // A send keeps the live transcript open. Collapse it to compare rounds.
  await expect(p.locator(".group-post")).toHaveCount(2)
  await expect(p.locator(".group-post").last()).toContainText("汇总了 2 份意见。", { timeout: 15000 })
  await p.getByRole("button", { name: "收起讨论" }).click()
  const rounds = p.getByLabel("评议轮次")
  await expect(rounds).toHaveValue("1", { timeout: 15000 })
  await p.getByText("查看本轮提问", { exact: true }).click()
  await expect(p.locator(".panel-question")).toContainText("哪条异议")
  await rounds.selectOption("0")
  await expect(p.locator(".panel-question")).toContainText("两个来源")
  await expect(p.locator(".panel-question")).not.toContainText("哪条异议")
  expect((await detail()).posts).toHaveLength(2)
  await input.fill("先单独追问。")
  await p.getByRole("button", { name: "发送任务讨论" }).click()
  await expect(p.locator(".group-post")).toHaveCount(3)
  await p.getByLabel("消息类型").selectOption("panel")
  await expect(input).toHaveValue("")
  await p.getByRole("button", { name: "带入上轮建议" }).click()
  await expect(input).toHaveValue("上轮综合建议\n> 汇总了 2 份意见。\n\n")
  expect((await detail()).posts).toHaveLength(3)
})

test("从当次检索定位到摘要和表格原文，重试和键盘返回不发新消息", async ({ page }) => {
  const chat = await direct(page, "原件核对")
  const reads = page.locator(".answer .research-link")
  await expect(reads).toHaveCount(3)
  await page.route("**/api/research/*", (r) => r.abort(), { times: 1 })
  const literature = reads.filter({ hasText: "命中 1 项" })
  const drawer = page.locator("dialog.research-detail")
  const mark = page.locator("dialog.preview mark")
  await literature.press("Enter")
  await drawer.getByRole("button", { name: "重新读取记录" }).click()
  await expect(drawer).toContainText("3 份材料未检索")
  await expect(drawer.locator(".literature-hit")).toContainText("题录第 2 条")
  await expect(drawer.locator(".literature-hit")).toContainText("摘要摘录")
  const original = drawer.locator(".literature-hit .original")
  await original.press("Enter")
  await expect(mark).toHaveText('{"title":"Synthetic cohort","abstract":"Observatory data"}')
  await fit(page, 320)
  await page.keyboard.press("Escape")
  await expect(original).toBeFocused()
  await page.keyboard.press("Escape")
  await expect(literature).toBeFocused()
  await reads.filter({ hasText: "命中 0 项" }).click()
  await expect(drawer).toContainText("当前检索没有命中")
  await page.keyboard.press("Escape")
  const tables = reads.filter({ hasText: "3 张表" })
  await tables.press("Enter")
  await expect(drawer.locator(".table-summary")).toContainText("2 组数值齐全")
  await expect(drawer.locator(".table-profile")).toHaveCount(3)
  for (const width of [1440, 1280, 390, 320]) await fit(page, width)
  const missing = drawer.locator(".sample-lines").filter({ hasText: "结果缺失" }).getByRole("button")
  await missing.press("Enter")
  await expect(mark).toHaveText("02,A,NA")
  await page.keyboard.press("Escape")
  await expect(missing).toBeFocused()
  await page.keyboard.press("Escape")
  await expect(tables).toBeFocused()
  const data: Conversation = await (await page.request.get("/api/chats/" + chat.id, { headers })).json()
  expect(data.turns).toHaveLength(1)
  expect(data.turns[0].research).toHaveLength(3)
})

test("按成员和证据查阅笔记，撤权后仍能回看并定位到原消息", async ({ page: p }) => {
  const chat = await direct(p, "核对员", true)
  const open = p.getByRole("button", { name: "研究记录", exact: true })
  const index = p.locator('dialog.research-detail').first()
  await p.locator(".research-records summary").press("Enter")
  await expect(p.locator(".notebook-entry")).toHaveCount(2)
  await open.press("Enter")
  await expect(index.locator(".notebook-entry")).toHaveCount(2)
  await index.getByRole("button", { name: "笔记", exact: true }).click()
  await index.getByRole("textbox").fill("不存在的作者")
  await expect(index).toContainText("没有符合条件")
  await index.getByRole("textbox").fill("先例")
  await expect(index.locator(".notebook-entry")).toHaveCount(1)
  const hit = index.locator(".notebook-entry .research-link")
  await hit.press("Enter")
  await expect(p.locator(".literature-hit[aria-current]")).toContainText("Synthetic cohort")
  await p.keyboard.press("Escape")
  await expect(hit).toBeFocused()
  await index.getByRole("textbox").fill("反例")
  await expect(index).toContainText("限制　不能比较全部样本")
  await expect(index).toContainText("建议　请核对缺失值")
  await index.getByRole("textbox").fill("核对员")
  for (const width of [1440, 1280, 390, 320]) await fit(p, width)
  await p.keyboard.press("Escape")
  await expect(open).toBeFocused()
  const path = "/api/chats/" + chat.id
  const access = await p.request.put(path + "/access", { headers, data: { revision: 2, materials: [] } })
  expect(access.ok()).toBeTruthy()
  await p.reload()
  await open.click()
  await expect(index.locator(".notebook-group")).toContainText("历史会话")
  await index.getByRole("button", { name: "查看原消息" }).press("Enter")
  await expect(p.locator("article[id^=turn-]")).toBeFocused()
  const detail: Conversation = await (await p.request.get(path, { headers })).json()
  expect(detail.turns).toHaveLength(1)
  expect(detail.materials).toEqual([])
  expect(detail.session_id).not.toBe(detail.turns[0].session_id)
})

test("从最近会话继续，筛选、折叠和返回不会串用两份单聊草稿", async ({ page: p }) => {
  const person = await create<Member>(p, "members", { name: "青禾", role: "审查先例", model: "gpt-6.2-sol", runtime: "codex" })
  const first = await create<Conversation>(p, "chats", { member_id: person.id, title: "文献综述" })
  const second = await create<Conversation>(p, "chats", { member_id: person.id, title: "补充对照" })
  await p.goto("/")
  await p.getByRole("navigation").getByRole("button", { name: "消息", exact: true }).click()
  await expect(p).toHaveURL(new RegExp("#chat/" + second.id + "$"))
  const text = p.getByLabel("消息内容", { exact: true })
  await text.fill("关于对照的草稿")
  const nav = p.getByRole("navigation", { name: "工作台导航" })
  await nav.getByLabel("会话类型").selectOption("chat")
  const search = nav.getByRole("textbox", { name: "搜索会话或成员" })
  await search.fill("青禾")
  await expect(nav.locator(".conversation-row")).toHaveCount(2)
  await search.fill("文献综述")
  await search.press("ArrowDown")
  await expect(nav.locator(".conversation-row")).toBeFocused()
  await p.keyboard.press("Enter")
  await expect(p).toHaveURL(new RegExp("#chat/" + first.id + "$"))
  await expect(text).toHaveValue("")
  await text.fill("先例草稿")
  await search.fill("没有这种会话")
  await expect(nav.getByRole("status")).toHaveText(/没有匹配的会话/)
  await search.press("Escape")
  await expect(search).toHaveValue("")
  await nav.getByRole("button", { name: "收起侧栏" }).press("Enter")
  await expect(search).toHaveCount(0)
  await nav.getByRole("button", { name: "展开侧栏" }).press("Enter")
  await nav.locator(".conversation-row").filter({ hasText: "补充对照" }).click()
  await expect(text).toHaveValue("关于对照的草稿")
  await fit(p, 320)
  const back = p.getByRole("button", { name: "打开导航" })
  await back.press("Enter")
  await search.fill("文献")
  await search.press("Escape")
  await expect(nav).toBeVisible()
  await expect(search).toHaveValue("")
  await p.keyboard.press("Escape")
  await expect(back).toBeFocused()
  await back.click()
  await nav.locator(".conversation-row").filter({ hasText: "文献综述" }).click()
  await expect(p.locator("dialog[open]")).toHaveCount(0)
  await expect(text).toHaveValue("先例草稿")
  await p.goBack()
  await expect(text).toHaveValue("关于对照的草稿")
  await p.goto("/")
  await p.getByRole("button", { name: "打开导航" }).click()
  await expect(nav).toBeVisible()
  await fit(p, 390)
})

test("用 # 引用已授权的同名版本，点回原件不新增授权或调用", async ({ page: p }) => {
  const member = await create<Member>(p, "members", {
    name: "核查旧稿", role: "对照原文", runtime: "codex", model: "gpt-6.2-sol",
  })
  const path = "chats/" + (await create<Conversation>(p, "chats", { member_id: member.id })).id
  const materials = [await upload(p, "记录.md", "第一稿"), await upload(p, "记录.md", "带对照的第二稿")]
  await upload(p, "私有备忘.md", "未授权")
  const grants = await p.request.put("/api/" + path + "/access", { headers, data: { materials, revision: 1 } })
  expect(grants.ok()).toBeTruthy()
  const chat = await grants.json()
  await p.goto("/#chat/" + chat.id)
  const text = p.getByLabel("消息内容", { exact: true })
  await text.fill("比较 #")
  const options = p.locator(".mention-menu").getByRole("option")
  await expect(options).toHaveCount(2)
  const version = (await options.last().locator(".hint").innerText()).slice(0, 12)
  await expect(options.first()).not.toContainText(version)
  await text.press("ArrowDown")
  await expect(options.last()).toHaveAttribute("aria-selected", "true")
  await text.dispatchEvent("keydown", { key: "Enter", bubbles: true, isComposing: true })
  await expect(text).toHaveValue("比较 #")
  await text.press("Enter")
  await expect(text).toHaveValue("比较 #「记录.md · " + version + "」 ")
  await expect(p.locator(".exchange")).toHaveCount(0)
  // Move to the reference as soon as it renders, before the send callback
  // restores focus. Pressing Enter must still activate that exact version.
  await p.evaluate(() => {
    const watch = new MutationObserver(() => {
      const reference = document.querySelector<HTMLButtonElement>(".source-mention")
      if (!reference) return
      watch.disconnect()
      reference.focus()
    })
    watch.observe(document.body, { childList: true, subtree: true })
  })
  await text.press("Enter")
  const ref = p.locator(".source-mention")
  await expect(ref).toContainText(version)
  await expect(text).toHaveValue("")
  await p.evaluate(() => new Promise<void>(done => requestAnimationFrame(() => requestAnimationFrame(() => done()))))
  await expect(ref).toBeFocused()
  await p.keyboard.press("Enter")
  await expect(p.locator(".preview pre")).toHaveText("第一稿")
  await p.keyboard.press("Escape")
  await expect(ref).toBeFocused()
  await text.fill("# 标题")
  await expect(options).toHaveCount(0)
  await p.getByRole("button", { name: "引用已授权材料" }).click()
  await expect(options).toHaveCount(2)
  await expect(text).toBeFocused()
  await text.pressSequentially(version)
  await expect(options).toHaveCount(1)
  await expect(options).toContainText(version)
  await text.press("Escape")
  await expect(text).toHaveValue("# 标题#" + version)
  await expect(options).toHaveCount(0)
  const result: Conversation = await (await p.request.get("/api/" + path, { headers })).json()
  expect(result.turns).toHaveLength(1)
  expect(result.materials.sort()).toEqual(materials.sort())
})

test("群引用只显示所有成员共同获准的版本，公告不启动成员", async ({ page: p }) => {
  const shared = await upload(p, "公开说明.txt", "同一份原件")
  const privateDoc = await upload(p, "内部限制.txt", "仅限一位成员")
  const members = []
  for (const name of ["方法审查", "材料核查"]) {
    const person = await create<Member>(p, "members", { name, role: name, runtime: "codex", model: "gpt-6.2-sol" })
    members.push({ member_id: person.id, revision: person.revision, materials: members.length ? [shared] : [shared, privateDoc] })
  }
  const room = await create<Room>(p, "rooms", { kind: "group", title: "可引用版本", members })
  await p.goto("/#room/" + room.id)
  await p.getByRole("button", { name: "点名方法审查" }).click()
  const field = p.getByLabel("群消息内容")
  await field.fill("请看 #")
  const list = p.getByRole("listbox", { name: "工作目录文件与共享材料" })
  await expect(list.getByRole("option")).toHaveCount(1)
  await expect(list).toContainText("公开说明.txt")
  await expect(list).not.toContainText("内部限制.txt")
  for (const width of [1440, 1280, 390, 320]) await fit(p, width)
  await list.getByRole("option").click()
  await expect(field).toHaveValue(/^请看 #「公开说明.txt · [a-f0-9]{12}」 $/)
  await p.getByLabel("消息类型").selectOption("note")
  await field.press("Enter")
  const ref = p.locator(".source-mention")
  await ref.press("Enter")
  await expect(p.locator(".preview pre")).toHaveText("同一份原件")
  await p.keyboard.press("Escape")
  await expect(ref).toBeFocused()
  const updated: Room = await (await p.request.get("/api/rooms/" + room.id, { headers })).json()
  expect(updated.posts).toHaveLength(1)
  expect(updated.posts[0].deliveries).toEqual([])
})

test("概览和委托都能用井号引用本机相对路径，区分同名随附版本，选择不投递", async ({ page: p }) => {
  const version = await upload(p, "结果.md", "已保存的单独版本")
  const lead = await create<Member>(p, "members", {
    name: "目录核对", role: "阅读", runtime: "codex", model: "gpt-6.2-sol",
  })
  const room = await create<Room>(p, "rooms", {
    kind: "project", title: "工作目录和版本", lead_id: lead.id,
    members: [{ member_id: lead.id, revision: lead.revision, materials: [version] }],
  })
  let requests = 0
  let release!: () => void
  const loading = new Promise<void>(resolve => { release = resolve })
  await p.route("**/api/rooms/*/directory/*/files", async route => {
    requests++
    await loading
    await route.fulfill({ json: { files: [{ path: "报告/结果.md", size: 30 }], more: false } })
  })
  await p.goto("/#room/" + room.id)
  const input = p.getByLabel("群消息内容")
  await expect(input).toBeVisible()
  expect(requests).toBe(0)
  await input.fill("请看#结果")
  const menu = p.getByRole("listbox", { name: "工作目录文件与共享材料" })
  await expect(menu).toContainText("正在查找文件")
  await input.press("Enter")
  await expect(input).toHaveValue("请看#结果")
  release()
  await expect(menu.getByRole("option")).toHaveCount(2)
  await expect(menu).toContainText("工作目录")
  await expect(menu).toContainText("随附版本")
  for (const width of [1440, 390, 320]) await fit(p, width)
  await input.press("Enter")
  await expect(input).toHaveValue("请看#「报告/结果.md」 ")
  await expect(menu).toHaveCount(0)
  await p.getByRole("button", { name: "发起委托", exact: true }).click()
  const draft = p.getByLabel("委托内容")
  await draft.fill("核对 #")
  const files = p.getByRole("listbox", { name: "工作目录文件" })
  await expect(files.getByRole("option")).toHaveCount(1)
  await fit(p, 320)
  await draft.press("Enter")
  await expect(draft).toHaveValue("核对 #「报告/结果.md」 ")
  await p.keyboard.press("Escape")
  await expect(input).toHaveValue("请看#「报告/结果.md」 ")
  const detail: Room = await (await p.request.get("/api/rooms/" + room.id, { headers })).json()
  expect(detail.posts).toEqual([])
  expect(detail.members[0].materials).toEqual([version])
})

test("按同题会商比较两份正式答复，从报告定位相关投递再返回", async ({ page: p }) => {
  const members = []
  const papers = [await upload(p, "会商题录.json", JSON.stringify([{
    title: "Synthetic Observatory Study", abstract: "Observatory simulation only.",
  }]))]
  const tables = [
    await upload(p, "访视甲.csv", "id,visit,score\n8,V2,10\n9,V1,20"),
    await upload(p, "访视乙.csv", "id,visit,score\n8,V1,5\n9,V1,22"),
  ]
  for (const role of ["统筹", "文献", "数据"]) {
    const lead = role === "统筹"
    const tools = lead ? ["convene"] : [role === "文献" ? "search_literature" : "inspect_tables"]
    const materials = lead ? [] : role === "文献" ? papers : tables
    const member = await create<Member>(p, "members", {
      name: "会商" + role, role, tools, runtime: "codex", model: "gpt-6.2-sol",
    })
    members.push({ member_id: member.id, revision: member.revision, tools, can_ask: lead, materials })
  }
  const room = await create<Room>(p, "rooms", {
    kind: "project", title: "会商意见", goal: "复查对齐条件", members, lead_id: members[0].member_id,
  })
  await p.goto("/#room/" + room.id)
  await p.getByRole("button", { name: "发起委托" }).click()
  const form = p.getByRole("dialog")
  await form.getByLabel("工作模式", { exact: true }).selectOption("controlled")
  await form.getByLabel("委托内容").fill("模拟专题会商")
  await form.getByRole("button", { name: "交给负责人" }).click()
  await expect(p.locator(".official .markdown").first()).toContainText("暂不共用", { timeout: 18000 })
  const reading = (await p.locator(".official .markdown").first().innerText()).match(/第二条读数为 (20|22)/)
  expect(reading).toBeTruthy()
  await p.goto("/#home")
  const excerpt = p.locator('.home-report[href^="#room/' + room.id + '/reports/"]')
  await expect(excerpt).toContainText("暂不共用")
  await expect(excerpt).toContainText(reading![0])
  await expect(excerpt).not.toContainText(/[a-f0-9]{32}|[|`]/)
  // Reach the evidence control before the next animation frame restores the report anchor.
  await p.evaluate(() => {
    const ready = new MutationObserver(() => {
      const summary = document.querySelector<HTMLElement>(".report-list .numeric-check summary")
      if (!summary) return
      ready.disconnect()
      summary.focus()
    })
    ready.observe(document.body, { childList: true, subtree: true })
  })
  await excerpt.press("Enter")
  const open = p.locator(".report-list").getByRole("button", { name: /查看会商 · 已答复 2\/2/ })
  await expect(p.locator(".report-list .official")).not.toContainText("未收到正式文件")
  await expect(p.locator(".report-list .official")).not.toContainText("没有文件复核记录")
  const result = p.locator(".report-list .official")
  const proof = result.locator(".numeric-check")
  await proof.locator("summary").evaluate(() => new Promise(requestAnimationFrame))
  await expect(proof.locator("summary")).toBeFocused()
  await p.keyboard.press("Enter")
  await expect(proof.getByText(/数据行 2 · 原文件第 3 行/)).toBeVisible()
  await proof.getByRole("button", { name: /查看原件/ }).press("Enter")
  await expect(p.locator("dialog.preview pre")).toContainText("id,visit,score")
  await p.keyboard.press("Escape")
  await expect(proof.getByRole("button", { name: /查看原件/ })).toBeFocused()
  await proof.locator("summary").press("Enter")
  const refs = result.locator(".report-citation")
  await expect(refs).toHaveCount(3)
  await expect(result.locator("a button,pre button")).toHaveCount(0)
  await expect(result.locator("p").filter({ hasText: "未引用" }).locator("code")).toHaveText(/^[0-9a-f]{32}$/)
  await refs.filter({ hasText: "会商文献" }).press("Enter")
  await expect(p.getByRole("dialog", { name: /会商文献 · 答复/ })).toContainText("最后一条限制")
  await p.keyboard.press("Escape")
  await expect(refs.filter({ hasText: "会商文献" })).toBeFocused()
  const receipt = refs.filter({ hasText: "对表记录" })
  const reportTables = result.locator(".markdown table")
  const doi = reportTables.first().locator("td code").first()
  for (const width of [1440, 1280, 390, 320]) {
    await fit(p, width)
    const lines = await doi.evaluate((e) => {
      const range = document.createRange()
      range.selectNodeContents(e)
      return range.getClientRects().length
    })
    expect(lines, "文献编号不应被拆开").toBe(1)
    await expect(reportTables.last().locator("td").first()).toHaveCSS("display", "table-cell")
    await expect(reportTables.first().locator("td").first()).toHaveCSS("display", width < 400 ? "block" : "table-cell")
    await expect(reportTables.first().getByRole("columnheader")).toHaveCount(3)
  }
  await expect(reportTables.first().locator(".column-label")).toHaveText(["先例与原件", "对齐依据", "对判断的影响"])
  await receipt.press("Enter")
  await expect(p.getByRole("dialog", { name: "核对数据表" }).locator(".table-profile")).toHaveCount(2)
  await p.keyboard.press("Escape")
  await expect(receipt).toBeFocused()
  await fit(p, 1280)
  await open.press("Enter")
  const review = p.getByRole("dialog", { name: "专题会商" })
  await expect(review.locator("section")).toHaveCount(1)
  await expect(review.getByText("已送达发起人")).toHaveCount(2)
  await expect(review.getByText(/同轮投递/)).toHaveCount(1)
  await expect(review.locator("article").filter({ hasText: "会商文献" })).toContainText("需补全文")
  await expect(review.locator("article").filter({ hasText: "会商数据" })).toContainText("访视不能配对")
  await expect(review).not.toContainText("已交回会商意见")
  for (const width of [1440, 1280, 390, 320]) await fit(p, width)
  const paper = review.locator(".opinion").filter({ hasText: "会商文献" })
  const sample = review.locator(".opinion").filter({ hasText: "会商数据" })
  await expect(sample).toBeInViewport()
  await expect(paper).not.toContainText("最后一条限制")
  await review.getByRole("button", { name: "展开完整问题" }).press("Enter")
  await expect(review.getByRole("heading", { name: /台站覆盖和测量单位/ })).toBeVisible()
  await review.getByRole("button", { name: "收起问题" }).press("Enter")
  await paper.getByRole("button", { name: "展开完整答复" }).press("Enter")
  await expect(paper.locator(".markdown strong")).toHaveText("最后一条限制")
  await paper.getByRole("button", { name: "收起答复" }).press("Enter")
  await expect(paper.getByRole("button", { name: "展开完整答复" })).toBeFocused()
  await paper.locator(".response-records>summary").press("Enter")
  await expect(paper.locator(".research-link")).toHaveCount(1)
  await paper.getByRole("button", { name: /检索 1 份，命中 1 项/ }).press("Enter")
  const found = p.getByRole("dialog", { name: "文献检索" })
  await expect(found).toContainText("命中题录 1 条，其中 1 条含摘要，1 条无可识别 DOI")
  await expect(found).toContainText("标题「Observatory」、摘要「Observatory」")
  await expect(found.locator(".literature-hit blockquote")).toHaveText("Observatory simulation only.")
  await found.locator(".literature-hit .original").click()
  await expect(p.locator("dialog.preview mark")).toContainText("Synthetic Observatory Study")
  await p.keyboard.press("Escape")
  await p.keyboard.press("Escape")
  await expect(paper.locator(".research-link")).toBeFocused()
  await sample.locator(".response-records>summary").press("Enter")
  await expect(sample.locator(".research-link")).toHaveCount(1)
  await sample.getByRole("button", { name: /2 张表共用/ }).press("Enter")
  await p.getByRole("dialog", { name: "核对数据表" }).locator(".sample-lines button").first().click()
  await expect(p.locator("dialog.preview mark")).toContainText(/^8,V/)
  await p.keyboard.press("Escape")
  await p.keyboard.press("Escape")
  await expect(sample.locator(".research-link")).toBeFocused()
  await fit(p, 320)
  await p.keyboard.press("Escape")
  await expect(open).toBeFocused()
  await open.press("Enter")
  await review.locator("article").filter({ hasText: "会商数据" }).getByRole("button", { name: /查看答复/ }).press("Enter")
  await expect(p.locator(".handoff:focus")).toContainText("访视不能配对")
  await p.goBack()
  await expect(open).toBeVisible()
  const detail: Room = await (await p.request.get("/api/rooms/" + room.id, { headers })).json()
  expect(detail.posts.map((post) => post.kind)).toEqual([
    "brief", "send_message", "send_message", "reply_message", "reply_message", "submit_report",
  ])
  expect(detail.posts.flatMap((p) => p.deliveries)).toHaveLength(4)
  await open.press("Enter")
  const extra = review.locator("article").filter({ hasText: "同轮投递" })
  await extra.getByRole("button", { name: /查看答复/ }).click()
  const shared = p.locator(".handoff:focus").getByRole("button", { name: /查看共同回执/ })
  await shared.press("Enter")
  await expect(p.locator(".handoff:focus")).toContainText("本轮一并投递 2 份答复")
  await expect(p.locator(".handoff:focus > .handoff-content > .receipt")).toHaveCount(1)
  for (const width of [1440, 1280, 390, 320]) await fit(p, width)
})

async function requestDecision(p: Page, label: string) {
  const lead = await create<Member>(p, "members", {
    name: label + "负责人", role: "核对样本和判据", runtime: "codex", model: "gpt-6.2-sol",
  })
  const room = await create<Room>(p, "rooms", {
    title: label + "取舍", kind: "project", goal: "比较共同样本", lead_id: lead.id,
    members: [{ member_id: lead.id, revision: lead.revision }],
  })
  await create(p, "rooms/" + room.id + "/posts", {
    id: crypto.randomUUID().replaceAll("-", ""), revision: 1, kind: "brief",
    body: "模拟研究取舍", recipients: [lead.id],
  })
  await p.goto("/#room/" + room.id + "/reports")
  await expect(p.locator(".proposals button")).toHaveCount(2)
  return room
}

test("科研请示支持选择、补充和同一操作号重试，答复不会默认采纳成员建议", async ({ page: p }) => {
  const room = await requestDecision(p, "方案")
  const question = p.locator(".handoff.question")
  const open = question.getByRole("button", { name: /沿用原判据/ })
  await expect(open).toContainText("成员建议")
  for (const width of [1440, 1280, 390, 320]) await fit(p, width)
  await open.press("Enter")
  const dialog = p.getByRole("dialog")
  await expect(dialog.getByRole("radio").first()).toBeFocused()
  await p.keyboard.press("Escape")
  await expect(open).toBeFocused()
  await question.getByRole("button", { name: "另写决定" }).press("Enter")
  const send = dialog.getByRole("button", { name: "答复并继续" })
  await expect(send).toBeDisabled()
  await expect(dialog.getByRole("radio", { name: "另写决定" })).toBeChecked()
  await dialog.getByLabel("你的决定").fill("保留原定判据，不重新训练。")
  await dialog.getByRole("radio", { name: /先报告覆盖范围/ }).check()
  await expect(dialog.getByLabel("补充说明（可选）")).toHaveValue("保留原定判据，不重新训练。")
  for (const width of [1440, 1280, 390, 320]) await fit(p, width)
  const ids: string[] = []
  await p.route("**/api/rooms/" + room.id + "/posts", async (route) => {
    ids.push(route.request().postDataJSON().id)
    if (ids.length === 1) await route.abort()
    else await route.continue()
  })
  await send.press("Enter")
  await expect(dialog.getByRole("radio").first()).toBeDisabled()
  await dialog.getByRole("button", { name: "用原请求重试" }).click()
  expect(ids).toHaveLength(2)
  expect(ids[0]).toBe(ids[1])
  await expect(p.locator(".official .markdown").first()).toContainText("保留原定判据，不重新训练。")
  await expect(p.locator(".proposals .selected")).toContainText("先报告覆盖范围")
  await p.getByRole("button", { name: "查看你的答复" }).click()
  await expect(p.locator(".handoff:focus")).toContainText("先报告覆盖范围")
  const result: Room = await (await p.request.get("/api/rooms/" + room.id, { headers })).json()
  const replies = result.posts.filter((m) => m.kind === "decision")
  expect(replies).toHaveLength(1)
  expect(replies[0].choice).toBe("先报告覆盖范围")
  expect(replies[0].body).toBe("先报告覆盖范围\n保留原定判据，不重新训练。")
})

test("另一窗口已经答复请示时保留未发送的手写决定", async ({ page: p }) => {
  const room = await requestDecision(p, "手写")
  const path = "rooms/" + room.id
  const view: Room = await (await p.request.get("/api/" + path, { headers })).json()
  await p.goto("/#room/" + room.id + "/reports/" + view.posts[1].id)
  await p.getByRole("button", { name: "另写决定" }).click()
  const d = p.getByRole("dialog")
  await d.getByLabel("你的决定").fill("暂缓判断")
  await create(p, path + "/posts", {
    id: crypto.randomUUID().replaceAll("-", ""), revision: 1, kind: "decision",
    body: "改查失访原因", reply_to: view.posts[1].id, recipients: [view.lead_id],
  })
  await expect(d.getByRole("alert")).toContainText("未发送")
  await expect(d.getByLabel("你的决定")).toHaveValue("暂缓判断")
  await expect(d.getByRole("button", { name: "答复并继续" })).toBeDisabled()
  await p.keyboard.press("Escape")
  await expect(p.locator(".reading-head")).toContainText("已答复")
  await expect(p.locator(".proposals .selected")).toHaveCount(0)
  await p.getByRole("button", { name: "查看你的答复" }).click()
  await expect(p.locator(".reading-head")).toContainText("我的决定")
  await expect(p.locator(".handoff-content")).toContainText("改查失访原因")
  await p.getByRole("button", { name: "全部记录" }).click()
  await p.locator(".report-row").filter({ hasText: "正式报告" }).click()
  await expect(p.locator(".official .markdown")).toContainText("改查失访原因")
})

test("文件只读时仍说明研究记录权限，会商仅在有咨询权的自主委托中显示", async ({ page: p }) => {
  const members = []
  const tools = ["record_finding", "convene"]
  for (const name of ["组织讨论", "独自核查", "查看题录"]) {
    const member = await create<Member>(p, "members", {
      name, role: "文献", tools, runtime: "codex", model: "gpt-6.2-sol",
    })
    members.push({ member_id: member.id, revision: member.revision, tools, can_ask: name === "组织讨论" })
  }
  const lead = members[0].member_id
  const chat = await create<Conversation>(p, "chats", { member_id: lead })
  await p.goto("/#chat/" + chat.id)
  await p.getByLabel("工作模式", { exact: true }).selectOption("controlled")
  const access = p.locator(".capabilities")
  await expect(access.locator("summary")).toContainText("文件只读 · 可记研究发现")
  await access.locator("summary").click()
  await expect(access).toContainText("可记录研究发现")
  await expect(access).not.toContainText("发起专题会商")
  const project = await create<Room>(p, "rooms", {
    kind: "project", title: "咨询权限", goal: "比较证据", lead_id: lead, members,
  })
  await p.goto("/#room/" + project.id)
  await p.getByRole("button", { name: "发起委托" }).click()
  const d = p.getByRole("dialog")
  await d.getByLabel("工作模式", { exact: true }).selectOption("controlled")
  const grants = d.locator(".capabilities")
  await grants.locator("summary").click()
  await expect(grants.getByText(/可发起专题会商/)).toBeVisible()
  await expect(d.locator(".scope-person").first()).toBeVisible()
  await expect(d.locator(".scope-person").filter({ hasText: "组织讨论" })).toContainText("可发起会商")
  await expect(d.locator(".scope-person").filter({ hasText: "独自核查" })).not.toContainText("可发起会商")
  await d.getByRole("button", { name: "直接指派" }).click()
  await d.getByLabel("接手人").selectOption(lead)
  if (!await grants.evaluate(el => el.hasAttribute("open"))) await grants.locator("summary").click()
  await expect(grants.getByText(/工具　研究记录/)).toBeVisible()
  await expect(grants).not.toContainText("发起专题会商")
  await expect(d.locator(".scope-person")).toHaveCount(1)
  await expect(d.locator(".scope-person")).not.toContainText("独自核查")
  await expect(d.locator(".capabilities summary")).toContainText("文件只读 · 可记研究发现")
  for (const width of [1440, 1280, 390, 320]) await fit(p, width)
})

test("研究假设、原句证据、独立科学复核和补件提示沿用原报告", async ({ page: p }) => {
  const people = await Promise.all(["报告作者", "外部复核员"].map(name => create<Member>(p, "members", {
    name, role: "测量", runtime: "codex", model: "gpt-6.2-sol", tools: ["search_material"],
  })))
  const original = await upload(p, "两次测量.txt", "🧪 摘录\n相同样本更换了设备和方法。")
  const unrelated = await upload(p, "不应转发.txt", "私人笔记")
  const setup = {
    kind: "project", title: "研究主张回查", members: people.map((m, index) => ({
      member_id: m.id, revision: m.revision, materials: index ? [original, unrelated] : [original],
      tools: ["search_material"], library: [] as string[],
    })),
  }
  const room = await create<Room>(p, "rooms", setup)
  const path = "rooms/" + room.id
  const snapshot = async (): Promise<Room> => (await p.request.get("/api/" + path, { headers })).json()
  await create(p, path + "/posts", {
    id: crypto.randomUUID().replaceAll("-", ""), revision: 1, kind: "assign_task", native_tools: false,
    body: "模拟交回科研判断", recipients: [people[0].id],
  })
  await expect.poll(async () => (await snapshot()).posts.length).toBe(2)
  const first = (await snapshot()).posts[1]
  const link = "/#room/" + room.id + "/reports/" + first.id
  await p.goto(link)
  const entry = p.locator("#post-" + first.id)
  const disclosure = entry.locator("summary").filter({ hasText: "研究假设与主张依据" })
  await expect(disclosure).toContainText("有反例或缺口")
  await expect(disclosure).not.toContainText("有补件")
  await disclosure.click()
  await expect(entry).toContainText("竞争解释　新设备更稳定。")
  await entry.locator("summary").filter({ hasText: "预印本表 1" }).click()
  await expect(entry).toContainText("10.1234/sensors")
  await expect(entry).toContainText("研究对象、比较条件表述不同")
  for (const width of [1440, 390, 320]) await fit(p, width)
  await entry.getByRole("button", { name: /两次测量.txt · 第 2 行/ }).click()
  await expect(p.locator("dialog.preview mark")).toHaveText("相同样本更换了设备和方法。")
  await p.keyboard.press("Escape")
  await entry.getByRole("button", { name: "独立科学复核" }).click()
  const d = p.getByRole("dialog", { name: "独立科学复核" })
  const statement = d.getByLabel("待核查的原句")
  await expect(statement).toHaveValue("新方法或可降低误差。")
  await d.getByLabel("复核人").selectOption(people[1].id)
  await d.getByLabel(/两次测量/).check()
  await statement.fill("原文未给出的另一条假设")
  const send = d.getByRole("button", { name: "确认发送复核" })
  await expect(send).toBeDisabled()
  await statement.fill("新方法或可降低误差。")
  await fit(p, 320)
  expect((await snapshot()).posts).toHaveLength(2)
  await send.click()
  await expect.poll(async () => (await snapshot()).posts.length).toBe(4)
  const after = await snapshot()
  expect(after.posts[2].deliveries[0].materials).toEqual([original])
  await p.goto(link)
  await entry.getByRole("button", { name: "外部复核员 的独立复核 · 部分支持" }).click()
  await expect(p.locator(".official")).toContainText("设备同时变化，无法识别方法增量。")
  await p.locator(".official summary").filter({ hasText: "独立科学复核" }).click()
  await expect(p.locator(".official")).not.toContainText("不应转发")
  await p.getByRole("button", { name: "查看原判断" }).click()
  await expect(entry).toBeVisible()
  const extra = await upload(p, "两次测量.txt", "新版更正了设备描述。")
  setup.members[0].materials.push(extra)
  setup.members[0].library.push(await upload(p, "增补材料.md", "DOI 10.1234/sensors 补充设备读数。"))
  const put = await p.request.put("/api/" + path, { headers, data: { ...setup, revision: 1 } })
  expect(put.ok()).toBeTruthy()
  await p.reload()
  await expect(disclosure).toContainText("有补件，1 项需重查")
  await disclosure.click()
  await expect(entry).toContainText("相关依据有补件，请重新评价这条判断。")
  await fit(p, 320)
  await entry.getByRole("button", { name: "继续这个问题" }).click()
  const preview = p.locator(".handoff-preview")
  await expect(preview).toContainText("需重新评价　新方法或可降低误差。")
  await expect(preview).toContainText("同名新版本")
  await expect(preview.locator("p.warn-text").filter({ hasText: "需重新评价" })).toContainText("两次测量.txt")
  await expect(preview).toContainText("提及同一 DOI")
  await preview.getByRole("button", { name: /增补材料.md/ }).click()
  await expect(p.locator("dialog.preview")).toContainText("补充设备读数。")
  await p.keyboard.press("Escape")
  await expect(preview.getByLabel(/独立科学复核/)).not.toBeChecked()
  await fit(p, 320)
  await p.keyboard.press("Escape")
  expect((await snapshot()).posts).toHaveLength(4)
})
