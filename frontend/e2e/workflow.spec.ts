import { expect, test, type Page } from "@playwright/test"
import type { Member, Room, Workbench } from "../src/api"

const button = (p: Page, name: string) => p.getByRole("button", { name, exact: true }).last()
const click = (p: Page, name: string) => button(p, name).click()
const dialog = (p: Page) => p.locator("dialog[open]").last()
const headers = { "X-Spur-Client": "v2" }
const setup = async (p: Page, tag: string, grants: string[][] = []) => {
  const list: Member[] = []
  for (const [title, runtime, color] of [
    ["统筹", "codex", "jade"],
    ["复核", "agy", "indigo"],
    ["保管", "codex", "sky"],
  ]) {
    const response = await p.request.post("/api/members", {
      headers,
      data: {
        name: tag + title,
        role: title,
        color,
        runtime,
        tools: grants[list.length] || [],
        model: runtime === "codex" ? "gpt-6.3-astra" : "gemini-4-neon",
      },
    })
    expect(response.ok()).toBeTruthy()
    list.push(await response.json())
  }
  return list
}

async function fit(p: Page, width: number) {
  await p.setViewportSize({ width, height: width <= 390 ? 720 : 900 })
  await p.waitForTimeout(100)
  const overflow = await p
    .locator("body,main,.page-scroll,.dialog-body,.transcript,.room,.room-tabs,.task-head,.compose-zone,button")
    .evaluateAll((els) =>
      els
        .filter((e) => e.clientWidth && e.scrollWidth > e.clientWidth + 3)
        .map((e) => [e.className, e.clientWidth, e.scrollWidth])
    )
  expect(overflow).toEqual([])
}
async function createProject(p: Page, tag: string, grants?: string[][]) {
  const members = await setup(p, tag, grants)
  const response = await p.request.post("/api/rooms", {
    headers,
    data: {
      title: tag + "组会",
      goal: "核查批次",
      kind: "project",
      lead_id: members[0].id,
      members: members.map((m, i) => ({ member_id: m.id, revision: m.revision, can_ask: i === 1, tools: m.tools })),
    },
  })
  expect(response.ok()).toBeTruthy()
  const room = await response.json()
  await p.goto("/#room/" + room.id)
  await expect(p.locator(".room .chat-head h1")).toHaveText(tag + "组会")
  return { members, room }
}
async function detail(p: Page, id: string): Promise<Room> {
  return (await p.request.get("/api/rooms/" + id, { headers })).json()
}
async function runTask(p: Page, body: string) {
  await click(p, "发起委托")
  await dialog(p).getByLabel("委托内容").fill(body)
  await dialog(p).getByRole("button", { name: "交给负责人" }).click()
  await expect(p.locator(".task-head")).toBeVisible()
}

