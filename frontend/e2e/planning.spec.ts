import { expect, test, type Locator, type Page } from "@playwright/test"
import { answerLead } from "../src/answerLead"
import type { Room, Workbench } from "../src/api"

const headers = { "X-Spur-Client": "v2" }
const b = (p: Page | Locator, name: string) => p.getByRole("button", { name, exact: true })
const dialog = (p: Page, name: string) => p.getByRole("dialog", { name, exact: true })
const sizes = [320, 375, 390, 480, 600, 620, 820, 900, 1024, 1280, 1440, 1920]
const api = async (p: Page, path: string) => (await p.request.get("/api/" + path, { headers })).json()
async function project(p: Page) {
  const info = await api(p, "design-example")
  if (info.room_id) return info.room_id
  const res = await p.request.post("/api/design-example", { headers, data: { version: info.version } })
  expect(res.ok()).toBeTruthy()
  return (await res.json()).room_id
}
async function fit(p: Page) {
  for (const width of sizes) {
    await p.setViewportSize({ width, height: 810 })
    await expect.poll(() => p.evaluate(() => {
      const all = document.querySelectorAll<HTMLElement>("main, .room-tabs, .plan-scroll, .plan-sheet, .dialog-body, .actions, .plan-item")
      return [...all].filter(el => el.clientWidth && el.scrollWidth > el.clientWidth + 1).map(el => el.className)
    }), { message: "No horizontal overflow at " + width }).toEqual([])
    const title = p.locator(".overview .room-name h1")
    if (await title.count()) {
      expect(await title.evaluate(el => el.clientWidth > 150 && el.scrollHeight <= el.clientHeight + 1),
        "Example title remains readable at " + width).toBe(true)
    }
  }
}

test("课题列表直接进入已有课题，按成员筛选任务，查看记忆不唤醒成员", async ({ page: p }) => {
  const id = await project(p)
  await p.goto("/#rooms")
  await expect(p.locator(".rooms")).not.toContainText("从示例开始")
  await p.locator(".room-list button").filter({ hasText: "多组学衰老时钟与疾病风险" }).press("Enter")
  await expect(p.getByRole("heading", { name: "课题任务" })).toBeVisible()
  await expect(p.locator(".plan-item:not(.concluded)")).toHaveCount(3)
  await expect(p.locator(".person-on-plan")).toHaveCount(3)
  await fit(p)
  await expect(p.locator(".plan-sheet")).not.toContainText(/研究进度|已解决|方向探索|文献调研|数据资源调查|研究方案设计/)
  await expect(p.locator(".phase-index")).toHaveCount(0)
  await b(p, "筛选 Zoe 的任务").click()
  await expect(p.locator(".plan-item")).toHaveCount(1)
  await b(p, "筛选 Zoe 的任务").click()
  await b(p, "研究记忆").press("Enter")
  await expect(p.locator(".memory-row")).toHaveCount(2)
  await p.getByLabel("搜索记忆原文").fill("未收录的词")
  await expect(p.locator(".memory-list")).toContainText("没有匹配")
  await p.getByLabel("搜索记忆原文").fill("P3")
  await expect(p.locator(".memory-row")).toHaveCount(1)
  // The native search input consumes the first Escape to clear its value.
  await p.keyboard.press("Escape")
  await expect(p.getByLabel("搜索记忆原文")).toHaveValue("")
  await expect(p.locator(".memory-row")).toHaveCount(2)
  await p.keyboard.press("Escape")
  await expect(b(p, "研究记忆")).toBeFocused()
  const room: Room = await api(p, "rooms/" + id)
  expect(room.posts).toEqual([])
  expect((await api(p, "state")).chats).toEqual([])
})

test("委托使用课题中保存的草稿，打开和取消都保留原文", async ({ page: p }) => {
  const id = await project(p)
  const original: Room = await api(p, "rooms/" + id)
  const room = structuredClone(original)
  const title = "设计同一批人使用一种和两种时钟的对照方案"
  const q = room.questions.find(item => item.title === title)!
  q.prompt = "请先核对同一访视日的测量覆盖。"
  await p.route("**/api/rooms/" + id, route => route.fulfill({ json: room }))
  await p.goto("/#room/" + id)
  await b(p, "委托给 Miles · " + title).click()
  const form = dialog(p, "发起委托")
  await expect(form.getByLabel("委托内容")).toHaveValue(q.prompt)
  await b(form, "只提研究问题").click()
  await expect(dialog(p, "自主研究").getByLabel("研究问题", { exact: true })).toHaveValue(title)
  await p.keyboard.press("Escape")
  await b(p, "查看分工 · " + title).click()
  await expect(p.getByLabel("任务说明")).toHaveValue(q.prompt)
  await p.keyboard.press("Escape")
  const saved: Room = await api(p, "rooms/" + id)
  expect(saved.questions).toEqual(original.questions)
  expect(saved.posts).toEqual(original.posts)
})

