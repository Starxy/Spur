import { expect, test, type Locator, type Page } from "@playwright/test"
import type { Room } from "../src/api"

const headers = { "X-Spur-Client": "v2" }
const button = (p: Page | Locator, name: string) => p.getByRole("button", { name, exact: true })
const dialog = (p: Page, name: string) => p.getByRole("dialog", { name, exact: true })
const get = async (p: Page, path: string) => (await p.request.get("/api/" + path, { headers })).json()
async function example(p: Page): Promise<string> {
  const info = await get(p, "design-example")
  if (info.room_id) return info.room_id
  const res = await p.request.post("/api/design-example", { headers, data: { version: info.version } })
  expect(res.ok()).toBeTruthy()
  return (await res.json()).room_id
}
async function fit(p: Page, name: string) {
  for (const width of [1440, 1280, 390, 320]) {
    await p.setViewportSize({ width, height: width < 390 ? 740 : 840 })
    await expect.poll(() => p.evaluate(() =>
      [...document.querySelectorAll<HTMLElement>("dialog[open], .dialog-body, .actions, .candidate, .research-filter, .segments, .literature-hit")]
        .filter(el => el.clientWidth && el.scrollWidth > el.clientWidth + 1).map(el => el.className)
    ), { message: name + " at " + width }).toEqual([])
    if (process.env.SPUR_TEST_SHOTS) {
      await p.screenshot({ path: process.env.SPUR_TEST_SHOTS + "/" + name + width + ".png", animations: "disabled" })
    }
  }
}

test("资料集按成员和版本授权，报告可回看当次命中与原文", async ({ page: p }) => {
  const id = await example(p)
  const detail = async (): Promise<Room> => get(p, "rooms/" + id)
  const before = await detail()
  const lead = before.members.find(m => m.member_id === before.lead_id)!
  await p.goto("/#room/" + id)
  await button(p, "调整分工").press("Enter")
  const editor = dialog(p, "管理课题")
  const label = lead.name + "的材料"
  await button(editor, label).press("Enter")
  const picker = dialog(p, label)
  await button(picker, "资料集 0").press("Enter")
  await expect(picker.getByRole("checkbox", { name: /本轮问题/ })).toBeDisabled()
  await picker.getByRole("checkbox", { name: /文献笔记/ }).check()
  await fit(p, "library")
  await button(picker, "确认选择").press("Enter")
  await expect(button(editor, label)).toBeFocused()
  await expect(editor).toContainText("资料集 1 份")
  await button(editor, "保存设置").click()
  await button(p, "确认更改").click()
  await expect(editor).toHaveCount(0)
  const granted = await detail()
  expect(granted.members.find(m => m.member_id === lead.member_id)?.library).toHaveLength(1)
  expect(granted.posts).toHaveLength(0)
  await button(p, "发起委托").press("Enter")
  const work = dialog(p, "发起委托")
  await expect(work).toContainText("资料集 1 份")
  await work.locator("textarea").first().fill("模拟跨资料集回读")
  await button(work, "交给负责人").click()
  await expect.poll(async () => (await detail()).posts.at(-1)?.kind).toBe("submit_report")
  await p.getByRole("button", { name: /报告与决定/ }).click()
  const ref = p.getByRole("button", { name: /资料检索 / }).first()
  await ref.press("Enter")
  const receipt = dialog(p, "资料检索")
  await expect(receipt).toContainText("PANEL")
  await expect(receipt).toContainText("当次范围 · 3 份")
  await fit(p, "library-record")
  const link = receipt.locator(".literature-hit .original").first()
  await link.press("Enter")
  await expect(p.locator("dialog mark").last()).toContainText("PANEL")
  await p.keyboard.press("Escape")
  await expect(link).toBeFocused()
  await p.keyboard.press("Escape")
  await expect(ref).toBeFocused()
  expect((await detail()).posts).toHaveLength(2)
})