test("群公告、点名、引用、按人选材料、升级课题与归档", async ({ page: p }) => {
  const members = await setup(p, "联合")
  await p.goto("/#rooms")
  await fit(p, 320)
  const newGroup = button(p, "新建群聊")
  await newGroup.focus()
  await p.keyboard.press("Enter")
  await p.keyboard.press("Escape")
  await expect(newGroup).toBeFocused()
  await newGroup.click()
  await dialog(p).getByLabel("群聊名称").fill("周三讨论")
  await dialog(p).getByLabel("邀请联合统筹").check()
  await expect(button(p, "创建群聊")).toBeDisabled()
  await dialog(p).getByLabel("邀请联合复核").check()
  await click(p, "联合复核的材料")
  const filename = "规则".repeat(32) + ".txt"
  await dialog(p)
    .locator("input[type=file]")
    .setInputFiles({ name: filename, mimeType: "text/plain", buffer: Buffer.from("Q48") })
  await expect(dialog(p).getByText(/已选 1/)).toBeVisible()
  await fit(p, 320)
  await click(p, "预览 " + filename)
  await expect(dialog(p).locator("pre")).toHaveText("Q48")
  await p.keyboard.press("Escape")
  await expect(button(p, "预览 " + filename)).toBeFocused()
  await click(p, "确认选择")
  await click(p, "创建群聊")
  const box = p.getByLabel("群消息内容")
  await expect(box).toBeVisible()
  const key = p.url().split("/").at(-1)!
  await p.getByLabel("消息类型").selectOption("note")
  await box.fill("周三只看已有资料。")
  // Keep the sidebar refresh pending after the server has accepted the note.
  let release!: () => void
  const pending = new Promise<void>((resolve) => {
    release = resolve
  })
  await p.route(
    "**/api/state",
    async (route) => {
      await pending
      await route.continue()
    },
    { times: 1 }
  )
  await box.press("Enter")
  await expect(p.locator(".group-post")).toHaveCount(1)
  await expect(p.locator(".group-post .answer")).toHaveCount(0)
  try {
    await expect(box).toBeEnabled({ timeout: 2000 })
    await expect(box).toBeFocused({ timeout: 2000 })
    await p.keyboard.press("@")
    await expect(dialog(p)).toContainText("点名成员")
  } finally {
    release()
  }
  await click(p, "点名全员")
  await click(p, "确定（2）")
  await box.fill("两批数据能比较吗？")
  await box.dispatchEvent("keydown", { key: "Enter", bubbles: true, isComposing: true })
  await expect(box).toHaveValue("两批数据能比较吗？")
  await box.press("Enter")
  await expect(p.locator(".answer .markdown")).toHaveCount(2)
  await expect(p.locator(".events summary").last()).toContainText("工具读取 1 份")
  const data = await detail(p, key)
  expect(data.posts[1].recipients).toEqual(members.slice(0, 2).map((m) => m.id))
  expect(data.posts[1].deliveries.map((t) => t.materials.length)).toEqual([0, 1])
  await click(p, "引用追问")
  await expect(box).toBeFocused()
  await expect(button(p, "点名联合统筹")).toHaveAttribute("aria-pressed", "false")
  await box.fill("这条记录有什么不确定性？")
  await box.press("Enter")
  await expect(p.locator(".group-post .quote")).toHaveCount(1)
  await expect(p.locator(".answer .markdown")).toHaveCount(3)
  for (const width of [320, 390, 900, 1280, 1440]) await fit(p, width)
  await box.fill("旧讨论的草稿")
  await click(p, "转为课题")
  await dialog(p).getByLabel("课题目标").fill("审查比较材料")
  await dialog(p).getByLabel("课题负责人").selectOption(members[0].id)
  await click(p, "转为课题")
  await click(p, "确认更改")
  await expect(p.locator(".restart-note")).toBeVisible()
  await expect(box).toHaveValue("")
  await expect(p.locator(".group-post").getByText("引用追问")).toHaveCount(0)
  await click(p, "归档课题")
  await click(p, "确认归档")
  await expect(box).toHaveCount(0)
  await click(p, "返回课题与群聊")
  await click(p, "已归档")
  await p.locator(".room-list").getByText("周三讨论").click()
  await click(p, "从归档恢复")
  await click(p, "确认恢复")
  await expect(box).toBeVisible()
})

test("关闭网页后后台完成委派、咨询、答复、交回与汇报", async ({ page: p, context }) => {
  const { room } = await createProject(p, "接力")
  await fit(p, 390)
  await p.route(
    "**/api/rooms/*/posts",
    async (route) => {
      await route.fetch()
      await route.abort()
    },
    { times: 1 }
  )
  await runTask(p, "请组织一次独立复核。")
  const link = p.url()
  await p.close()
  const again = await context.newPage()
  await expect
    .poll(async () => (await detail(again, room.id)).posts.at(-1)?.kind, { timeout: 20000 })
    .toBe("submit_report")
  const data = await detail(again, room.id)
  expect(data.posts.map((x) => x.kind)).toEqual([
    "brief",
    "assign_task",
    "send_message",
    "reply_message",
    "submit_result",
    "submit_report",
  ])
  await again.goto(link)
  await expect(again.locator(".handoff")).toHaveCount(6)
  await expect(again.locator(".official")).toContainText("先核对 Q48")
  await again.locator(".events summary").first().click()
  await expect(again.locator(".events[open]")).toContainText("查询课题名册")
  for (const width of [320, 390, 1280, 1440]) await fit(again, width)
  await click(again, "返回全部委托")
  await expect(again.locator(".tasks .list-row")).toHaveCount(1)
  await again.locator(".room-tabs button").last().click()
  await expect(again.locator(".report-list .handoff")).toHaveCount(1)
  await click(again, "查看原委托")
  await expect(again).toHaveURL(link)
  await click(again, "后台工作")
  await expect(again.locator(".room-list")).toContainText("接力组会")
  const state: Workbench = await (await again.request.get("/api/state", { headers })).json()
  expect(
    state.chats.some((c) => room.members.find((m: { member_id: string }) => m.member_id === c.member_id))
  ).toBe(false)
})