test("课题任务的失败恢复、重开和版本回查", async ({ page: p }) => {
  const id = await project(p)
  await p.goto("/#room/" + id)
  await b(p, "新建任务").press("Enter")
  const edit = p.locator("dialog.question-editor")
  const title = "如何处理版本不一致的先例？"
  await edit.getByLabel("任务名称", { exact: true }).fill(title)
  await expect(edit.getByLabel("阶段")).toHaveCount(0)
  await edit.getByLabel("接手人").selectOption({ index: 1 })
  await edit.getByLabel("任务说明").fill("先核对两项研究的来源。")
  await fit(p)
  await p.route("**/api/rooms/*/questions", r => r.fulfill({ status: 503, json: { message: "保存失败" } }), { times: 1 })
  await b(edit, "保存任务").click()
  await expect(edit.getByRole("alert")).toHaveText(/保存失败/)
  await expect(edit.getByLabel("任务名称", { exact: true })).toHaveValue(title)
  await b(edit, "保存任务").click()
  const selected = p.locator(".question-name").filter({ hasText: title })
  await b(p, "查看分工 · " + title).click()
  await edit.getByLabel("完成情况").fill("以核实过的修订版为准。")
  await b(edit, "标记完成").click()
  await expect(selected).toContainText("以核实过")
  await b(p, "查看完成情况 · " + title).click()
  await b(edit, "重新打开任务").click()
  await b(edit, "确认重开").click()
  await expect(selected).not.toContainText("以核实过")
  await b(p, "查看分工 · " + title).click()
  await edit.locator("summary").filter({ hasText: "修改记录" }).click()
  await expect(edit.locator(".record-history")).toContainText("以核实过")
  await p.keyboard.press("Escape")
  await expect(b(p, "查看分工 · " + title)).toBeFocused()
})

