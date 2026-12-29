// Check synthetic imports in a private Electron profile without invoking any models.
const { _electron: electron } = require("../../frontend/node_modules/playwright")
const { expect } = require("../../frontend/node_modules/@playwright/test")
const path = require("node:path")
const os = require("node:os")
const fs = require("node:fs/promises")
const { execFileSync } = require("node:child_process")

async function officePreview(app, page, root) {
  const skill = path.resolve(__dirname, "../../backend/spur/methods/office-delivery")
  const output = path.join(root, "outputs")
  await fs.mkdir(output)
  for (const config of ["book.json", "report.json"]) {
    await fs.copyFile(path.join(skill, "assets", config), path.join(output, config))
    execFileSync(path.resolve(__dirname, "../../backend/.venv/Scripts/python.exe"),
      ["-I", "-B", "-S", "-X", "utf8", path.join(skill, "scripts/build.py"), "--config", config],
      { cwd: root, windowsHide: true })
  }
  await page.getByRole("button", { name: "材料库", exact: true }).click()
  await expect(page.getByText("还没有材料")).toBeVisible()
  const input = page.getByLabel("选择本地材料")
  await expect(input).toHaveAttribute("accept", /\.docx,\.xlsx,\.pptx/)
  await input.setInputFiles({ name: "坏文件.xlsx", mimeType: "application/octet-stream", buffer: Buffer.from("bad") })
  await expect(page.getByRole("alert")).toContainText("Office")
  const names = ["核对台账.xlsx", "校样会纪要.docx"]
  await input.setInputFiles(names.map(name => path.join(output, name)))
  await expect(page.getByText(/2 份已存入材料库/)).toBeVisible()
  for (const name of names) {
    const open = page.locator(".library-row").filter({ hasText: name }).getByRole("button", { name: "预览" })
    await open.press("Enter")
    const doc = page.getByRole("dialog", { name })
    await expect(doc.locator("pre")).toContainText("001")
    await expect(doc.locator("pre")).toContainText("复核配对")
    await expect(doc).toContainText(name.endsWith("xlsx") ? "公式未重算" : "仅显示提取到的文字")
    await verifyWidths(app, page, name.endsWith("xlsx") ? "workbook" : "report")
    await page.keyboard.press("Escape")
    await expect(open).toBeFocused()
  }
  console.log("OK: malformed document recovery, two Office inputs, cell and paragraph previews, focus")
}

async function verifyWidths(instance, page, stage) {
  for (const width of [1440, 390, 320, 1280]) {
    await instance.evaluate(({ BrowserWindow }, w) => {
      BrowserWindow.getAllWindows()[0].setContentSize(w, w < 600 ? 710 : 860)
    }, width)
    await page.waitForTimeout(200)
    const clipped = await page.evaluate(() =>
      [...document.querySelectorAll("body,dialog[open],.dialog-body,.bundle-picker,.bundle-actions,.skill-tree,.source-reader")]
        .filter(el => el.clientWidth && el.scrollWidth > el.clientWidth + 2).map(el => el.className || el.tagName))
    if (process.env.SPUR_TEST_SHOTS) {
      await instance.evaluate(async ({ BrowserWindow }, target) => {
        const picture = await BrowserWindow.getAllWindows()[0].webContents.capturePage(undefined, { stayHidden: true, stayAwake: true })
        process.getBuiltinModule("fs").writeFileSync(target, picture.toPNG())
      }, path.resolve(process.env.SPUR_TEST_SHOTS, stage + "-" + width + ".png"))
    }
    expect(clipped, stage + " " + width).toEqual([])
    if (stage === "inspect") {
      expect(await page.locator(".skill-tree").evaluate(tree => {
        const clip = tree.getBoundingClientRect()
        const active = tree.querySelector('[aria-pressed="true"]').getBoundingClientRect()
        return active.top >= clip.top - 1 && active.bottom <= clip.bottom + 1
      })).toBeTruthy()
    }
  }
}