test("派工失败通知和未交付的报告均能回查，不误报文件已核实", async ({ page: p }) => {
  const { room } = await createProject(p, "缺件", [["request_review"], ["write_output"], ["read_artifact"]])
  await click(p, "发起委托")
  const d = dialog(p)
  await d.getByLabel("委托内容").fill("模拟委派失败")
  await d.locator(".expected summary").click()
  const names = d.getByLabel("交回文件名")
  await names.fill("run.py\nRUN.py")
  await expect(d.getByRole("alert")).toContainText("不能重复")
  await expect(button(p, "交给负责人")).toBeDisabled()
  await names.fill("run.py\ndetail.csv\nsummary.csv")
  await d.getByLabel("需要独立文件复核").check()
  await names.fill("summary.csv\nfigure.png")
  await expect(d.getByRole("alert")).toContainText("figure.png")
  await expect(button(p, "交给负责人")).toBeDisabled()
  await names.fill("run.py\ndetail.csv\nsummary.csv")
  await click(p, "交给负责人")
  await expect(p.locator(".official")).toContainText("暂不能作出判断", { timeout: 18000 })
  const notice = p.locator(".handoff").filter({ has: p.getByText("未交回通知", { exact: true }) })
  await expect(notice).toHaveCount(1)
  await expect(notice.locator(".handoff-head")).toContainText("Spur")
  await expect(p.locator(".task-head")).toContainText("提交有待核对")
  await expect(p.locator(".task-head .success")).toHaveCount(0)
  expect((await detail(p, room.id)).posts.map((post) => post.kind)).toEqual([
    "brief", "assign_task", "delivery_failure", "submit_report",
  ])
  await notice.locator("button.quote").click()
  await expect(p.locator(".handoff:focus")).toContainText("合成成员执行失败")
  await click(p, "查看未交回通知")
  await expect(notice).toBeFocused()
  await p.locator(".room-tabs button").last().click()
  const check = p.locator(".official .delivery-check.incomplete")
  await expect(check).toContainText("仅收到文字")
  await expect(check).toContainText("缺少文件　run.py、detail.csv、summary.csv")
  await expect(check).toContainText("缺少约定的独立复核意见")
  for (const width of [320, 390, 1280, 1440]) await fit(p, width)
  await click(p, "查看原委托")
  await expect(notice).toBeVisible()
  await p.getByRole("button", { name: /^后台工作/ }).click()
  const row = p.locator(".room-list button").filter({ hasText: "缺件组会" })
  await expect(row).toContainText("1 份提交待核对")
  await row.press("Enter")
  await expect(p).toHaveURL(/\/reports$/)
  await expect(check).toContainText("缺少约定的独立复核意见")
})

test("只有作者能读取时，独立复核在发送前拦截", async ({ page: p }) => {
  const { room } = await createProject(p, "自审", [["request_review"], ["write_output", "read_artifact"]])
  await click(p, "发起委托")
  const d = dialog(p)
  await d.getByLabel("委托内容").fill("验证独立性")
  await d.locator(".expected summary").press("Enter")
  const check = d.getByLabel("需要独立文件复核")
  await check.press("Space")
  await expect(d.getByRole("alert")).toContainText("作者和复核人必须是不同的同伴")
  await expect(button(p, "交给负责人")).toBeDisabled()
  await d.locator(".expected summary").click()
  await expect(d.getByRole("alert")).toBeVisible()
  await fit(p, 320)
  expect((await detail(p, room.id)).posts).toHaveLength(0)
  await d.locator(".expected summary").click()
  await check.uncheck()
  await expect(button(p, "交给负责人")).toBeEnabled()
  await p.keyboard.press("Escape")
  await expect(button(p, "发起委托")).toBeFocused()
})

