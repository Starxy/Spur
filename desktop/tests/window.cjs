const { _electron: electron } = require("../../frontend/node_modules/playwright")
const { expect } = require("../../frontend/node_modules/@playwright/test")
const path = require("node:path")
const os = require("node:os")
const fs = require("node:fs/promises")

async function start(root) {
  const instance = await electron.launch({
    executablePath: require("electron"), args: [path.join(__dirname, "entry.cjs")],
    env: { ...process.env, SPUR_TEST_ROOT: root }, timeout: 20000,
  })
  const page = await instance.firstWindow()
  page.setDefaultTimeout(8000)
  page.on("pageerror", error => console.error(error))
  page.on("console", msg => { if (msg.type() === "error") console.error(msg.text()) })
  return { instance, page }
}

async function run() {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), "spur-test-"))
  let current
  try {
    current = await start(root)
    const { instance, page } = current
    await expect(page.getByText("组建你的科研团队")).toBeVisible()
    expect(page.url()).toBe("spur://desk/")
    expect(await page.evaluate(() => [typeof process, typeof require])).toEqual(["undefined", "undefined"])
    await instance.evaluate(({ dialog }) => {
      const original = dialog.showMessageBox
      let step = 0
      dialog.showMessageBox = async () => {
        if (step === 1) dialog.showMessageBox = original
        return { response: step++ }
      }
    })
    expect(await page.evaluate(() => window.spur.loginCodex())).toEqual({ value: false })
    expect(await page.evaluate(() => window.spur.loginCodex())).toEqual({ value: true })
    const starter = await page.evaluate(async () => {
      const api = window.spur
      const { value: initial } = await api.scanSkills()
      const { value } = await api.addStarter("coverage")
      const review = await api.reviewSkill(value.slug)
      const bad = await api.openSkills("..")
      return { count: initial.items.length, files: review.value.count, error: bad.error }
    })
    expect(starter).toMatchObject({ count: 0, files: 4, error: expect.stringContaining("技能列表") })
    await page.getByRole("button", { name: /Nora.*统计方法审查/ }).click()
    await page.getByRole("dialog").getByRole("button", { name: "创建成员" }).click()
    await page.locator(".person-heading button").click()
    const editor = page.getByLabel("消息内容")
    await editor.fill("需要哪些数据？")
    await editor.press("Enter")
    await expect(editor).toHaveValue("")
    const draft = "这条计划还没有发出"
    await editor.fill(draft)
    await instance.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0].close())
    await expect(page.locator(".answer .markdown")).toContainText("还需要题号清单")
    expect(await instance.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows().length)).toBe(1)
    await expect(editor).toHaveValue(draft)
    await instance.close()
    current = await start(root)
    await expect(current.page.locator(".answer .markdown")).toContainText("还需要题号清单")
    await expect(current.page.locator(".answer .markdown")).toHaveCount(1)
    console.log("OK: isolated window, role, background answer, retained draft, restart and single delivery")
    const ui = current.page
    await ui.getByRole("button", { name: "技能与工具" }).click()
    await ui.getByRole("button", { name: "新建技能" }).click()
    const edit = ui.getByRole("dialog")
    await edit.getByLabel("目录名").fill("paper-table")
    await edit.getByLabel("技能名称").fill("核对主表")
    await edit.getByLabel("适用场景").fill("有争议的数字")
    await edit.getByLabel("方法正文").fill("先检查分母，再检查单位。")
    await edit.getByRole("button", { name: "保存技能" }).click()
    await ui.getByRole("button", { name: /核对主表.*v1/ }).first().click()
    await expect(ui.getByLabel("SKILL.md 文件内容")).toContainText("再检查单位")
    expect(await fs.readFile(path.join(root, "store/home/skills/paper-table/SKILL.md"), "utf8")).toContain("name: paper-table")
    await ui.keyboard.press("Escape")
    console.log("OK: created a file-based skill and inspected its preserved version")
    const pending = ui.getByRole("button", { name: /样本与数据可行性.*尚未保存/ })
    await pending.press("Enter")
    await ui.getByRole("button", { name: /scripts\/pair_audit.py/ }).click()
    await expect(ui.getByLabel("scripts/pair_audit.py 文件内容")).toContainText("def audit")
    const guide = path.join(root, "store/home/skills/sample-coverage/references/pairing.md")
    await fs.appendFile(guide, "\n合成核对要求。\n")
    await ui.getByRole("button", { name: "保存 v1" }).click()
    await expect(ui.getByRole("alert")).toContainText("预览后文件有变化")
    await ui.getByRole("button", { name: "重新核对" }).click()
    await expect(ui.getByRole("alert")).toHaveCount(0)
    await ui.getByRole("button", { name: /references\/pairing.md/ }).click()
    await expect(ui.getByLabel("references/pairing.md 文件内容")).toContainText("合成核对要求")
    await ui.getByRole("button", { name: "保存 v1" }).click()
    await expect(pending).toHaveCount(0)
    await fs.appendFile(guide, "\n本次更新。\n")
    await ui.getByRole("button", { name: "刷新技能目录" }).click()
    await ui.getByRole("button", { name: /样本与数据可行性.*有改动/ }).click()
    await ui.getByRole("button", { name: "保存 v2" }).click()
    await ui.getByRole("button", { name: /样本与数据可行性.*v2/ }).click()
    await ui.getByLabel("技能版本").selectOption({ index: 1 })
    await ui.getByRole("button", { name: /references\/pairing.md/ }).press("Enter")
    await expect(ui.getByLabel("references/pairing.md 文件内容")).toContainText("合成核对要求")
    await expect(ui.getByLabel("references/pairing.md 文件内容")).not.toContainText("本次更新")
    await ui.keyboard.press("Escape")
    console.log("OK: stale preview rejected, script opened, updated reference isolated by version")
    const intake = path.join(root, "synth")
    await fs.mkdir(intake)
    await fs.writeFile(path.join(intake, "合成表格.csv"), "id,count\na,1\n")
    await current.instance.evaluate(({ dialog }, file) => {
      dialog.showOpenDialog = async () => ({ canceled: false, filePaths: [file] })
    }, intake)
    const checks = await ui.evaluate(async () => {
      const api = window.spur
      const view = (await api.inspectFolder("source")).value
      const blocked = await api.confirmFolder(view.token, "测试原件", ["../out.md"])
      await api.discardFolder(view.token)
      const expired = await api.confirmFolder(view.token, "测试原件", [view.files[0].name])
      return { first: view.files[0].name, denied: !!blocked.error, discarded: !!expired.error }
    })
    expect(checks).toEqual({ first: "合成表格.csv", denied: true, discarded: true })
    const button = name => ui.getByRole("button", { name, exact: true }).last()
    await button("材料库").click()
    await button("从目录导入").click()
    await ui.getByLabel("目录用途名称").fill("项目原件")
    await expect(button("导入 0 份")).toBeDisabled()
    await ui.getByLabel("导入 合成表格.csv").check()
    await button("导入 1 份").click()
    await expect(ui.getByText(/请在会话中按版本授权/)).toBeVisible()
    await fs.writeFile(path.join(intake, "合成表格.csv"), "id,count\na,2\n")
    await button("检查新版").click()
    await expect(ui.getByText("有新版")).toBeVisible()
    await ui.getByLabel("导入 合成表格.csv").check()
    await button("导入 1 份").click()
    await expect(ui.locator(".library-row")).toHaveCount(2)
    await button("断开").click()
    await button("确认断开").click()
    await expect(ui.locator(".registered-folder")).toHaveCount(0)
    await button("技能与工具").click()
    await button("交付目录").click()
    await button("选择交付目录").click()
    await ui.getByLabel("目录用途名称").fill("统计报告")
    await expect(ui.getByRole("dialog")).not.toContainText("合成表格")
    await button("登记目录").click()
    await expect(ui.locator(".registered-folder")).toContainText("尚未分配")
    await button("我的成员").click()
    await button("创建成员").click()
    await ui.getByLabel("名字").fill("敏")
    await ui.getByRole("dialog").getByLabel("职责").fill("核对样本")
    await ui.locator("summary").filter({ hasText: "交付目录" }).click()
    await expect(ui.getByLabel("写出至 统计报告")).toBeDisabled()
    await ui.locator("summary").filter({ hasText: "MCP 工具" }).click()
    await ui.getByLabel("保存文件", { exact: true }).check()
    await ui.getByLabel("写出至 统计报告").check()
    await ui.getByRole("dialog").getByRole("button", { name: "创建成员" }).click()
    await expect(ui.getByRole("dialog")).toHaveCount(0)
    await button("技能与工具").click()
    await button("交付目录").click()
    await expect(ui.locator(".registered-folder")).toContainText("敏")
    await button("撤回").click()
    await button("确认撤回").click()
    await expect(ui.locator(".registered-folder")).toHaveCount(0)
    expect(await fs.readFile(path.join(intake, "合成表格.csv"), "utf8")).toEqual("id,count\na,2\n")
    console.log("OK: reviewed folder token, two versions, disconnect, member permission, revocation")
  } finally {
    await current?.instance.close().catch(() => undefined)
    await fs.rm(root, { recursive: true, force: true, maxRetries: 5 })
  }
}

run().catch(error => { console.error(error); process.exitCode = 1 })
