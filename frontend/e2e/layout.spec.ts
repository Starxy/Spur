import { expect, test, type Page } from "@playwright/test"
import type { Result, Study } from "../src/research/model.mts"

// The browser suite shares a temporary database. Use only the original network study cards
// and substitute report summaries for these read-only layout checks.
const example = new Set(["answers", "grading", "decision", "pilot", "windows", "networks", "freeze",
  "evaluate", "osm", "ranking", "rebuild", "manuscript"])
function result(id: string, question: string, covered: number, expected: number, passed: boolean): Result {
  return { taskId: id, reportId: "report-" + id, question, covered, expected, passed,
    missing: expected - covered, source: passed ? "program" : "program_and_member",
    at: "2026-12-26T11:48:00Z", judgmentId: passed ? null : "sample-judgment",
    inputs: { expected: "E1", predictions: "P1", log: "L1" } }
}

async function board(page: Page, reports: Result[] = []) {
  await page.route("**/research/scikg", async route => {
    const response = await route.fetch()
    const data: Study = await response.json()
    const cards = data.cards.filter(c => example.has(c.id))
    await route.fulfill({ response, json: { ...data, cards, reports, messages: [] } })
  })
  await page.goto("/")
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible()
  await page.evaluate(() => document.fonts.ready)
}

test("recent reports stay separate from task counts and fit on a laptop", async ({ page }, info) => {
  await board(page, [
    result("partial", "分步组的 48 道开发题都有原答记录吗？", 47, 48, false),
    result("complete", "补回 Q48 后，题号齐了吗？", 48, 48, true),
  ])
  const done = page.getByRole("region", { name: "已完成" })
  await expect(done.locator(".rs-lane-title span")).toHaveText("1")
  await expect(done.getByRole("article")).toHaveCount(1)
  await expect(done.locator(".rs-result")).toHaveCount(0)
  const recent = page.getByRole("region", { name: "核查报告" })
  await expect(recent.getByRole("button", { name: /暂缓比较/ })).toContainText("47/48")
  await expect(recent.getByRole("button", { name: /覆盖完整/ })).toContainText("48/48")
  for (const [width, height] of [[1440, 900], [1366, 768], [1280, 720], [1024, 768], [768, 1024], [390, 844], [320, 650]]) {
    await page.setViewportSize({ width, height })
    const overflow = await page.locator(".rs-main, .rs-work, .rs-controls, .rs-stack, .rs-result, .rs-feed")
      .evaluateAll(nodes => nodes.filter(n => n.scrollWidth > n.clientWidth + 1).map(n => n.className))
    expect(overflow, "horizontal overflow at " + width).toEqual([])
    if (process.env.UI_SCREENSHOTS) await page.screenshot({ path: info.outputPath("board-" + width + ".png") })
    if (width >= 1280) {
      const cards = page.getByRole("article")
      await expect(cards).toHaveCount(12)
      for (const id of ["answers", "grading", "decision", "pilot", "windows", "networks"]) {
        await expect(page.locator("#task-" + id)).toBeInViewport({ ratio: 0.99 })
      }
      await expect(recent.locator(".rs-result").last()).toBeInViewport({ ratio: 0.99 })
    } else if (width <= 390) {
      await expect(page.getByRole("button", { name: "进行中 2" })).toHaveAttribute("aria-pressed", "true")
      await expect(page.getByRole("button", { name: "已完成 1" })).toBeVisible()
      for (const label of [page.locator(".rs-breadcrumb span"), page.locator(".rs-goal h1")]) {
        expect(await label.evaluate(n => n.scrollWidth <= n.clientWidth && n.scrollHeight <= n.clientHeight)).toBe(true)
      }
      if (width === 390) await expect(recent.locator(".rs-result").last()).toBeInViewport({ ratio: 0.99 })
      const label = recent.locator(".rs-result-name strong").first()
      expect(await label.evaluate(n => n.scrollWidth <= n.clientWidth && n.scrollHeight <= n.clientHeight)).toBe(true)
    }
  }
})

test("coverage shows the actual fraction and the judgment from the report", async ({ page }) => {
  await board(page, [
    result("large", "检查 13 个样本", 12, 13, false),
    result("duplicate", "覆盖齐全但存在重复", 4, 4, false),
  ])
  const meter = page.getByRole("img", { name: "已覆盖 12 项，应有 13 项" })
  const fraction = await meter.evaluate(n =>
    n.querySelector(".covered")!.getBoundingClientRect().width / n.getBoundingClientRect().width)
  expect(fraction).toBeCloseTo(12 / 13, 2)
  await expect(page.getByRole("button", { name: /覆盖齐全但存在重复/ })).toContainText("暂缓比较")
  await page.getByRole("button", { name: "查看报告列表" }).click()
  await expect(meter).toBeVisible()
  await expect(page.getByText("暂缓比较")).toHaveCount(2)
})

