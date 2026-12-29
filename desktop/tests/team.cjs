// The simulated workbench never contacts either model service.
const { _electron: electron } = require("../../frontend/node_modules/playwright")
const { expect } = require("../../frontend/node_modules/@playwright/test")
const path = require("node:path")
const os = require("node:os")
const fs = require("node:fs/promises")

async function verifyLayout(app, page, name) {
  for (const width of [390, 320, 1440, 1280]) {
    await app.evaluate(({ BrowserWindow }, w) => {
      BrowserWindow.getAllWindows()[0].setContentSize(w, w < 600 ? 735 : 870)
    }, width)
    await page.waitForFunction(w => innerWidth === w, width)
    await page.waitForTimeout(160)
    if (name === "edit-skills") {
      const search = page.getByLabel("查找技能、命令或用途")
      await search.evaluate(el => el.scrollIntoView({ block: "center" }))
      await expect(search).toBeInViewport()
      await expect(page.getByLabel("分配技能 量纲与数量级复核")).toBeInViewport()
    }
    const bad = await page.evaluate(() =>
      [...document.querySelectorAll("body,.page,.compose-bar,.skill-library,.skill-row,.mention-menu,.assignment-message,.dialog-body")]
        .filter(el => el.clientWidth && el.scrollWidth > el.clientWidth + 1).map(el => el.className || el.tagName))
    expect(bad, name + " " + width).toEqual([])
    if (name === "project-skills" || name === "chat-skills") {
      const visible = await page.evaluate(() => {
        const option = document.querySelector(".mention-menu [aria-selected=true]").getBoundingClientRect()
        const area = document.querySelector(".assignment-message textarea, .composer textarea:focus").getBoundingClientRect()
        const panel = document.querySelector("dialog[open] .dialog-body")?.getBoundingClientRect()
        const menu = document.querySelector(".mention-menu").getBoundingClientRect()
        return option.top >= Math.max(menu.top, panel?.top || 0) - 1 &&
          option.bottom <= Math.min(menu.bottom, panel?.bottom || innerHeight) + 1 &&
          area.top + 30 <= (panel?.bottom || innerHeight) && area.top >= (panel?.top || 0) - 1
      })
      expect(visible, name + " " + width + " selected skill and editor").toBe(true)
    }
    if (process.env.SPUR_TEST_SHOTS) {
      await app.evaluate(async ({ BrowserWindow }, target) => {
        const picture = await BrowserWindow.getAllWindows()[0].webContents.capturePage(undefined, { stayHidden: true, stayAwake: true })
        process.getBuiltinModule("fs").writeFileSync(target, picture.toPNG())
      }, path.resolve(process.env.SPUR_TEST_SHOTS, name + "-" + width + ".png"))
    }
  }
}