test("同名文件按任务核对，复核通过仍提示复跑差异并定位原任务", async ({ page: p }) => {
  const { room } = await createProject(p, "分批", [["request_review"], ["write_output"], ["read_artifact", "replay_python"]])
  await click(p, "发起委托")
  const d = dialog(p)
  await d.getByLabel("委托内容").fill("同名分批交付")
  await d.locator(".expected summary").click()
  await d.getByLabel("需要独立文件复核").check()
  await d.getByLabel("每次送审新开独立会话").check()
  await click(p, "交给负责人")
  await expect(p.locator(".official")).toBeVisible({ timeout: 20000 })
  const { posts } = await detail(p, room.id)
  expect(posts[0].isolated_review).toBe(true)
  const second = posts.find((post) => post.kind === "assign_task" && post.body === "第二批")!
  await p.locator(".room-tabs button").last().click()
  const report = p.locator(".report-list .official")
  const check = report.locator(".delivery-check.incomplete")
  await expect(check).toContainText("复跑有差异　scores.csv")
  await expect(check).toContainText("缺少文件　scores.csv")
  await expect(report).toContainText("复核通过 · 独立会话")
  for (const width of [320, 390, 1280, 1440]) await fit(p, width)
  await check.getByRole("button", { name: /第二批/ }).press("Enter")
  await expect(p.locator("#post-" + second.id)).toBeFocused()
  await p.goBack()
  await expect(check).toBeVisible()
  await check.getByRole("button", { name: /核对指定的两个文件/ }).click()
  await expect(p.locator(".handoff:focus .review-target")).toContainText("指定复核 2 份 · 独立会话")
})

test("口头答复可以催交，也可只结束子任务并通知负责人", async ({ page: p }) => {
  const { room } = await createProject(p, "催交")
  await runTask(p, "模拟口头答复")
  await click(p, "催交")
  await expect(dialog(p).getByLabel("跟进内容")).toHaveValue(/正式交回/)
  await dialog(p).getByLabel("跟进内容").fill("请正式交回")
  await dialog(p).getByRole("button", { name: "发送催交" }).click()
  await expect(p.locator(".official")).toBeVisible()
  await expect(p.locator(".handoff")).toContainText(["现正式交回"])
  await runTask(p, "模拟口头答复")
  const close = button(p, "结束等待")
  await expect(close).toBeVisible()
  for (const width of [320, 390, 1280, 1440]) await fit(p, width)
  await close.press("Enter")
  await expect(dialog(p)).toContainText("后台会唤起催交统筹")
  await p.keyboard.press("Escape")
  await expect(close).toBeFocused()
  await close.click()
  await dialog(p).getByLabel("给催交统筹的要求").fill("说明限制后提交")
  await p.route("**/api/rooms/*/posts/*/stop", (route) =>
    route.fulfill({ status: 409, json: { message: "合成操作失败" } }), { times: 1 })
  await click(p, "结束等待并通知")
  await expect(dialog(p).getByRole("alert")).toContainText("合成操作失败")
  await expect(dialog(p).getByLabel("给催交统筹的要求")).toHaveValue("说明限制后提交")
  await click(p, "结束等待并通知")
  await expect(p.locator(".official")).toContainText("暂不能作出判断")
  await expect(p.locator(".task-scroll")).toContainText("已结束等待，未正式交回")
  await expect(close).toHaveCount(0)
  const { posts } = await detail(p, room.id)
  expect(posts.filter((x) => x.kind === "delivery_failure")).toHaveLength(1)
  expect(posts.find((x) => x.kind === "delivery_failure")?.body).toContain("说明限制后提交")
  expect(posts.some((x) => x.stopped_at)).toBe(false)
})

test("请示、研究者决定、暂停、结束与收回权限", async ({ page: p }) => {
  const { room } = await createProject(p, "权限")
  await runTask(p, "模拟请示")
  await expect(p.locator(".question")).toBeVisible()
  await p.locator(".room-tabs button").last().click()
  await click(p, "答复并继续")
  await dialog(p).getByLabel("你的决定").fill("仅汇报缺口")
  await dialog(p).getByRole("button", { name: "答复并继续" }).click()
  await expect(p.locator(".official")).toBeVisible()
  await runTask(p, "慢速，等待暂停")
  await expect(p.locator(".receipt").getByText("工作中").first()).toBeVisible()
  await click(p, "暂停工作")
  await click(p, "确认暂停")
  await expect(p.locator(".state-line")).toContainText("工作已暂停")
  await expect(button(p, "发起委托")).toHaveCount(0)
  await click(p, "恢复工作")
  await click(p, "确认恢复")
  await click(p, "结束委托")
  await click(p, "确认结束")
  await expect(p.locator(".task-head")).toContainText("已停止")
  await fit(p, 320)
  await click(p, "课题资料")
  await click(p, "调整分工")
  await dialog(p).getByLabel("邀请权限保管").uncheck()
  await click(p, "保存设置")
  await click(p, "确认更改")
  await expect(dialog(p)).toContainText("参与成员 2")
  await p.keyboard.press("Escape")
  const updated = await detail(p, room.id)
  expect(updated.members).toHaveLength(2)
  expect(updated.versions).toHaveLength(4)
  expect(updated.epoch).toBe(2)
})

