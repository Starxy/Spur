import { expect, test, type Page } from "@playwright/test"
import type { Conversation, Member } from "../src/api"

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
  await box.fill("模拟查先例和核对样本")
  await box.press("Enter")
  await expect(page.locator(".answer .markdown")).toContainText("数值齐全的记录有 2 组。")
  return chat
}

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