test("列表和后台工作保留完整课题和成员信息，窄屏导航可返回", async ({ page: p }) => {
  const id = await project(p)
  const room: Room = await api(p, "rooms/" + id)
  for (const [page, title] of [["rooms", "课题与群聊"], ["work", "后台工作"], ["materials", "材料库"],
    ["members", "我的成员"], ["resources", "技能与工具"]]) {
    await p.goto("/#" + page)
    await expect(p.locator(".page")).toBeVisible()
    for (const width of [320, 390, 900, 901, 1280, 1440]) {
      await p.setViewportSize({ width, height: 810 })
      await expect(p.getByRole("heading", { name: title, level: 1, exact: true })).toHaveCount(1)
      await expect.poll(() => p.locator(".page").evaluate(el => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(1)
      if (page !== "work" && page !== "rooms") continue
      const row = p.locator(".room-list button").filter({ hasText: room.title })
      await expect(row).toContainText("位成员")
      await expect(row).not.toContainText("已解决")
      for (const locator of [row.locator("strong"), row.locator(".hint")]) {
        await expect.poll(() => locator.evaluate(el => el.scrollWidth <= el.clientWidth + 1 &&
          el.scrollHeight <= el.clientHeight + 1)).toBe(true)
      }
    }
  }
  await p.setViewportSize({ width: 320, height: 720 })
  await b(p, "打开导航").press("Enter")
  await p.locator("dialog").getByLabel("会话类型").selectOption("attention")
  await expect(p.locator("dialog .conversation-row")).toContainText(room.title)
  await expect(p.locator("dialog .rail-alert")).toHaveCount(0)
  await b(p.locator("dialog"), "课题与群聊").press("Enter")
  await p.locator(".room-list button").filter({ hasText: room.title }).press("Enter")
  await expect(p.locator(".plan-item")).toHaveCount(room.questions.length)
})

test("选用记忆、版本核对和交回后记入任务，对应到原始回执", async ({ page: p }) => {
  const id = await project(p)
  await p.goto("/#members")
  await b(p, "团队约定").click()
  await b(p, "添加团队约定").click()
  await p.getByLabel("记忆内容").fill("列出核查日期")
  await b(p, "保存记忆").click()
  await expect(p.locator(".memory-row")).toContainText("列出核查日期")
  await p.keyboard.press("Escape")
  await p.goto("/#room/" + id)
  const start = p.getByRole("button", { name: /^委托给 Nora/ })
  await start.press("Enter")
  const d = dialog(p, "发起委托")
  await expect(d.getByLabel("委托内容")).toHaveValue(/先例题录/)
  await b(d, "选择记忆").click()
  const choose = dialog(p, "选择记忆")
  await expect(choose.locator(".memory-row")).toHaveCount(3)
  await choose.getByRole("checkbox", { name: /调研线索/ }).check()
  await choose.getByRole("checkbox", { name: "列出核查日期" }).check()
  await b(choose, "确认选择").click()
  await expect(d.locator(".memory-selected")).toHaveCount(2)
  await fit(p)
  await b(d, "指派任务").click()
  await expect(p.locator(".official")).toBeVisible({ timeout: 15000 })
  const room: Room = await api(p, "rooms/" + id)
  const root = room.posts.find(r => r.kind === "assign_task" && r.root_id === r.id)!
  expect(root.project_question?.id).toEqual(room.questions[1].id)
  expect(root.memories).toHaveLength(2)
  expect(root.deliveries[0].attempts?.[0].scope.memories).toHaveLength(2)
  await p.locator("summary").filter({ hasText: "委托选用的记忆" }).click()
  await expect(p.locator(".record-history")).toContainText("已发出")
  await b(p, "记下要点").click()
  await expect(p.getByRole("combobox", { name: /哪些委托/ })).toHaveValue("task")
  await expect(p.getByLabel("记忆内容")).toHaveValue("")
  await p.getByLabel("记忆内容").fill("已交回，仍需补件")
  await b(p, "保存记忆").click()
  await b(p, "委托记忆").click()
  await expect(p.locator(".memory-row")).toHaveCount(1)
  await expect(p.locator(".memory-row")).toContainText("已交回")
  await b(p, "查看出处").click()
  await expect(p.locator(".official")).toBeFocused()
  await b(p, "委托记忆").click()
  await b(p, "查看出处").click()
  await expect(p.locator(".official")).toBeFocused()
  for (const [scope, text] of [["question", "只在原问题补件"], ["project", "合并方案前复查先例"]]) {
    await b(p, "记下要点").click()
    await p.getByRole("combobox", { name: /哪些委托/ }).selectOption(scope)
    await p.getByLabel("记忆内容").fill(text)
    await b(p, "保存记忆").click()
    await expect(dialog(p, "记下要点")).toHaveCount(0)
  }
  await b(p, "概览").click()
  await expect(p.locator(".question-name").filter({ hasText: "核查已有研究中的时钟对照和反例" })).toContainText("待确认")
  await b(p, "委托给 Miles · 设计同一批人使用一种和两种时钟的对照方案").click()
  await b(d, "选择记忆").click()
  await expect(choose).toContainText("合并方案前复查先例")
  await expect(choose).not.toContainText("只在原问题补件")
  await expect(choose).not.toContainText("已交回，仍需补件")
  await p.keyboard.press("Escape")
  await p.keyboard.press("Escape")
  await expect(p.locator("dialog")).toHaveCount(0)
  await b(p, "研究记忆").click()
  await b(p.locator(".memory-row").filter({ hasText: "列出核查日期" }), "编辑").click()
  await p.getByLabel("记忆内容").fill("列出核查日期及各数据库的检索式")
  await b(p, "保存记忆").click()
  await expect(dialog(p, "编辑团队约定")).toHaveCount(0)
  await expect(p.locator(".memory-row").filter({ hasText: "各数据库" })).toHaveCount(1)
  await p.keyboard.press("Escape")
  await expect(dialog(p, "研究记忆")).toHaveCount(0)
  const affected = p.locator(".plan-item").filter({ hasText: "所用记忆有变化" })
  await expect(affected).toHaveCount(1)
  await expect(affected).toContainText("核查已有研究中的时钟对照和反例")
  await affected.locator(".plan-next").click()
  const report = p.locator(".official")
  await report.locator("summary").filter({ hasText: "所用记忆有变化" }).click()
  await expect(report.getByText("列出核查日期", { exact: true })).toBeVisible()
  await report.locator("summary").filter({ hasText: "查看新版" }).click()
  await expect(report.getByText("列出核查日期及各数据库的检索式", { exact: true })).toBeVisible()
  expect((await api(p, "rooms/" + id)).posts.length).toBe(room.posts.length)
})

test("结论保留完整判断、限制和对照定义，不引用表格、引文或代码中的判断", () => {
  const legacy = "# 哪个方案更好？\n\n先比较两个方案。甲只取最新值，乙再看变化。**目前无法判断乙更好。仍需等额比较。**\n\n## 依据\n\n数据不足。"
  expect(answerLead(legacy)).toEqual({ text: "目前无法判断乙更好。仍需等额比较。", context: "甲只取最新值，乙再看变化。", explicit: true })
  const evidence = "> 结论：引文\n\n~~~\n结论：代码\n~~~\n\n| 结论 | 人数 |\n| --- | --- |\n| 错误 | 3 |"
  expect(answerLead(evidence).text).toBe("")
  expect(answerLead("背景\n\n" + evidence + "\n\n## 结论\n\n不宜合并。仍有缺失。\n\n## 方法\n\n核对原件。").text)
    .toBe("不宜合并。仍有缺失。")
  expect(answerLead("仅有 **3 例**，不足以下结论。").text).toBe("仅有 3 例，不足以下结论。")
  expect(answerLead("**结论：** 暂不采用。需独立验证。").text).toBe("暂不采用。需独立验证。")
  expect(answerLead("## 讨论结论\n\n- 暂缓合并。\n- 补齐三行后重查。").text).toBe("暂缓合并。\n补齐三行后重查。")
  expect(answerLead("已核对目录。\n\n## 三、结论与建议\n\n单表可用。\n\n但合并仍需核对编号。\n\n## 依据\n\n记录在附件里。"))
    .toEqual({ text: "单表可用。\n但合并仍需核对编号。", explicit: true })
  expect(answerLead("- **结论**：暂缓合并。\n- **限制**：两个时间窗不同。\n- 依据：见附件。").text)
    .toBe("暂缓合并。\n限制：两个时间窗不同。")
  expect(answerLead("## 结论\n\n|样本|结论|\n|---|---|\n|一|甲|\n\n下面逐项记录核查过程。").explicit).toBe(false)
  expect(answerLead("导出文件已收到。\n\n## 记录\n\n正在逐条核对。"))
    .toEqual({ text: "导出文件已收到。", explicit: false })
})

test("任务输入区在窄屏并排显示回复人和模型，只有一个可用值时不提供空选择", async ({ page: p }) => {
  const room: Room = await api(p, "rooms/" + await project(p))
  const task = room.questions.find(q => q.owner_id && !q.resolution)!
  const person = room.members.find(m => m.member_id === task.owner_id)!
  await p.setViewportSize({ width: 320, height: 720 })
  await p.goto("/#room/" + room.id + "/plan/" + task.id)
  const model = p.getByLabel(person.name + " 的对话模型")
  const recipient = p.getByRole("group", { name: "接收成员" })
  await expect(model).toBeVisible()
  await expect(recipient).toContainText(person.name)
  const box = (await recipient.boundingBox())!
  expect((await model.boundingBox())!.y).toBeLessThan(box.y + box.height)
  await p.route("**/api/state", async route => {
    const response = await route.fetch()
    const state: Workbench = await response.json()
    for (const runtime of Object.values(state.runtimes)) runtime.models = []
    state.runtimes[person.runtime].models = [{
      id: person.model, name: person.model, default: true, effort: "high", efforts: ["high"],
    }]
    await route.fulfill({ response, json: state })
  })
  await p.reload()
  await expect(p.locator(".turn-picker")).toContainText(person.model)
  await expect(model).toHaveCount(0)
  await expect(p.getByLabel(person.name + " 的推理强度")).toHaveCount(0)
  await expect(p.getByLabel("工作模式")).toBeVisible()
})

test("同一课题里的任意任务可分开讨论、发起委托、引用交回并独立完成", async ({ page: p }) => {
  const sample: Room = await api(p, "rooms/" + await project(p))
  const create = async (path: string, data: unknown) => {
    const response = await p.request.post("/api/" + path, { headers, data })
    expect(response.ok()).toBeTruthy()
    return response.json()
  }
  const { id } = await create("rooms", {
    title: "城市热暴露与公共空间使用行为的长期跟踪研究", kind: "project",
    goal: "评估不同街区的实际热暴露，给出公共空间改造建议。",
    members: sample.members.slice(0, 2).map(({ member_id, revision }) => ({ member_id, revision })),
  })
  const read = async (): Promise<Room> => api(p, "rooms/" + id)
  const first = "解释两次导出之间的记录差异"
  const other = "给合作方整理可复核的说明"
  await p.goto("/#room/" + id)
  for (const title of [first, other]) {
    await b(p, "新建任务").click()
    const edit = dialog(p, "新建任务")
    await edit.getByLabel("任务名称").fill(title)
    await edit.getByLabel("接手人").selectOption({ index: 1 })
    await edit.getByLabel("任务说明").fill("核对原始清单后再交回。")
    if (title === other) await edit.getByLabel("受阻原因").fill("待补授权范围")
    await b(edit, "保存任务").click()
    await expect(edit).toHaveCount(0)
  }
  await expect(p.locator(".plan-item")).toHaveCount(2)
  const row = (title: string) => p.locator(".question-name").filter({ hasText: title })
  await expect(row(other)).toContainText("受阻")
  await expect(row(other)).not.toContainText("待补授权范围")
  await row(first).press("Enter")
  const input = p.getByLabel("任务讨论内容")
  const more = b(p, "更多任务操作")
  await expect(p.getByLabel("切换讨论")).toHaveCount(0)
  await input.fill("留在原讨论的草稿")
  await more.press("Enter")
  await p.keyboard.press("Tab")
  await p.keyboard.press("Escape")
  await expect(more).toBeFocused()
  await more.click()
  await b(p, "另开讨论").click()
  await p.getByLabel("讨论名称").fill("第一批文件的导出时间")
  await b(p, "创建讨论").press("Enter")
  await expect(input).toHaveValue("")
  expect((await read()).posts).toHaveLength(0)
  await input.fill("先确认第一批。")
  await b(p, "点名成员").click()
  await b(p, "点名全员").click()
  await b(p, "确定（2）").click()
  await b(p, "发送任务讨论").click()
  await expect(p.locator(".group-post")).toHaveCount(1)
  await expect.poll(async () => (await read()).posts[0].deliveries.map(t => t.status)).toEqual(["done", "done"])
  await b(p, "收起讨论").click()
  await expect(p.locator(".task-opinion")).toHaveCount(2)
  await expect(p.locator(".task-outcome")).toContainText("先确认第一批。")
  await b(p, "查看讨论记录").press("Enter")
  await expect(p.locator(".group-post .answer")).toHaveCount(2)
  await p.getByLabel("切换讨论").selectOption({ label: "任务讨论" })
  await expect(input).toHaveValue("留在原讨论的草稿")
  await expect(p.locator(".group-post")).toHaveCount(0)
  await b(p, "发起委托").click()
  await b(dialog(p, "发起委托"), "指派任务").click()
  await expect(p.locator(".official")).toBeVisible()
  await b(p, "概览").click()
  await expect(row(first)).toContainText("待确认")
  await row(other).click()
  await expect(input).toHaveValue("")
  const blocker = b(p, "受阻原因")
  await expect(blocker).toHaveText("受阻")
  await expect(p.locator(".project-task")).not.toContainText("待补授权范围")
  await expect(p.getByLabel("切换讨论")).toHaveCount(0)
  await expect(b(p, "发起委托")).toHaveCount(0)
  await blocker.press("Enter")
  await expect(p.getByText("待补授权范围", { exact: true })).toBeVisible()
  await blocker.press("Escape")
  await expect(blocker).toHaveAttribute("aria-expanded", "false")
  await expect(blocker).toBeFocused()
  await b(p, "引用课题交回").click()
  await expect(dialog(p, "引用课题交回")).toContainText("缺少 Q48")
  await expect(dialog(p, "引用课题交回").getByRole("combobox")).toHaveCount(0)
  await b(p, "加入草稿").click()
  expect((await read()).posts).toHaveLength(3)
  await input.fill("核对上述信息")
  await b(p, "发送任务讨论").click()
  await expect(p.locator(".group-post .quote")).toContainText("缺少 Q48")
  const saved = await read()
  expect(saved.posts.at(-1)?.quote_post).toBe(saved.posts[2].id)
  expect(saved.posts[1].project_question?.id).toBe(saved.questions[0].id)
  expect(saved.posts[1].research_goal).toBeUndefined()
  expect(saved.posts.at(-1)?.topic_id).toBe(saved.questions[1].id)
  for (const width of [1440, 1280, 390, 320]) {
    await p.setViewportSize({ width, height: 780 })
    await expect(input).toBeInViewport()
    await expect.poll(() => p.locator(".project-task, .project-task-head, .topic-switch, .compose-bar, .task-title")
      .evaluateAll(nodes => nodes.filter(n => n.scrollWidth > n.clientWidth + 1).map(n => n.className))).toEqual([])
  }
  await b(p, "返回课题概览").click()
  await row(first).click()
  await expect(p.getByLabel("切换讨论")).toHaveValue(saved.posts[0].topic_id!)
  await expect(p.locator(".project-task-head")).toContainText("待确认")
  await expect(p.locator(".task-outcome")).toContainText("缺少 Q48")
  await expect(p.locator(".task-outcome")).not.toContainText("先确认第一批")
  await expect(b(p, "再次委托")).toHaveCount(0)
  await b(p, "查看结果").click()
  await b(p, "确认任务完成").click()
  await p.getByLabel("完成情况").fill("找到了漏导的一行。")
  await b(p, "标记完成").click()
  await b(p, "概览").click()
  await expect(row(first)).toContainText("找到了漏导的一行")
  await expect(row(other)).toContainText("受阻")
  await row(first).click()
  await expect(input).toHaveCount(0)
  await expect(p.locator(".project-task-head")).toContainText("已完成")
  await expect(p.locator(".task-outcome")).toContainText("找到了漏导的一行")
  await b(p, "查看讨论记录").click()
  await expect(p.locator(".group-post")).toHaveCount(1)
  const finished = await read()
  expect(finished.stage).toBe("active")

  // Replay the first exchange before the commission, with deliberately different judgments.
  const question = saved.posts[0]
  question.body = "两批记录是否能合并？\n" + "第一批清单来自早期导出，第二批还补了编号。\n".repeat(40)
  const [one, two] = question.deliveries
  one.answer = "可以合并，前提是先核对编号。\n\n## 依据\n\n清单从第一行开始。"
  two.answer = "先核过导出范围。\n\n## 结论\n\n不宜合并。两批取样时间不同。"
  saved.posts = [question]
  await p.route("**/api/rooms/" + id, route => route.fulfill({ json: saved }))
  await p.reload()
  const opinions = p.locator(".task-opinion")
  await expect(opinions).toHaveCount(2)
  await p.setViewportSize({ width: 320, height: 750 })
  await expect(opinions.first()).toBeInViewport({ ratio: 1 })
  await expect(opinions.first()).toContainText(one.session.member.name)
  await expect(opinions.first()).toContainText("可以合并，前提是先核对编号。")
  await expect(opinions.last()).toContainText(two.session.member.name)
  await expect(opinions.last()).toContainText("不宜合并。两批取样时间不同。")
  const styles = await opinions.locator(".pre").evaluateAll(nodes => nodes.map(node => {
    const { fontSize, fontWeight } = getComputedStyle(node)
    return { fontSize, fontWeight }
  }))
  expect(styles).toHaveLength(2)
  expect(styles[0]).toEqual(styles[1])
  await expect(p.locator(".task-outcome")).not.toContainText(/清单从第一行|先核过导出范围|任务结论/)
  await input.fill("尚未发出的追问")
  await b(p, "查看讨论记录").click()
  await expect(p.locator(".group-post")).toContainText("清单从第一行")
  await expect(p.locator(".group-post")).toContainText(question.body)
  await b(p, "收起讨论").click()
  await expect(input).toHaveValue("尚未发出的追问")
  await p.getByLabel("切换讨论").selectOption({ label: "任务讨论" })
  await expect(opinions).toHaveCount(0)
  await expect(input).toHaveValue("")
  await p.getByLabel("切换讨论").selectOption({ label: "第一批文件的导出时间" })
  await expect(input).toHaveValue("尚未发出的追问")
  await p.goto("/#room/" + id + "/post/" + two.id)
  await expect(p.locator("#answer-" + two.id)).toBeFocused()
  two.status = "failed"
  two.error = "连接中断，请核对原答复"
  await p.goto("/#room/" + id + "/plan/" + saved.questions[0].id)
  await p.reload()
  await expect(opinions).toHaveCount(0)
  await expect(p.locator(".group-post")).toContainText("以下是中断前收到的部分内容")
  expect((await read()).posts).toHaveLength(finished.posts.length)
})

test("任务跨分工保留已交回的成果，回看不重发或恢复旧权限", async ({ page: p }) => {
  const sample: Room = await api(p, "rooms/" + await project(p))
  const members = sample.members.slice(0, 2).map(({ member_id, revision }) => ({ member_id, revision }))
  const projectData = {
    title: "基于多源时序数据的城市街区极端热暴露早期预警系统构建与应用",
    kind: "project", goal: "帮助值班人员追溯风险依据，在不同街区检验效果。", members,
  }
  const created = await p.request.post("/api/rooms", { headers, data: projectData })
  expect(created.ok()).toBeTruthy()
  const { id, revision } = await created.json()
  await p.goto("/#room/" + id)
  await b(p, "新建任务").click()
  const edit = dialog(p, "新建任务")
  const title = "核对结果清单中的编号"
  await edit.getByLabel("任务名称").fill(title)
  await edit.getByLabel("接手人").selectOption({ index: 1 })
  await b(edit, "保存任务").click()
  const row = p.locator(".plan-item").filter({ hasText: title })
  await row.locator(".plan-next").click()
  await b(dialog(p, "发起委托"), "指派任务").click()
  await expect(p.locator(".official")).toBeVisible()
  const change = await p.request.put("/api/rooms/" + id, {
    headers, data: { ...projectData, revision, members: members.slice(0, 1) },
  })
  expect(change.ok()).toBeTruthy()
  await p.reload()
  await b(p, "概览").click()
  await expect(row).toContainText("已有交回")
  await expect(row).not.toContainText("待开始")
  await fit(p)
  await p.goto("/#home")
  await p.getByLabel("筛选课题").selectOption(id)
  const link = p.locator(".todo-row").filter({ hasText: title })
  await expect(link).toContainText("待跟进")
  await link.click()
  const last = p.getByRole("region", { name: "最近交回" })
  await expect(last).toContainText("上次分工")
  await expect(last).toContainText("Q48")
  await expect(b(p, "引用课题交回")).toHaveCount(0)
  await expect(p.locator(".project-task")).not.toContainText(/委托与交付|查看原文|再次委托/)
  await b(p, "查看结果").click()
  await expect(p.locator(".official")).toContainText("Q48")
  await b(p, "返回课题任务").click()
  await expect(last).toBeVisible()
  expect((await api(p, "rooms/" + id)).posts).toHaveLength(2)

  // Older reports may begin with a question and put the judgment after the background.
  const snapshot: Room = await api(p, "rooms/" + id)
  const result = snapshot.posts[1]
  result.kind = "submit_report"
  result.body = "# 比较哪两组？\n\n背景说明。对照组甲使用旧设备，乙使用新设备。**暂时不能确定乙更准。还缺同场测量结果。**\n\n## 复验\n\n先校准两台设备。"
  result.files = ["研究报告.md", "check.py"].map((name, i) => ({ id: "f" + i, name, size: 123, sha256: "0".repeat(64) }))
  if (result.delivery_check) Object.assign(result.delivery_check, { submitted: 2, incomplete: true })
  await p.route("**/api/rooms/" + id, route => route.fulfill({ json: snapshot }))
  await p.reload()
  await expect(last).toContainText("对照组甲使用旧设备，乙使用新设备。")
  await expect(last).toContainText("暂时不能确定乙更准。还缺同场测量结果。")
  await expect(last).toContainText("2 个附件")
  await expect(p.locator(".project-task")).not.toContainText(/比较哪两组|背景说明|先校准|check.py|预览|查看原文/)
  await expect(p.locator(".project-task .read-result")).toHaveCount(1)
  for (const width of [1440, 1280, 390, 320]) {
    await p.setViewportSize({ width, height: 750 })
    await expect(last).toBeInViewport({ ratio: 1 })
    await expect(b(p, "查看报告")).toBeInViewport({ ratio: 1 })
    await expect(p.getByLabel("任务讨论内容")).toBeInViewport()
  }
  await b(p, "查看报告").click()
  await expect(p.locator(".official")).toContainText("先校准两台设备")
  await expect(p.locator(".official .file-record")).toHaveCount(2)
  expect((await api(p, "rooms/" + id)).posts).toHaveLength(2)
})

test("题录检索无自动联网，切换来源、零命中、断线重试与按选择保存", async ({ page: p }) => {
  const requests: unknown[] = []
  await p.route("**/api/discovery", route => {
    const form = route.request().postDataJSON()
    requests.push(form)
    if (requests.length === 1) return route.abort()
    const items = requests.length === 2 ? [] : ["One", "Two"].map((title, i) =>
      ({ id: title, title, DOI: "10.1234/sample" + i, source_type: "preprint", source_rank: i + 1 }))
    return route.fulfill({ json: { search: { ...form, total: items.length, returned: items.length, retrieved_at: "2026-12-29T10:31:12.132Z" }, items } })
  })
  await p.goto("/#materials")
  await b(p, "检索题录").click()
  const d = dialog(p, "检索公开题录")
  await d.getByLabel("检索式").fill("Synthetic review")
  expect(requests).toHaveLength(0)
  await b(d, "检索").click()
  await b(d, "重试").click()
  await expect(d).toContainText("没有匹配")
  await b(d, "检索").click()
  await d.getByRole("checkbox").first().check()
  await d.getByLabel("题录库").selectOption("Crossref")
  await expect(b(d, "存入材料库")).toBeDisabled()
  await b(d, "检索").click()
  await d.getByRole("checkbox").last().check()
  await fit(p)
  await b(d, "存入材料库").click()
  await expect(p.locator(".page > [role=status]")).toContainText("尚未授权")
  expect(requests.at(-1)).toEqual({ query: "Synthetic review", source: "Crossref" })
  const material = (await api(p, "state")).materials[0]
  const records = await api(p, "materials/" + material.id + "/file")
  expect(records.items.map((i: { title: string }) => i.title)).toEqual(["Two"])
  expect(records.search.query).toEqual("Synthetic review")
})

test("Zotero 只按选择预览和存入，切换附件清除批注，内容变化后重新确认", async ({ page: p }) => {
  const requests: string[] = []
  const paper = { key: "A2345678", version: 2 }
  const first = { key: "PDF23456", version: 7 }
  const second = { key: "PDF23457", version: 3 }
  const sha = "1".repeat(64)
  await p.route("**/api/zotero/*", route => {
    const op = route.request().url().split("/").at(-1)!
    const form = route.request().postDataJSON()
    requests.push(op)
    if (op === "search") return route.fulfill({ json: {
      library: "users/14", next_start: null,
      items: [{ ...paper, title: "A".repeat(210), author: "First", date: "2025", doi: "10.1234/demo" }],
    } })
    expect(form.paper).toEqual(paper)
    if (op === "attachments") return route.fulfill({ json: [
      { ...first, title: "刊发版" + "Long".repeat(75), type: "application/pdf", date: "2026" },
      { ...second, title: "译本", type: "application/pdf", date: "2026" },
    ] })
    expect(form.attachment).toEqual(second)
    expect(form.parts).toEqual(["fulltext"])
    if (op === "preview") return route.fulfill({ json: [
      { name: "译本.txt", part: "fulltext", sha256: sha, summary: "索引 8/12 页，仅部分内容", excerpt: "测试原文" },
    ] })
    expect(op).toBe("import")
    expect(form.checksums).toEqual({ fulltext: sha })
    if (requests.filter(v => v === "import").length === 1)
      return route.fulfill({ status: 409, json: { detail: "内容已更新" } })
    return route.fulfill({ json: [{ name: "译本.txt", sha256: sha }] })
  })
  await p.goto("/#materials")
  await b(p, "检索题录").click()
  await dialog(p, "检索公开题录").getByLabel("题录库").selectOption("Zotero")
  const d = dialog(p, "从 Zotero 选择材料")
  await d.getByLabel("标题、作者或年份").fill("Test")
  expect(requests).toHaveLength(0)
  await b(d, "检索").click()
  await expect(d).toContainText("A2345678 · v2")
  await fit(p)
  await d.getByRole("button", { name: /A2345678 · v2/ }).click()
  await expect(d.getByLabel("文字批注")).toBeDisabled()
  const attachment = d.getByLabel("附件版本")
  await attachment.selectOption(first.key)
  await d.getByLabel("文字批注").check()
  await attachment.selectOption(second.key)
  await expect(d.getByLabel("文字批注")).not.toBeChecked()
  await d.getByRole("checkbox", { name: "题录", exact: true }).uncheck()
  await expect(b(d, "预览所选内容")).toBeDisabled()
  await d.getByLabel("同步全文").check()
  await b(d, "预览所选内容").click()
  await d.locator("summary").filter({ hasText: "索引 8/12 页" }).click()
  await expect(d).toContainText("测试原文")
  await fit(p)
  expect(requests).toEqual(["search", "attachments", "preview"])
  await b(d, "存入材料库").click()
  await expect(b(d, "预览所选内容")).toBeEnabled()
  await b(d, "预览所选内容").click()
  await b(d, "存入材料库").click()
  await expect(p.locator(".page > [role=status]")).toContainText("译本.txt")
  expect(requests).toEqual(["search", "attachments", "preview", "import", "preview", "import"])
})