test("从成员答复只带入这一条引用，独立指派后回到原答", async ({ page: p }) => {
  const { room, members } = await createProject(p, "引用")
  const box = p.getByLabel("群消息内容")
  await click(p, "点名引用复核")
  await box.fill("这一轮不需要委派。")
  await box.press("Enter")
  const response = p.locator(".group-post .answer").last()
  await expect(response.locator(".markdown")).toContainText("题号清单")
  await response.getByRole("button", { name: "转为委托" }).click()
  await expect(dialog(p).locator(".source-text")).toContainText("只带入这条引用 · 引用复核")
  await dialog(p).locator(".scope-list summary").click()
  await expect(dialog(p).locator(".scope-list")).toContainText("引用保管")
  await expect(dialog(p).locator(".scope-list")).toContainText("可咨询同伴")
  await fit(p, 320)
  await dialog(p).getByRole("button", { name: "直接指派" }).click()
  await dialog(p).getByLabel("接手人").selectOption(members[2].id)
  await dialog(p).getByLabel("委托内容").fill("请复核这一份意见。")
  await click(p, "指派任务")
  await expect(p.locator(".task-head")).toContainText("已交回")
  const state = await detail(p, room.id)
  expect(state.posts.map((x) => x.kind)).toEqual(["message", "assign_task", "submit_result"])
  const source = state.posts[0].deliveries[0].id
  expect(state.posts[1].quote_turn).toBe(source)
  expect(state.posts[1].recipients).toEqual([members[2].id])
  expect(state.posts[2].deliveries).toHaveLength(0)
  await p.locator(".handoff-content .quote").first().click()
  await expect(p.locator("#answer-" + source)).toBeFocused()
  await p.goBack()
  await expect(p.locator(".task-head")).toContainText("已交回")
  await click(p, "查看结果")
  await expect(p.locator(".official")).toBeFocused()
  await fit(p, 320)
})

test("在另一个页面改了负责人，原页面不能继续提交旧委托或确认暂停", async ({ page: p }) => {
  const { members, room } = await createProject(p, "变更")
  const other = await p.context().newPage()
  await other.goto(p.url())
  const replace = async (member: Member) => {
    await other.bringToFront()
    await click(other, "管理课题")
    await dialog(other).getByLabel("课题负责人").selectOption(member.id)
    await click(other, "保存设置")
    await click(other, "确认更改")
    await expect(other.locator(".room-summary")).toContainText(member.name)
    await p.bringToFront()
  }
  await click(p, "发起委托")
  await dialog(p).getByLabel("委托内容").fill("这条不能发给后任。")
  await replace(members[1])
  await expect(dialog(p)).toContainText("课题安排已变化", { timeout: 10000 })
  await expect(button(p, "交给负责人")).toBeDisabled()
  await p.keyboard.press("Escape")
  await click(p, "暂停工作")
  await replace(members[2])
  await expect(p.locator(".room-summary")).toContainText("变更保管", { timeout: 10000 })
  await click(p, "确认暂停")
  await expect(dialog(p)).toContainText("设置或材料授权已更改")
  const data = await detail(p, room.id)
  expect(data.stage).toBe("active")
  expect(data.posts).toHaveLength(0)
})