test("reports delivered in the same minute can be identified and searched by number", async ({ page }) => {
  const question = "分步组原答是否齐全？"
  await board(page, [
    { ...result("first", question, 4, 4, true), reportId: "687caa145790998625e6dff6f984a923" },
    { ...result("second", question, 4, 4, true), reportId: "d5de54e55733c8e00da5aa0225eb2722" },
  ])
  await page.setViewportSize({ width: 375, height: 812 })
  await page.getByRole("button", { name: "查看报告列表" }).click()
  const reports = page.getByRole("button", { name: /分步组原答是否齐全/ })
  await expect(reports).toHaveCount(2)
  await expect(reports.first()).toContainText("687caa14…a923")
  await expect(reports.last()).toContainText("d5de54e5…2722")
  await page.getByRole("button", { name: "搜索当前视图" }).click()
  await page.getByLabel("关键词").fill("a923")
  await expect(reports).toHaveCount(1)
  await expect(reports).toContainText("687caa14…a923")
})

test("narrow screens show matching tasks and return to the same search, owner and stage", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 })
  await board(page)
  const backlog = page.getByRole("button", { name: "待开展 8" })
  await backlog.click()
  const last = page.locator("#task-manuscript")
  await last.click()
  await expect(page.locator(".rs-details")).toContainText("M9")
  await page.getByRole("button", { name: "返回看板" }).click()
  await expect(last).toBeFocused()
  await expect(last).toBeInViewport()
  await expect(backlog).toHaveAttribute("aria-pressed", "true")
  await page.getByLabel("筛选负责人").selectOption("data")
  const stage = page.getByRole("button", { name: "进行中 1" })
  await expect(stage).toHaveAttribute("aria-pressed", "true")
  await page.getByRole("button", { name: "搜索当前视图" }).click()
  const keyword = page.getByLabel("关键词")
  await keyword.fill("开发题")
  const task = page.getByRole("button", { name: /^核对 48 道开发题/ })
  await task.click()
  await page.getByRole("button", { name: "返回看板" }).click()
  await expect(task).toBeFocused()
  await expect(stage).toHaveAttribute("aria-pressed", "true")
  await expect(keyword).toHaveValue("开发题")
  await expect(page.getByLabel("筛选负责人")).toHaveValue("data")
  await keyword.fill("没有这项工作")
  await expect(page.getByText("没有匹配的任务")).toBeVisible()
  await page.getByRole("button", { name: "清除搜索和筛选" }).click()
  await expect(page.getByLabel("筛选负责人")).toHaveValue("all")
  await expect(keyword).toHaveCount(0)
  await page.getByRole("button", { name: "进行中 2" }).click()
  await task.click()
  await page.goBack()
  await expect(task).toBeVisible()
  await expect(page.getByRole("button", { name: "进行中 2" })).toHaveAttribute("aria-pressed", "true")
})

test("keyboard focus returns from search, navigation and conversation menus", async ({ page }) => {
  await board(page)
  const rooms = page.getByRole("button", { name: "团队讨论", exact: true }).first()
  await rooms.press("Enter")
  await expect(rooms).toHaveAttribute("aria-expanded", "true")
  await page.keyboard.press("Escape")
  await expect(rooms).toHaveAttribute("aria-expanded", "false")
  await expect(rooms).toBeFocused()
  await page.getByRole("button", { name: "折叠侧栏" }).click()
  await page.setViewportSize({ width: 390, height: 844 })
  const opener = page.getByRole("button", { name: "打开导航" })
  await opener.press("Enter")
  await expect(page.getByRole("button", { name: "关闭导航" })).toBeFocused()
  await page.locator(".rs-main .rs-create").evaluate(button => button.focus())
  await expect(page.getByRole("button", { name: "关闭导航" })).toBeFocused()
  await expect(page.getByRole("button", { name: "方差的资料" })).toBeVisible()
  await page.keyboard.press("Escape")
  await expect(opener).toBeFocused()
  const search = page.getByRole("button", { name: "搜索当前视图" })
  await search.press("Enter")
  await expect(page.getByLabel("关键词")).toBeFocused()
  await page.keyboard.press("Escape")
  await expect(search).toBeFocused()
})

test("a long category cannot overlap the status control on a narrow list", async ({ page }) => {
  await page.route("**/research/scikg", async route => {
    const response = await route.fetch()
    const study: Study = await response.json()
    const card = { ...study.cards[0], kind: "研究设计与统计方法复查核对数据", title: "D04_StudyVersion".repeat(6) }
    await route.fulfill({ response, json: { ...study, cards: [card], messages: [] } })
  })
  await page.goto("/?view=list")
  const face = page.locator(".rs-list .rs-face")
  await expect(face).toBeVisible()
  for (const width of [320, 375, 456, 457, 480, 580, 581]) {
    await page.setViewportSize({ width, height: 812 })
    expect(await face.evaluate(n => n.scrollWidth - n.clientWidth), "list overflow at " + width).toBeLessThanOrEqual(1)
    await expect(page.locator(".rs-status-select")).toBeInViewport({ ratio: 1 })
  }
  await face.click()
  await page.getByRole("button", { name: "返回列表" }).click()
  await expect(face).toBeFocused()
})