async function run() {
  const dir = await fs.mkdtemp(path.join(os.tmpdir(), "spur-skills-"))
  let app
  try {
    app = await electron.launch({
      executablePath: require("electron"), args: [path.join(__dirname, "entry.cjs")],
      env: { ...process.env, SPUR_TEST_ROOT: dir }, timeout: 20000,
    })
    const page = await app.firstWindow()
    const errors = []
    page.on("pageerror", e => errors.push(e.message))
    page.setDefaultTimeout(10000)
    const button = name => page.getByRole("button", { name, exact: true })
    const menu = page.getByRole("listbox", { name: "可点名的技能" })
    await page.getByText("组建你的科研团队").waitFor()
    await page.evaluate(() => { location.hash = "rooms" })
    await button("SciKG 示例").press("Enter")
    const preview = page.getByRole("dialog", { name: /SciKG/ })
    await expect(preview).toContainText("六份合成材料")
    await preview.getByText("查看权限和 6 份原件").click()
    await preview.getByText("逐句原文.md").first().click()
    await expect(preview.getByText(/P01/).first()).toBeVisible()
    await verifyLayout(app, page, "new-team")
    await page.keyboard.press("Escape")
    await expect(preview).toHaveCount(0)
    await button("SciKG 示例").click()
    await button("创建课题，暂不发送").click()
    await button("查看示例委托").waitFor()
    const { rid, cid, nora, zoe, count } = await page.evaluate(async () => {
      const api = async (p, data) => {
        const res = await fetch("/api/" + p, {
          method: data ? "POST" : "GET", headers: {"X-Spur-Client":"v2", "Content-Type":"application/json"},
          body: data ? JSON.stringify(data) : undefined,
        })
        if (!res.ok) throw Error("fixture setup: " + p)
        return res.json()
      }
      const rid = (await api("reading-example")).room_id
      const data = await api("state")
      if (data.members.length !== 3 || data.rooms.length !== 1 || data.chats.length)
        throw Error("Duplicate work or unintended messages")
      const zoe = data.members.find(m => m.name === "Zoe").id
      const nora = data.members.find(m => m.name === "Nora").id
      const cid = (await api("chats", { member_id: zoe })).id
      return { rid, cid, nora, zoe, count: data.skills.length }
    })
    const go = (type, id) => page.evaluate(hash => location.hash = hash, type + "/" + id)
    await go("resources", "")
    await page.reload()
    const library = page.locator(".skill-library")
    const rows = library.locator(".skill-row")
    await expect(rows).toHaveCount(count)
    await verifyLayout(app, page, "library")
    await library.getByRole("button", { name: /^通用/ }).press("Enter")
    await expect(rows).toHaveCount(6)
    const search = page.getByLabel("搜索技能、用途或成员")
    await search.fill("Zoe $SUMMARIZE")
    await expect(rows).toHaveCount(1)
    await rows.first().press("Enter")
    await expect(page.getByLabel("SKILL.md 文件内容")).toContainText("分组")
    await page.keyboard.press("Escape")
    await expect(rows.first()).toBeFocused()
    await search.fill("找不到的技能")
    await expect(rows).toHaveCount(0)
    await button("清除筛选").click()
    await expect(rows).toHaveCount(count)
    await library.getByRole("button", { name: /^科研/ }).click()
    await expect(rows).toHaveCount(10)
    await go("chat", cid)
    const input = page.getByLabel("消息内容")
    await input.fill("整理一下")
    await button("点名技能").click()
    await expect(menu.getByRole("option")).toHaveCount(11)
    await input.press("ArrowUp")
    await expect(menu.getByRole("option", { selected: true })).toHaveCount(1)
    await input.press("Escape")
    await expect(input).toHaveValue("整理一下")
    await input.fill("请用 $")
    await expect(menu).toBeVisible()
    await verifyLayout(app, page, "chat-skills")
    await input.fill("请用 $分组")
    await expect(menu).toContainText("$summarize-table")
    await input.fill("请用 $summ")
    await expect(menu.getByRole("option")).toHaveCount(1)
    await input.press("Enter")
    await expect(input).toHaveValue("请用 $summarize-table ")
    await input.fill("预算 $200")
    await expect(menu).toHaveCount(0)
    await go("rooms", "")
    await button("SciKG 示例").click()
    await button("查看示例委托").waitFor()
    expect(page.url()).toContain(rid)
    await expect(button("点名技能")).toHaveCount(0)
    await button("查看示例委托").press("Enter")
    const body = page.getByLabel("委托内容")
    await expect(body).toHaveValue(/组会/)
    await button("点名技能").press("Enter")
    await expect(menu.getByRole("option")).toHaveCount(3)
    await expect(menu).not.toContainText("$evidence-budget")
    await body.press("Escape")
    await expect(body).toBeVisible()
    await button("直接指派").click()
    await page.getByLabel("接手人").selectOption(nora)
    await body.fill("先用 $evidence")
    await expect(menu).toContainText("未授权运行脚本")
    await body.press("Escape")
    await page.getByLabel("接手人").selectOption(zoe)
    await body.fill("复算 $")
    await expect(menu.getByRole("option")).toHaveCount(3)
    await expect(menu).not.toContainText("未授权运行脚本")
    await verifyLayout(app, page, "project-skills")
    await menu.getByText("$evidence-budget", { exact: true }).click()
    await expect(body).toHaveValue("复算 $evidence-budget ")
    await body.press("Escape")
    await expect(page.getByRole("dialog")).toHaveCount(0)
    await go("chat", cid)
    await expect(input).toHaveValue("预算 $200")
    if (!(await button("编辑成员").isVisible())) await button("单聊资料").click()
    await button("编辑成员").click()
    const edit = page.getByRole("dialog", { name: "编辑成员" })
    await edit.getByText("技能 Skills", { exact: false }).first().click()
    const skillFilter = edit.getByLabel("查找技能、命令或用途")
    await skillFilter.fill("已选 $quantity")
    await skillFilter.press("Enter")
    const assigned = edit.getByRole("checkbox", { name: "分配技能 量纲与数量级复核" })
    await expect(assigned).toBeChecked()
    await expect(edit.getByRole("checkbox", { name: /^分配技能/ })).toHaveCount(1)
    await verifyLayout(app, page, "edit-skills")
    await skillFilter.fill("找不到的名称")
    await expect(edit.getByText("没有匹配的技能。")).toBeVisible()
    await edit.getByRole("button", { name: "清除搜索" }).click()
    await expect(assigned).toBeChecked()
    await skillFilter.press("Escape")
    await expect(edit).toHaveCount(0)
    await expect(input).toHaveValue("预算 $200")
    await button("编辑成员").click()
    await edit.getByText("技能 Skills", { exact: false }).first().click()
    await skillFilter.fill("$claim")
    await edit.getByLabel("分配技能 原文判读与最小引用").check()
    await edit.getByRole("button", { name: "保存设置" }).click()
    const confirm = page.getByRole("dialog", { name: "给单聊新增技能？" })
    await expect(confirm).toContainText("课题继续原有安排")
    await verifyLayout(app, page, "personal-add")
    await button("新增并收回单聊材料").press("Enter")
    await expect(edit).toHaveCount(0)
    await input.fill("请用 $claim")
    await expect(menu).toContainText("$claim-evidence")
    await go("rooms", "")
    await button("SciKG 示例").click()
    await button("查看示例委托").click()
    await button("直接指派").click()
    await page.getByLabel("接手人").selectOption(zoe)
    await body.fill("复算 $")
    await expect(menu.getByRole("option")).toHaveCount(3)
    await expect(menu).not.toContainText("$claim-evidence")
    expect(errors).toEqual([])
    console.log("OK: catalog, search, keyboard, drafts, member grants, group vs assignment, 4 widths")
  } finally {
    await app?.close().catch(() => undefined)
    await fs.rm(dir, { recursive:true, force:true, maxRetries:5 })
  }
}
run().catch(error => { console.error(error); process.exitCode = 1 })
