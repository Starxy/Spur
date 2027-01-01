// Exercise the actual portable folder. No development PATH, personal profile
// or personal provider executables. DevTools transport exists only for this test.
import assert from "node:assert/strict"
import { execFileSync, spawn } from "node:child_process"
import { once } from "node:events"
import { cp, mkdir, mkdtemp, readFile, realpath, rm, stat, writeFile } from "node:fs/promises"
import { tmpdir } from "node:os"
import { join, resolve } from "node:path"
import { setTimeout as pause } from "node:timers/promises"
import { getCurrentFuseWire, FuseV1Options as Fuse, FuseState } from "@electron/fuses"
import { chromium } from "../../frontend/node_modules/playwright/index.mjs"
import pkg from "../package.json" with { type: "json" }

// Windows runners can expose TEMP as an 8.3 alias. The service requires a canonical profile path.
const base = await mkdtemp(join(await realpath(tmpdir()), "spur-release-"))
const distribution = join(base, "桌面 版")
const folder = join(distribution, "desktop/release", pkg.version, "Spur-win32-x64")
const profile = join(base, "profile")
const data = join(profile, "SpurV2")
const session = join(data, "window")
const executable = join(folder, "Spur.exe")
const provider = process.argv.includes("--codex") ? "codex" : "agy"
const { SYSTEMDRIVE, SYSTEMROOT, WINDIR, COMSPEC, PATHEXT } = process.env
const env = {
  SYSTEMDRIVE, SYSTEMROOT, WINDIR, COMSPEC, PATHEXT, PATH: join(SYSTEMROOT, "System32"),
  USERPROFILE: profile, HOME: profile, APPDATA: profile, LOCALAPPDATA: profile, TEMP: base, TMP: base,
}

function start(...args) {
  const proc = spawn(executable, args, {
    cwd: base, env, windowsHide: true, stdio: ["ignore", "ignore", "pipe"],
  })
  proc.stderr.on("data", data => { proc.diagnostics = ((proc.diagnostics || "") + data.toString()).slice(-1800) })
  return proc
}

async function check(proc, condition) {
  for (let n = 0; n < 160; n++) {
    if (proc.exitCode !== null) throw Error("Unexpected exit " + proc.exitCode + "\n" + proc.diagnostics)
    const result = await condition()
    if (result) return result
    await pause(125)
  }
  throw Error("Timed out waiting for " + condition + "\n" + proc.diagnostics)
}

async function connect(page, proc) {
  const welcome = page.getByRole("heading", { name: "欢迎使用 Spur" })
  const begin = page.getByRole("button", { name: "开始使用" })
  await welcome.waitFor()
  await page.getByRole("link", { name: "Codex 安装指南" }).waitFor()
  await page.getByRole("link", { name: "Antigravity 安装指南" }).waitFor()
  assert(await begin.isDisabled())
  const fixture = join(base, "provider.exe")
  execFileSync(join(SYSTEMROOT, "Microsoft.NET/Framework64/v4.0.30319/csc.exe"), [
    "/nologo", "/reference:System.Web.Extensions.dll", "/out:" + fixture, join(import.meta.dirname, "Provider.cs"),
  ], { cwd: base, windowsHide: true })
  await writeFile(join(profile, "spur-test-profile"), "yes", { flag: "wx" })
  for (const [name, path] of [["codex", "Programs/OpenAI/Codex/bin"], ["agy", "agy/bin"]]) {
    await mkdir(join(profile, path), { recursive: true })
    await cp(fixture, join(profile, path, name + ".exe"))
  }
  await page.getByRole("button", { name: "重新检测" }).click()
  const login = name => page.getByRole("button", { name: name === "codex" ? "使用 ChatGPT 登录" : "使用 Google 登录" })
  await login("codex").waitFor()
  await login("agy").waitFor()
  await writeFile(join(profile, "hold"), "yes", { flag: "wx" })
  await login(provider).click()
  await check(proc, () => stat(join(profile, "waiting")).catch(() => null))
  await page.getByRole("button", { name: "取消登录" }).click()
  await login(provider).waitFor()
  assert(await begin.isDisabled())
  await rm(join(profile, "hold"))
  await login(provider).click()
  await page.getByText(/已连接，\d+ 个模型可用/).waitFor()
  await begin.click()
  await welcome.waitFor({ state: "hidden" })
  console.log("OK: no CLI, live install discovery, cancel, sign in and start with only " + provider)
}