async function run() {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), "spur-import-"))
  const folder = path.join(root, "samples")
  let app
  try {
    await fs.mkdir(folder)
    for (const key of ["evidence-budget", "work-schedule"]) {
      await fs.cp(path.resolve(__dirname, "../../backend/spur/methods", key), path.join(folder, key),
        { recursive: true, filter: f => !f.includes("__pycache__") })
    }
    app = await electron.launch({
      executablePath: require("electron"), args: [path.join(__dirname, "entry.cjs")],
      env: { ...process.env, SPUR_TEST_ROOT: root }, timeout: 20000,
    })
    const page = await app.firstWindow()
    page.setDefaultTimeout(8000)
    const errors = []
    page.on("pageerror", err => errors.push(err.message))
    const button = name => page.getByRole("button", { name, exact: true })
    await button("技能与工具").click()
    await expect(page.locator(".starter-grid article")).toHaveCount(16)
    await expect(button("添加 可编辑的文稿与表格")).toBeVisible()
    await expect(button("添加 原文判读与最小引用")).toBeVisible()
    await verifyWidths(app, page, "add-builtin")
    await button("新建技能").click()
    const editor = page.getByRole("dialog", { name: "新建技能" })
    const importer = page.getByRole("dialog", { name: "导入技能包" })
    const fromEditor = editor.getByRole("button", { name: "导入技能包" })
    await editor.getByLabel("技能名称").fill("保留的草稿")
    await fromEditor.press("Enter")
    await expect(importer).toBeVisible()
    await verifyWidths(app, page, "choose")
    await page.keyboard.press("Escape")
    await expect(editor.getByLabel("技能名称")).toHaveValue("保留的草稿")
    await page.keyboard.press("Escape")
    await button("导入技能包").click()
    await importer.getByLabel("选择技能 ZIP").setInputFiles({ name:"bad.zip", mimeType:"application/zip", buffer:Buffer.from("bad") })
    await expect(importer.getByRole("alert")).toContainText("ZIP")
    await importer.getByLabel("选择技能文件夹").setInputFiles(folder)
    await expect(button("保存 2 项技能")).toBeEnabled()
    await importer.getByLabel("选择 任务拆解与排期").uncheck()
    await importer.getByRole("button", { name:/scripts\/audit.py/ }).press("Enter")
    await expect(importer.getByLabel("scripts/audit.py 文件内容")).toContainText("def compare(")
    await verifyWidths(app, page, "inspect")
    await button("保存 1 项技能").click()
    await button("完成").click()
    const copied = path.join(root,"store/home/skills")
    expect(await fs.readdir(copied)).toEqual(["evidence-budget"])
    await page.getByRole("button", { name:/论文出处与选句复核.*v1/ }).first().click()
    const returned = path.join(root, "审阅技能.zip")
    await app.evaluate(({ session }, target) => {
      session.defaultSession.once("will-download", (_event, item) => { item.setSavePath(target) })
    }, returned)
    await button("导出完整 ZIP").click()
    await expect.poll(() => fs.stat(returned).then(stat => stat.size).catch(() => 0)).toBeGreaterThan(500)
    await page.keyboard.press("Escape")
    await button("导入技能包").click()
    await importer.getByLabel("选择技能 ZIP").setInputFiles(returned)
    await expect(importer.getByText("已保存", { exact:true })).toBeVisible()
    await expect(button("保存 0 项技能")).toBeDisabled()
    await page.keyboard.press("Escape")
    await officePreview(app, page, root)
    expect(errors).toEqual([])
    console.log("OK: editor, bad ZIP recovery, two folders, selected script, ZIP round-trip, four widths")
  } finally {
    await app?.close().catch(() => undefined)
    await fs.rm(root, { recursive:true, force:true, maxRetries:5 })
  }
}

run().catch(error => { console.error(error); process.exitCode = 1 })
