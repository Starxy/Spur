import { expect, test, type Page } from "@playwright/test"
import type { Room, Workbench } from "../src/api"

const headers = { "X-Spur-Client": "v2" }
const dialog = (p: Page) => p.locator("dialog[open]").last()
const click = (p: Page, name: string) => p.getByRole("button", { name, exact: true }).last().click()
async function fit(p: Page, width: number) {
  await p.setViewportSize({ width, height: width < 500 ? 730 : 860 })
  const overflow = await p
    .locator("body,main,.dialog-body,.transcript,.page-scroll,.file-evidence,.work-pickers")
    .evaluateAll((items) =>
      items.filter((e) => e.clientWidth && e.scrollWidth - e.clientWidth > 3).map((e) => e.className)
    )
  expect(overflow).toEqual([])
}
async function state(p: Page): Promise<Workbench> {
  return (await p.request.get("/api/state", { headers })).json()
}

test("技能导入、版本固定和失败恢复，键盘返回入口", async ({ page: p }) => {
  await p.goto("/#resources")
  await fit(p, 320)
  await click(p, "新建技能")
  await dialog(p)
    .locator("input[type=file]")
    .setInputFiles({
      name: "SKILL.md",
      mimeType: "text/markdown",
      buffer: Buffer.from("---\nname: 版本核对\ndescription: 表格复算\n---\n检查样本数"),
    })
  await expect(dialog(p).getByLabel("方法正文")).toHaveValue("检查样本数")
  await click(p, "保存技能")
  await p.getByText("版本核对", { exact: true }).click()
  await click(p, "编辑为新版本")
  await dialog(p).getByLabel("方法正文").fill("检查样本数和误差")
  await click(p, "保存新版本")
  await expect(dialog(p).locator(".skill-content")).toHaveText("检查样本数和误差")
  const versions = (await state(p)).skills.filter((s) => s.name === "版本核对")
  expect(versions.map((s) => s.version)).toEqual([2, 1])
  await dialog(p).getByLabel("技能版本").selectOption(versions[1].id)
  await expect(dialog(p).locator(".skill-content")).toHaveText("检查样本数")
  const download = p.waitForEvent("download")
  await click(p, "导出 SKILL.md")
  const file = await download
  expect(file.suggestedFilename()).toBe("SKILL.md")
  await p.keyboard.press("Escape")
  await click(p, "新建技能")
  await dialog(p)
    .locator("input[type=file]")
    .setInputFiles(await file.path())
  await expect(dialog(p).getByLabel("方法正文")).toHaveValue("检查样本数\n")
  await expect(dialog(p).getByLabel("技能名称")).toHaveValue("版本核对")
  await p.keyboard.press("Escape")
  await click(p, "MCP 工具")
  const open = p.getByRole("button", { name: "接入本机服务" })
  await open.focus()
  await p.keyboard.press("Enter")
  await dialog(p).getByLabel("服务端口").fill("80")
  await expect(dialog(p).getByRole("button", { name: "检查服务" })).toBeDisabled()
  await p.route("**/api/mcp/inspect", (r) => r.fulfill({ status: 409, json: { message: "测试服务暂不可用" } }), {
    times: 1,
  })
  await dialog(p).getByLabel("服务端口").fill("12060")
  await click(p, "检查服务")
  await expect(dialog(p).getByRole("alert")).toContainText("测试服务暂不可用")
  await p.route(
    "**/api/mcp/inspect",
    (r) =>
      r.fulfill({
        json: {
          tools: [{ name: "rule", description: "规则", schema: { properties: {} }, sha256: "a".repeat(64) }],
        },
      }),
    { times: 1 }
  )
  await click(p, "检查服务")
  await dialog(p).getByLabel("服务中的工具").selectOption("rule")
  await expect(dialog(p).getByRole("button", { name: "登记工具" })).toBeEnabled()
  await fit(p, 390)
  await p.keyboard.press("Escape")
  await expect(open).toBeFocused()
})

const people = [
  { name: "实验统筹", tools: ["安排文件复核"], runtime: "codex" },
  { name: "实验执行", tools: ["检索材料"], runtime: "codex", python: true },
  { name: "实验评阅", tools: ["读取交回件"], runtime: "agy" },
]
async function configure(p: Page, m: (typeof people)[number]) {
  const d = dialog(p)
  if (m.python) {
    await d.getByLabel("工作环境", { exact: true }).selectOption("python")
    await d.locator("summary").filter({ hasText: "技能 Skills" }).click()
    await d.getByLabel("分配技能 均值检查").check()
  }
  await d.locator("summary").filter({ hasText: "MCP 工具" }).click()
  for (const tool of m.tools) await d.getByLabel(tool, { exact: true }).check()
  if (m.python) await expect(d.getByLabel("运行 Python", { exact: true })).toBeChecked()
  if (m.python) {
    const permission = d.getByLabel("试验规则", { exact: true })
    const retain = d.getByLabel("保存试验规则的返回正文")
    await permission.check()
    await expect(retain).not.toBeChecked()
    await retain.check()
    await permission.uncheck()
    await expect(retain).toHaveCount(0)
    await permission.check()
    await expect(retain).not.toBeChecked()
    await retain.check()
  }
}