async function verifyTeam(page, restart) {
  const state = () => page.evaluate(async () => (await fetch("/api/state", { headers: { "X-Spur-Client": "v2" } })).json())
  const first = await state()
  assert(!first.setup_required)
  assert.equal(first.members.length, 4)
  assert.equal(first.rooms.length, restart ? 1 : 0)
  assert.equal(first.materials.length, 0)
  assert.equal(first.chats.length, 0)
  assert.deepEqual(first.members.map(m => m.role), ["研究主持", "假设构想", "证据溯源", "反例评议"])
  assert(first.members.every(m => m.runtime === provider && m.model === "account-" + provider && m.environment === "standard"))
  assert.equal(await page.locator(".first-connection").count(), 0)
  await page.keyboard.press("Control+,")
  const dialog = page.getByRole("dialog", { name: "运行连接" })
  if (!restart) {
    const other = provider === "agy" ? "使用 ChatGPT 登录" : "使用 Google 登录"
    await dialog.getByRole("button", { name: other }).click()
  }
  await dialog.getByText(/已连接，\d+ 个模型可用/).nth(1).waitFor()
  assert.deepEqual((await state()).runtimes.agy.models.map(m => m.id).sort(), ["account-agy", "other"])
  await page.keyboard.press("Escape")
  await dialog.waitFor({ state: "hidden" })
  assert.deepEqual((await state()).members, first.members)
  assert.equal(await readFile(join(profile, "test-login"), "utf8"), "ok")
  assert.equal(await readFile(join(data, "codex-profile", "test-login"), "utf8"), "ok")
  await assert.rejects(stat(join(profile, "unexpected-request")), { code: "ENOENT" })
}

