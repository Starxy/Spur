// Check synthetic imports in a private Electron profile without invoking any models.
const { _electron: electron } = require("../../frontend/node_modules/playwright")
const { expect } = require("../../frontend/node_modules/@playwright/test")
const path = require("node:path")
const os = require("node:os")
const fs = require("node:fs/promises")
const { execFileSync } = require("node:child_process")

async function codexPackage(app, page, root) {
  const group = path.join(root, "packages")
  const folder = path.join(group, "check-source")
  const links = []
  const labels = ["原文核查", "判断口径", "资料版本", "证据边界", "复核结果", "澄清问题", "未授权模块"]
  for (const [i, label] of labels.entries()) {
    const slug = "reading-review-" + (i + 1)
    const child = path.join(group, slug)
    await fs.mkdir(path.join(child, "agents"), { recursive: true })
    await fs.writeFile(path.join(child, "SKILL.md"),
      "---\nname: " + slug + "\ndescription: 核对给定的摘录和原文，保留条件与反例。\n---\nRead the text.")
    await fs.writeFile(path.join(child, "agents/openai.yaml"),
      "interface:\n  display_name: " + label + "\npolicy:\n  allow_implicit_invocation: false\n")
    links.push("[" + label + "](../" + slug + "/SKILL.md)")
  }
  await fs.mkdir(path.join(folder, "assets"), { recursive: true })
  await fs.mkdir(path.join(folder, "agents"))
  await fs.writeFile(path.join(folder, "SKILL.md"),
    "---\nname: check-source\ndescription: Check an excerpt.\n---\nRead first.\n" + links.join("\n"))
  await fs.writeFile(path.join(folder, "assets/icon.svg"),
    '<svg xmlns="http://www.w3.org/2000/svg"><title>合成图标</title></svg>')
  await fs.writeFile(path.join(folder, "agents/openai.yaml"),
    "interface:\n  display_name: 核对摘录\n  short_description: 对照摘录和原句\n" +
    "  icon_small: ./assets/icon.svg\n  default_prompt: 请用 $check-source 逐句复核。\n" +
    "policy:\n  allow_implicit_invocation: false\n")
  const button = name => page.getByRole("button", { name, exact: true })
  await button("导入技能包").click()
  const dialog = page.getByRole("dialog", { name: "导入技能包" })
  await dialog.getByLabel("选择技能文件夹").setInputFiles(group)
  await expect(dialog.getByLabel("选择 核对摘录")).toBeChecked()
  await dialog.getByRole("button", { name: /assets\/icon.svg/ }).click()
  await expect(dialog.getByLabel("assets/icon.svg 文件内容")).toContainText("<title>合成图标</title>")
  await expect(dialog.locator("pre svg")).toHaveCount(0)
  await button("保存 8 项技能").click()
  await button("完成").click()
  const row = page.locator(".skill-row").filter({ hasText: "核对摘录" })
  await expect(row).toContainText("对照摘录和原句")
  await expect(row).toContainText("需手动指定")
  await page.keyboard.press("Control+k")
  const quick = page.getByRole("combobox", { name: "查找会话、成员、材料或技能" })
  await quick.fill("$check-source")
  await expect(page.getByRole("listbox", { name: "查找结果" }).getByRole("option", { selected: true })).toContainText("核对摘录")
  await quick.press("Enter")
  await expect(page.getByRole("dialog", { name: "核对摘录" })).toContainText("逐句复核")
  await page.keyboard.press("Escape")
  const cid = await page.evaluate(async () => {
    const api = async (name, data) => {
      const res = await fetch("/api/" + name, {
        method: data ? "POST" : "GET", body: data && JSON.stringify(data),
        headers: { "X-Spur-Client": "v2", "Content-Type": "application/json" },
      })
      if (!res.ok) throw Error("setup: " + name + " " + await res.text())
      return res.json()
    }
    const skills = (await api("state")).skills.filter(s =>
      s.slug === "check-source" || /^reading-review-[1-6]$/.test(s.slug))
    const m = await api("members", { name: "文稿员", role: "校对", runtime: "codex",
      model: "gpt-6.2-sol", skills: skills.map(s => s.id) })
    return (await api("chats", { member_id: m.id })).id
  })
  await page.evaluate(id => location.hash = "chat/" + id, cid)
  await page.reload()
  const input = page.getByLabel("消息内容")
  await input.fill("请用 $摘录")
  const menu = page.getByRole("listbox", { name: "可选技能" })
  await expect(menu).toContainText("核对摘录")
  await expect(menu).toContainText("需手动指定")
  await input.press("Enter")
  await expect(input).toHaveValue("请用 $check-source ")
  const related = button("选择关联技能（6）")
  await related.press("Enter")
  const picker = page.getByRole("dialog", { name: "选择关联技能" })
  await expect(picker.getByRole("checkbox")).toHaveCount(6)
  await expect(picker).not.toContainText("未授权模块")
  await expect(button("插入 0 项")).toBeDisabled()
  await page.keyboard.press("Escape")
  await expect(related).toBeFocused()
  await expect(input).toHaveValue("请用 $check-source ")
  await related.click()
  await button("全选").press("Enter")
  await expect(button("插入 6 项")).toBeEnabled()
  await verifyWidths(app, page, "related")
  await button("清空选择").click()
  await picker.getByRole("checkbox", { name: /原文核查/ }).press("Space")
  await button("插入 1 项").press("Enter")
  await expect(input).toBeFocused()
  await expect(input).toHaveValue("请用 $check-source $reading-review-1 ")
  await button("选择关联技能（5）").click()
  await expect(picker).not.toContainText("原文核查")
  await button("全选").press("Enter")
  await button("插入 5 项").press("Enter")
  await expect(page.locator(".related-picker")).toHaveCount(0)
  const text = await input.inputValue()
  expect(text.match(/\$reading-review-\d/g).sort()).toEqual([1,2,3,4,5,6].map(n => "$reading-review-" + n))
  await input.fill("不要误识别 $check-source-other ")
  await expect(page.locator(".related-picker")).toHaveCount(0)
  console.log("OK: Codex metadata, SVG as text, command search, manual skill mention by display name")
}