test("成员、课题两次授权，正式交回与同伴复核后能从报告查看原文件", async ({ page: p }) => {
  test.setTimeout(65000)
  const { port, marker } = await (await p.request.get("/api/test/mcp", { headers })).json()
  const inspection = await p.request.post("/api/mcp/inspect", { headers, data: { port } })
  const { name, sha256 } = (await inspection.json()).tools[0]
  const registration = await p.request.post("/api/mcp", { headers, data: { port, name, sha256, label: "试验规则" } })
  expect(registration.ok()).toBeTruthy()
  await p.request.post("/api/skills", {
    headers,
    data: { name: "均值检查", description: "合成数据", body: "按编号核对" },
  })
  for (const m of people) {
    await p.goto("/#members")
    await click(p, "创建成员")
    const d = dialog(p)
    await d.getByLabel("名字").fill(m.name)
    await d.getByLabel("职责").fill(m.name)
    await d.getByLabel("运行时").selectOption(m.runtime)
    await configure(p, m)
    await fit(p, 1280)
    await click(p, "创建成员")
    await expect(p).toHaveURL(/#person\//)
  }
  const s = await state(p)
  await p.goto("/#rooms")
  await click(p, "新建课题")
  await dialog(p).getByLabel("课题名称").fill("计算与核对")
  await dialog(p).getByLabel("课题目标").fill("合成测试")
  await dialog(p)
    .getByLabel("课题负责人")
    .selectOption(s.members.find((m) => m.name === people[0].name)!.id)
  for (const m of people) {
    await dialog(p)
      .getByLabel("邀请" + m.name)
      .check()
    await click(p, m.name + "的委托权限")
    await expect(dialog(p).getByLabel("工作环境", { exact: true })).toHaveValue("standard")
    await configure(p, m)
    await fit(p, 320)
    await click(p, "确认选择")
    await expect(dialog(p).getByLabel(m.name + "的委托权限")).toBeFocused()
  }
  await click(p, "创建课题")
  await expect(p.locator(".room .chat-head h1")).toHaveText("计算与核对")
  await fit(p, 390)
  await click(p, "发起委托")
  await expect(dialog(p).locator(".work-brief")).toContainText("Python 实验")
  await dialog(p).getByLabel("委托内容").fill("合成实验与复核")
  await dialog(p).locator(".expected summary").click()
  await dialog(p).getByLabel("交回文件名").fill("trial.py\nscores.csv")
  await dialog(p).getByLabel("需要独立文件复核").check()
  await dialog(p).getByLabel("每次送审新开独立会话").check()
  await expect(dialog(p)).toContainText("不带入复核人此前的对话")
  await fit(p, 320)
  await click(p, "交给负责人")
  await expect(p.locator(".task-head")).toBeVisible()
  const [id] = p.url().split("#room/")[1].split("/")
  await p.goto("about:blank")
  await expect
    .poll(
      async () =>
        ((await (await p.request.get("/api/rooms/" + id, { headers })).json()) as Room).posts.at(-1)?.kind,
      { timeout: 16000 }
    )
    .toBe("submit_report")
  await p.goto("/#room/" + id + "/reports")
  const evidence = p.locator(".file-evidence")
  await expect(evidence.locator(".file-record")).toHaveCount(2)
  await expect(evidence.getByText(/实验评阅 · 复核通过/)).toHaveCount(2)
  await expect(p.locator(".delivery-check")).toContainText("正式交回 2 份文件 · 1 份复核意见")
  await expect(p.locator(".delivery-check.incomplete")).toHaveCount(0)
  const receipt = p.getByRole("button", { name: "查看返回正文 · 试验规则" })
  await p.route("**/api/mcp/receipts/*", (route) =>
    route.fulfill({ status: 409, json: { message: "模拟记录读取失败" } }), { times: 1 })
  await receipt.focus()
  await p.keyboard.press("Enter")
  await expect(dialog(p).getByRole("alert")).toContainText("模拟记录读取失败")
  await click(p, "重试")
  await expect(dialog(p).locator("pre")).toContainText("MX-" + marker)
  await expect(dialog(p)).toContainText(sha256)
  for (const width of [320, 390, 1280, 1440]) await fit(p, width)
  await p.keyboard.press("Escape")
  await expect(receipt).toBeFocused()
  await expect(p.locator("aside.context")).toBeVisible()
  await fit(p, 320)
  await expect(p.locator("aside.context")).toBeHidden()
  await click(p, "预览 trial.py")
  await expect(dialog(p).locator("pre")).toContainText("print(sum(")
  await p.keyboard.press("Escape")
  await expect(p.getByRole("button", { name: "预览 trial.py" })).toBeFocused()
  const download = p.waitForEvent("download")
  await evidence.getByTitle("下载 scores.csv").click()
  expect((await download).suggestedFilename()).toBe("scores.csv")
  const review = p.getByRole("button", { name: "查看实验评阅的复核记录" })
  await review.focus()
  await p.keyboard.press("Enter")
  await expect(dialog(p).locator(".review-receipt")).toContainText("已完整读取指定文件")
  await expect(dialog(p).locator(".review-receipt")).toContainText("独立会话复核")
  await dialog(p).getByText("工作记录", { exact: true }).click()
  await expect(dialog(p)).toContainText("读取交回件 trial.py")
  await fit(p, 320)
  await p.keyboard.press("Escape")
  await expect(review).toBeFocused()
  await click(p, "查看原委托")
  await expect(p.locator(".review-receipt")).toContainText("复核通过")
  await fit(p, 1440)
  await p.locator(".review-target .link").first().click()
  await expect(p.locator(".handoff:focus .file-evidence")).toContainText("正式交回")
})

test("复跑与写程序分别授权，收回读取时同步关闭复跑", async ({ page: p }) => {
  await p.goto("/#members")
  await click(p, "创建成员")
  const d = dialog(p)
  await d.getByLabel("名字").fill("复跑员")
  await d.getByLabel("职责").fill("复核合成实验")
  await d.getByLabel("运行时").selectOption("agy")
  await d.locator("summary").filter({ hasText: "MCP 工具" }).click()
  const replay = d.getByLabel("复跑交回程序", { exact: true })
  const read = d.getByLabel("读取交回件", { exact: true })
  await expect(replay).toBeDisabled()
  await read.check()
  await replay.check()
  await expect(d.getByLabel("本机终端", { exact: true })).toBeDisabled()
  await expect(d.getByLabel("保存文件", { exact: true })).not.toBeChecked()
  await expect(d.getByLabel("运行 Python", { exact: true })).not.toBeChecked()
  await read.uncheck()
  await expect(replay).not.toBeChecked()
  await expect(replay).toBeDisabled()
  await read.check()
  await replay.check()
  await click(p, "创建成员")
  await expect(p).toHaveURL(/#person\//)
  const m = (await state(p)).members.find((m) => m.name === "复跑员")!
  expect(m.tools).toEqual(["read_artifact", "replay_python"])
  await p.goto("/#rooms")
  await click(p, "新建课题")
  await dialog(p).getByLabel("邀请复跑员").check()
  await click(p, "复跑员的委托权限")
  await dialog(p).locator("summary").filter({ hasText: "MCP 工具" }).click()
  await expect(read).not.toBeChecked()
  await expect(replay).toBeDisabled()
  await read.check()
  await replay.check()
  await fit(p, 390)
  await click(p, "全部关闭")
  await expect(read).not.toBeChecked()
  await expect(replay).toBeDisabled()
  await click(p, "确认选择")
  await d.getByLabel("课题负责人").selectOption(m.id)
  await click(p, "复跑员的委托权限")
  await expect(replay).toHaveCount(0)
  await p.keyboard.press("Escape")
  await p.keyboard.press("Escape")
})

test("三种权限预设切换后仍可逐项收窄，仅在保存时生效", async ({ page: p }) => {
  await p.goto("/#members")
  await click(p, "创建成员")
  const d = dialog(p)
  await d.getByLabel("名字").fill("预设核对人")
  await click(p, "受控计算")
  await expect(d.getByLabel("工作环境", { exact: true })).toHaveValue("python")
  await expect(d.getByLabel("本机终端")).toHaveValue("off")
  await d.locator("summary").filter({ hasText: "MCP 工具" }).click()
  await expect(d.getByLabel("运行 Python", { exact: true })).toBeChecked()
  await d.getByLabel("运行 Python", { exact: true }).uncheck()
  await expect(d.getByLabel("工作环境", { exact: true })).toHaveValue("standard")
  await expect(d.getByLabel("保存文件", { exact: true })).toBeChecked()
  await click(p, "独立复核")
  await expect(d.getByLabel("读取交回件", { exact: true })).toBeChecked()
  await expect(d.getByLabel("复跑交回程序", { exact: true })).not.toBeChecked()
  await expect(d.getByLabel("保存文件", { exact: true })).not.toBeChecked()
  await click(p, "阅读")
  await expect(d.getByLabel("读取交回件", { exact: true })).not.toBeChecked()
  await fit(p, 320)
  await p.keyboard.press("Escape")
  expect((await state(p)).members.some((x) => x.name === "预设核对人")).toBe(false)
})