async function verify(restart) {
  const portFile = join(session, "DevToolsActivePort")
  await rm(portFile, { force: true })
  const proc = start("--background", "--remote-debugging-port=0")
  const closed = once(proc, "exit")
  try {
    const port = await check(proc, async () => {
      const file = await readFile(portFile, "utf8").catch(() => "")
      return parseInt(file.split("\n")[0], 10)
    })
    const browser = await chromium.connectOverCDP("http://127.0.0.1:" + port, { timeout: 8000 })
    const page = await check(proc, async () => browser.contexts()[0].pages().find(p => p.url().split("#")[0] === "spur://desk/"))
    page.setDefaultTimeout(10000)
    if (!restart) await connect(page, proc)
    await page.getByRole("heading", { name: "工作台", exact: true }).waitFor()
    await page.locator(".window-brand img").evaluate(image => image.decode())
    await verifyTeam(page, restart)
    if (!restart) {
      await page.getByText("从第一个课题开始").waitFor()
      await page.getByRole("button", { name: "新建课题", exact: true }).click()
      const form = page.getByRole("dialog", { name: "新建课题" })
      await form.getByLabel("课题名称").fill("读书讨论")
      await form.getByLabel("课题目标").fill("比较两项解释")
      await form.getByRole("button", { name: "邀请评议团队" }).click()
      await form.getByRole("button", { name: "创建课题" }).click()
    } else {
      await page.getByRole("link", { name: "进入课题 · 读书讨论" }).press("Enter")
    }
    await page.getByRole("heading", { name: "读书讨论" }).waitFor()
    assert.equal(await page.locator(".plan-item").count(), 0)
    assert.doesNotMatch(await page.locator(".room").innerText(), /研究进度|研究阶段|组会|SciKG/)
    await page.getByLabel("群消息内容").waitFor()
    assert.equal(await page.getByLabel("点名成员").locator("option:checked").textContent(), "沈言")
    const choose = page.getByRole("button", { name: "工作目录", exact: true })
    await choose.press("Enter")
    const directory = page.getByRole("dialog", { name: "工作目录" })
    await directory.waitFor()
    const path = await directory.locator(".directory-path").innerText()
    const parent = join(profile, ".spur", "projects")
    assert.equal(resolve(path, ".."), parent)
    assert.ok((await stat(path)).isDirectory())
    const memo = join(path, "核对记录.md")
    if (!restart) await writeFile(memo, "独立目录，原件由研究者管理。", { flag: "wx" })
    assert.equal(await readFile(memo, "utf8"), "独立目录，原件由研究者管理。")
    assert.equal(await directory.getByRole("button", { name: "可修改" }).getAttribute("aria-pressed"), "true")
    await page.keyboard.press("Escape")
    await directory.waitFor({ state: "hidden" })
    assert.ok(await choose.evaluate(el => el === document.activeElement))
    const compose = page.getByLabel("群消息内容")
    await compose.fill("请核对 #核对记录")
    await page.getByRole("option", { name: /核对记录\.md/ }).waitFor()
    await compose.press("Enter")
    assert.equal(await compose.inputValue(), "请核对 #「核对记录.md」 ")
    await compose.fill("")
    const fontLoaded = await page.evaluate(async () => (await document.fonts.load('16px "Manrope Variable"', "Spur")).length)
    assert.ok(fontLoaded > 0)
    const counts = await page.evaluate(async () => {
      const options = { headers: { "X-Spur-Client": "v2" } }
      const s = await (await fetch("/api/state", options)).json()
      const room = await (await fetch("/api/rooms/" + s.rooms[0].id, options)).json()
      return [s.members.map(m => m.name).sort(), s.rooms.length, s.materials.length, s.chats.length, room.posts.length,
        s.skills.filter(k => k.category === "general").length, s.skills.filter(k => k.category === "research").length]
    })
    assert.deepEqual(counts, [["沈言", "许澄", "林溪", "周衡"].sort(), 1, 0, 0, 0, 0, 11])
    const kind = page.getByLabel("消息类型")
    await kind.selectOption("panel")
    await page.getByRole("button", { name: "选择评议人" }).waitFor()
    assert.equal(await page.getByLabel("工作模式").count(), 0)
    assert.match(await page.locator(".group-zone").innerText(), /仅附共同材料（0 份）/)
    await kind.selectOption("message")
    const launch = page.getByRole("button", { name: "自主研究", exact: true })
    await launch.press("Enter")
    const study = page.getByRole("dialog", { name: "自主研究", exact: true })
    await study.waitFor()
    assert.match(await study.getByLabel("研究问题", { exact: true }).inputValue(), /比较两项解释/)
    assert.equal(await study.locator("textarea").count(), 1)
    await page.keyboard.press("Escape")
    await study.waitFor({ state: "hidden" })
    assert.ok(await launch.evaluate(el => el === document.activeElement))
    await page.getByRole("button", { name: "研究记忆", exact: true }).click()
    assert.equal(await page.locator(".memory-row").count(), 0)
    await page.keyboard.press("Escape")
    const library = await page.evaluate(async () => {
      const { value } = await window.spur.scanSkills()
      return value.items.filter(i => i.state === "same").length
    })
    assert.equal(library, 11)
    assert.deepEqual(await page.evaluate(() => [typeof process, typeof require, typeof window.spur]), ["undefined", "undefined", "object"])
    const state = JSON.parse(await readFile(join(data, "server.json"), "utf-8"))
    assert.equal(state.desktop, true)
    assert.equal(state.port, undefined)
    if (!restart) {
      const other = start("--background")
      const [code] = await once(other, "exit", { signal: AbortSignal.timeout(12000) })
      assert.equal(code, 0)
      assert.equal(JSON.parse(await readFile(join(data, "server.json"), "utf8")).instance, state.instance)
      await stat(join(profile, ".spur/skills/scientific-brainstorming/scripts/session_scaffold.py"))
    }
    const review = await page.evaluate(() => window.spur.reviewSkill("hypothesis-generation"))
    assert.equal(review.value.count, 28)
    assert.equal(review.value.state, "same")
    await stat(join(profile, ".spur/skills/hypothesis-generation/scripts/validate_prediction_matrix.py"))
    await stat(join(profile, ".spur/skills/nature-shared/core/paper-type-taxonomy.md"))
    await browser.close()
    if (restart) {
      const ps = join(SYSTEMROOT, "System32/WindowsPowerShell/v1.0/powershell.exe")
      const command = (...options) => execFileSync(ps,
        ["-NoProfile", "-NonInteractive", "-File", join(distribution, "Start-SpurV2.ps1"), ...options],
        { cwd: base, env, timeout: 60000, windowsHide: true })
      command("-Status")
      command("-Background")
      // A worktree launch must not reuse this window or stop the ordinary instance.
      const workbench = join(distribution, "local", "workbench")
      const info = join(workbench, "server.json")
      command("-Isolated", "-Background")
      try {
        const isolated = await check(proc, () => readFile(info, "utf8").catch(() => ""))
        assert.notEqual(JSON.parse(isolated).instance, state.instance)
        command("-Isolated", "-Status")
        await stat(join(workbench, "workbench.sqlite3"))
        await stat(join(workbench, "home/skills/ccf-idea-optimizer/SKILL.md"))
      } finally {
        command("-Isolated", "-Stop")
      }
      await check(proc, () => stat(info).then(() => false, err => err.code === "ENOENT"))
      assert.equal(JSON.parse(await readFile(join(data, "server.json"), "utf8")).instance, state.instance)
      command("-Stop")
    } else {
      const quit = start("--quit")
      const [code] = await once(quit, "exit", { signal: AbortSignal.timeout(10000) })
      assert.equal(code, 0)
    }
    // Start the shutdown deadline only after the isolated workbench and launcher checks.
    if (proc.exitCode === null) await once(proc, "exit", { signal: AbortSignal.timeout(20000) })
    const [status] = await closed
    assert.equal(status, 0)
    await assert.rejects(stat(join(data, "server.json")), { code: "ENOENT" })
  } finally {
    if (proc.exitCode === null) proc.kill()
    await closed
  }
}