async function officePreview(app, page, root) {
  const output = path.join(root, "outputs")
  await fs.mkdir(output)
  const backend = path.resolve(__dirname, "../../backend")
  execFileSync(path.join(backend, ".venv/Scripts/python.exe"),
    ["-B", "-S", "-X", "utf8", "-c", [
      "from tests.office_fixture import BOOK, DOC, archive",
      "from pathlib import Path",
      "import sys",
      "folder = Path(sys.argv[1])",
      "(folder / '核对台账.xlsx').write_bytes(archive(BOOK))",
      "(folder / '校样会纪要.docx').write_bytes(archive({'word/document.xml': DOC}))",
    ].join("\n"), output], { cwd: backend, windowsHide: true })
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
    await expect(doc.locator("pre")).toContainText(name.endsWith("xlsx") ? "001" : "004")
    await expect(doc.locator("pre")).toContainText(name.endsWith("xlsx") ? "原文" : "一段原话")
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
    for (const key of ["hypothesis-generation", "scientific-critical-thinking"]) {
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
    await button("工具与设置").click()
    await button("技能与工具").click()
    await expect(page.locator(".starter-grid article")).toHaveCount(11)
    await expect(button("添加 研究选题与思路发展")).toBeVisible()
    await expect(button("添加 研究想法评议")).toBeVisible()
    await expect(button("添加 科学证据评估")).toBeVisible()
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
    await importer.getByLabel("选择 科学证据评估").uncheck()
    await importer.getByRole("button", { name: /^假设生成/ }).press("Enter")
    await importer.getByRole("button", { name:/scripts\/validate_prediction_matrix.py/ }).press("Enter")
    await expect(importer.getByLabel("scripts/validate_prediction_matrix.py 文件内容")).toContainText("def validate_matrix(")
    await verifyWidths(app, page, "inspect")
    await button("保存 1 项技能").click()
    await button("完成").click()
    const copied = path.join(root,"store/home/skills")
    expect(await fs.readdir(copied)).toEqual(["hypothesis-generation"])
    await page.getByRole("button", { name:/假设生成.*v1/ }).first().click()
    const returned = path.join(root, "审阅技能.zip")
    await app.evaluate(({ session }, target) => {
      session.defaultSession.once("will-download", (_event, item) => { item.setSavePath(target) })
    }, returned)
    await button("导出完整 ZIP").click()
    await expect.poll(() => fs.stat(returned).then(stat => stat.size).catch(() => 0)).toBeGreaterThan(500)
    await page.keyboard.press("Escape")
    await page.getByRole("button", { name: /^当前技能/ }).click()
    await button("导入技能包").click()
    await importer.getByLabel("选择技能 ZIP").setInputFiles(returned)
    await expect(importer.getByText("已保存", { exact:true })).toBeVisible()
    await expect(button("保存 0 项技能")).toBeDisabled()
    await page.keyboard.press("Escape")
    await codexPackage(app, page, root)
    await officePreview(app, page, root)
    expect(errors).toEqual([])
    console.log("OK: editor, bad ZIP recovery, two folders, selected script, ZIP round-trip, four widths")
  } finally {
    await app?.close().catch(() => undefined)
    await fs.rm(root, { recursive:true, force:true, maxRetries:5 })
  }
}

run().catch(error => { console.error(error); process.exitCode = 1 })