test("群聊的回执不明会暂停同一成员的队列，核对前不会自动重发", async ({ page: p }) => {
  const { room } = await createProject(p, "断线")
  await click(p, "点名断线复核")
  const box = p.getByLabel("群消息内容")
  await box.fill("模拟回执丢失")
  await box.press("Enter")
  await expect(p.locator(".answer .warning.note")).toContainText("不会自动重发")
  await box.fill("未发出的后续内容")
  await box.press("Enter")
  await expect(p.locator(".answer").last()).toContainText("取消排队")
  await click(p, "结束跟进")
  await click(p, "结束并隔离旧会话")
  // Status can refresh before the modal closes. The composer is inert until then.
  await expect(p.locator("dialog[open]")).toHaveCount(0)
  await expect(p.locator(".answer").last()).toContainText("已中断")
  await box.fill("新的询问")
  await expect(box).toHaveValue("新的询问")
  await box.press("Enter")
  await expect(p.locator(".group-post")).toHaveCount(3)
  await expect(p.locator(".answer .markdown")).toHaveCount(1)
  const rows = (await detail(p, room.id)).posts.map((x) => x.deliveries[0])
  expect(rows.map((r) => r.status)).toEqual(["closed", "cancelled", "done"])
  expect(rows[1].sent_at).toBeNull()
  expect(rows[2].session_id).not.toBe(rows[0].session_id)
})

test("建群表单里连续创建两位成员后仍保留标题、分工与选择", async ({ page: p }) => {
  await p.goto("/#rooms")
  await fit(p, 320)
  await click(p, "新建群聊")
  await dialog(p).getByLabel("群聊名称").fill("筹备小组")
  await dialog(p).getByLabel("讨论主题").fill("只共享经确认的合成摘要")
  for (const name of ["筹备甲", "筹备乙"]) {
    await dialog(p).getByRole("button", { name: "创建成员", exact: true }).click()
    await dialog(p).getByLabel("名字").fill(name)
    await dialog(p).getByLabel("职责").fill("检查摘要")
    await dialog(p).getByRole("button", { name: "创建成员", exact: true }).click()
    await expect(dialog(p).getByLabel("群聊名称")).toHaveValue("筹备小组")
    await expect(dialog(p).getByLabel("邀请" + name)).toBeChecked()
    await dialog(p)
      .getByLabel(name + "的分工")
      .fill("复核 " + name)
  }
  await expect(dialog(p).getByLabel("筹备甲的分工")).toHaveValue("复核 筹备甲")
  await expect(dialog(p).getByLabel("讨论主题")).toHaveValue("只共享经确认的合成摘要")
  await fit(p, 320)
  await click(p, "创建群聊")
  await expect(p.locator(".room .chat-head h1")).toHaveText("筹备小组")
  const room = await detail(p, p.url().split("/").at(-1)!)
  expect(room.members.map((m) => m.name)).toEqual(["筹备甲", "筹备乙"])
  expect(room.posts).toHaveLength(0)
})