try {
  await mkdir(profile)
  const release = resolve(import.meta.dirname, "../release")
  if (process.argv.includes("--archive")) {
    const archive = join(release, "Spur-" + pkg.version + "-win-x64.zip")
    await mkdir(resolve(folder, ".."), { recursive: true })
    execFileSync(join(release, pkg.version, "Spur-win32-x64/resources/service/python.exe"),
      ["-I", "-B", "-m", "zipfile", "-e", archive, resolve(folder, "..")], { windowsHide: true })
  } else {
    await cp(join(release, pkg.version, "Spur-win32-x64"), folder, { recursive: true })
  }
  for (const name of ["快速上手.md", "开放讨论与技能.md"]) {
    const content = await readFile(join(folder, name), "utf8")
    const links = [...content.matchAll(/\]\(([^)]+)\)/g)].map(m => m[1])
      .filter(url => !url.startsWith("https://") && !url.startsWith("#"))
    assert(links.length > 0)
    for (const link of links) {
      assert(!link.includes(".."), "Guide points outside the release: " + link)
      assert((await stat(join(folder, link.split("#")[0]))).isFile())
    }
  }
  assert.equal(JSON.parse(await readFile(join(folder, "Spur-build.json"), "utf8")).version, pkg.version)
  await cp(resolve(import.meta.dirname, "../package.json"), join(distribution, "desktop/package.json"))
  await cp(resolve(import.meta.dirname, "../../Start-SpurV2.ps1"), join(distribution, "Start-SpurV2.ps1"))
  const wire = await getCurrentFuseWire(executable)
  assert.equal(wire[Fuse.EnableEmbeddedAsarIntegrityValidation], FuseState.ENABLE)
  assert.equal(wire[Fuse.OnlyLoadAppFromAsar], FuseState.ENABLE)
  assert.equal(wire[Fuse.RunAsNode], FuseState.DISABLE)
  await verify(false)
  await verify(true)
  console.log("OK: relocated Windows build, isolated runtime, default recipient, persistent project folder and file picker, one instance, skill files, shutdown and restart")
} finally {
  await rm(base, { recursive: true, force: true, maxRetries: 8, retryDelay: 220 })
}