test("接续在旧授权代次也可用，先核对来源与收件人，回执丢失不重复委托", async ({ page: p }) => {
  const { room, members } = await createProject(p, "接续")
  await click(p, "发起委托")
  await click(p, "直接指派")
  await dialog(p).getByLabel("接手人").selectOption(members[0].id)
  await dialog(p).getByLabel("委托内容").fill("按 K-17 核算")
  await dialog(p).getByLabel("保存研究目标与判据").check()
  await dialog(p).getByLabel("判断标准").fill("0.41")
  await click(p, "指派任务")
  await expect(p.locator(".official")).toContainText("缺少 Q48")
  const file = await p.request.post("/api/materials", {
    headers: { ...headers, "X-Spur-Filename": "registry.csv" }, data: Buffer.from("old,new\nU048,Z719\n"),
  })
  const id = (await file.json()).id
  const changed = await p.request.put("/api/rooms/" + room.id, {
    headers, data: {
      revision: 1, title: room.title, goal: room.goal, kind: room.kind, lead_id: members[0].id,
      members: members.map((m, i) => ({
        member_id: m.id, revision: m.revision, can_ask: i === 1, materials: i === 0 ? [id] : [],
      })),
    },
  })
  expect(changed.ok()).toBeTruthy()
  await p.goto("/#room/" + room.id + "/reports")
  await p.reload()
  await fit(p, 390)
  const open = button(p, "继续这个问题")
  await open.focus()
  await p.keyboard.press("Enter")
  const d = dialog(p)
  await expect(d.locator(".goal-preview")).toContainText("0.41")
  await expect(d.getByLabel("带入上次结论和交付缺口")).toBeChecked()
  await d.getByText("标注要核对的原件", { exact: false }).click()
  await d.getByLabel(/新增.*registry.csv/).check()
  await d.getByLabel("接手人").selectOption(members[1].id)
  await expect(d).toContainText("接收人已更换")
  await expect(d.locator(".handoff-preview")).not.toContainText("0.41")
  await expect(d.locator(".handoff-preview")).not.toContainText("registry.csv")
  await expect(d.getByLabel("研究问题", { exact: true })).toHaveValue("")
  await d.getByLabel("这次要补查什么").fill("核对补表")
  await expect(d.getByRole("button", { name: "指派任务" })).toBeDisabled()
  await p.keyboard.press("Escape")
  await expect(open).toBeFocused()
  await open.click()
  await expect(d).toContainText("1 份材料")
  await d.locator(".capabilities summary").click()
  await expect(d.locator(".capabilities")).toContainText("直接指派关闭派工")
  await d.getByText("标注要核对的原件", { exact: false }).click()
  await expect(d.getByLabel(/新增.*registry.csv/)).not.toBeChecked()
  await d.getByLabel(/新增.*registry.csv/).check()
  await d.getByLabel("这次要补查什么").fill("再次核对")
  for (const w of [320,390,1280,1440]) await fit(p, w)
  await p.route("**/api/rooms/" + room.id + "/posts", async (route) => {
    const response = await route.fetch()
    expect(response.ok()).toBeTruthy()
    await route.abort()
  }, { times: 1 })
  await click(p, "指派任务")
  await expect(p.locator(".task-head")).toContainText("再次核对")
  await expect(p.locator(".official")).toBeVisible()
  const info = await detail(p, room.id)
  expect(info.posts.filter((s) => s.id === s.root_id)).toHaveLength(2)
  expect(info.posts[2].research_goal?.versions[0].criteria).toBe("0.41")
  expect(info.posts[2].research_goal?.selection.material_refs).toEqual([id])
  expect(info.posts[2].deliveries[0].session_id).not.toBe(info.posts[0].deliveries[0].session_id)
  await p.locator(".events > summary").first().click()
  await p.locator(".attempt button").first().click()
  await expect(p.locator(".attempt").first()).toContainText("目标第 2 版")
  await expect(p.locator(".attempt").first()).toContainText("推理强度 high")
  await expect(p.locator(".attempt").first()).toContainText("引用版本　" + id)
  await p.locator(".goal-history summary").first().click()
  const marked = p.getByRole("button", { name: /标注原件.*registry.csv/ }).first()
  await marked.click()
  await expect(dialog(p)).toContainText("U048,Z719")
  await p.keyboard.press("Escape")
  await expect(marked).toBeFocused()
  await fit(p, 320)
  await click(p, "返回来源报告")
  await expect(p.locator(".task-head")).toContainText("K-17")
  await expect(button(p, "查看后续委托")).toBeVisible()
  await click(p, "查看后续委托")
  await expect(p.locator(".task-head")).toContainText("再次核对")
})

test("修订仅对指定工作生效，预览失败可恢复", async ({ page: p }) => {
  const { room, members } = await createProject(p, "口径")
  await click(p, "发起委托")
  await click(p, "直接指派")
  await dialog(p).getByLabel("接手人").selectOption(members[0].id)
  await dialog(p).getByLabel("委托内容").fill("模拟请示")
  await click(p, "指派任务")
  await expect(button(p, "答复并继续")).toBeVisible()
  await click(p, "修订目标")
  const d=dialog(p)
  await expect(d.getByRole("textbox", { name: "研究问题", exact: true })).toHaveValue("模拟请示")
  await d.getByLabel("判断标准").fill("改为按站等权")
  await d.getByLabel("修订原因").fill("记录不独立")
  await fit(p, 320)
  await click(p, "修订并通知")
  await expect(p.getByText("目标修订 · 第 2 版", { exact: true })).toBeVisible()
  const result=await detail(p,room.id)
  expect(result.posts[0].research_goal?.versions.at(-1)?.criteria).toBe("改为按站等权")
  await click(p, "答复并继续")
  await d.getByLabel("你的决定").fill("仅回答缺口")
  await click(p, "答复并继续")
  await expect(p.locator(".official")).toBeVisible()
  await p.route("**/continuation?*", r => r.fulfill({ status: 409, json: { message: "预览暂不可用" } }), { times: 1 })
  await click(p, "继续这个问题")
  await expect(d.getByRole("alert")).toContainText("预览暂不可用")
  await click(p, "重新核对")
  await expect(d.locator(".goal-preview")).toContainText("改为按站等权")
})
