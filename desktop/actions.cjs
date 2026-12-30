const { ipcMain, dialog, shell } = require("electron")
const { isApp } = require("./host.cjs")
const { randomUUID } = require("node:crypto")

function register(win, send, login, menu) {
  function handle(name, action) {
    ipcMain.handle(name, async (event, ...args) => {
      if (win.isDestroyed() || event.sender !== win.webContents ||
          event.senderFrame !== win.webContents.mainFrame || !isApp(event.senderFrame.url)) {
        return { error: "请从 Spur 主窗口操作。" }
      }
      try {
        return { value: await action(...args) }
      } catch (error) {
        return { error: error.message || "操作失败，请稍后重试。" }
      }
    })
  }

  handle("window:menu", menu)
  let signingIn = false
  handle("codex:login", async () => {
    if (signingIn) throw new Error("请先完成已打开的登录。")
    signingIn = true
    try {
      const result = await dialog.showMessageBox(win, {
        type: "question", title: "运行连接", message: "打开 Codex 登录窗口？",
        detail: "浏览器会打开官方登录页。请为 Spur 选择账号，完成后自动重新检查。更换账号会影响旧会话的接续。",
        buttons: ["取消", "继续登录"], defaultId: 0, cancelId: 0, noLink: true,
      })
      if (result.response !== 1) return false
      if ((await send({ op: "activity" })).active !== 0) throw new Error("请在当前任务完成后再登录。")
      return await login()
    } finally {
      signingIn = false
    }
  })

  async function skills(action, params = {}) {
    const result = await send({ op: "skills", action, ...params })
    if (result.error) throw new Error(result.error)
    return result.value
  }

  handle("skills:scan", () => skills("scan"))
  handle("skills:open", async slug => {
    const { directory } = await skills("open", { slug })
    if (await shell.openPath(directory)) throw new Error("未能打开技能目录，请检查文件夹。")
  })
  handle("skills:import", async () => {
    const pick = await dialog.showOpenDialog(win, {
      title: "选择包含 SKILL.md 的技能文件夹", buttonLabel: "复制到 Spur", properties: ["openDirectory"],
    })
    if (pick.canceled || !pick.filePaths[0]) return null
    return skills("import", { directory: pick.filePaths[0] })
  })
  handle("skills:copy", (key, slug) => skills("copy", { key, slug }))
  handle("skills:create", (slug, method) => skills("create", { slug, method }))
  handle("skills:starter", key => skills("starter", { key }))
  handle("skills:review", slug => skills("review", { slug }))
  handle("skills:save", (slug, checksum, previous) => skills("save", { slug, checksum, previous }))

  async function folders(action, params = {}) {
    const result = await send({ op: "folders", action, ...params })
    if (result.error) throw new Error(result.error)
    return result.value
  }

  // Keep the reviewed paths and fingerprints on the privileged side. The
  // renderer can return only a token, a purpose label and the selected names.
  const drafts = new Map()
  const roomPicks = new Map()
  win.webContents.on("did-start-navigation", (_event, details) => {
    if (!details.isSameDocument) {
      drafts.clear()
      roomPicks.clear()
    }
  })
  async function roomFolder(action, params) {
    const result = await send({ op: "room_folders", action, ...params })
    if (result.error) throw new Error(result.error)
    return result.value
  }
  handle("room:pick", async () => {
    const pick = await dialog.showOpenDialog(win, {
      title: "选择与成员共享的工作目录", buttonLabel: "选择目录", properties: ["openDirectory", "createDirectory"],
    })
    if (pick.canceled || !pick.filePaths[0]) return null
    const draft = await roomFolder("inspect", { directory: pick.filePaths[0] })
    const token = randomUUID()
    if (roomPicks.size >= 8) roomPicks.delete(roomPicks.keys().next().value)
    roomPicks.set(token, draft)
    return { path: draft.directory, token }
  })
  handle("room:discard", token => { roomPicks.delete(token) })
  async function applyPick(token, access, action, params) {
    const draft = roomPicks.get(token)
    if (!draft && (action === "create" || token !== null)) throw new Error("请重新选择工作目录。")
    if (!["read", "write"].includes(access)) throw new Error("请选择目录权限。")
    const value = await roomFolder(action, { ...params, draft, access })
    roomPicks.delete(token)
    return value
  }
  handle("room:create", (form, token, access) => applyPick(token, access, "create", { form }))
  handle("room:change", (key, revision, token, access, empty) =>
    applyPick(token, access, "change", { key, revision, empty: empty === true }))
  handle("room:open", async key => {
    const { directory } = await roomFolder("open", { key })
    if (await shell.openPath(directory)) throw new Error("无法打开工作目录，请检查文件夹。")
  })
  handle("folders:list", () => folders("list"))
  handle("folders:inspect", async (mode, key, previous) => {
    if (!["source", "delivery"].includes(mode)) throw new Error("请选择目录用途。")
    let directory
    if (previous) {
      const old = drafts.get(previous)
      if (!old || old.mode !== mode || old.key !== key) throw new Error("请重新选择目录。")
      directory = old.directory
    } else if (!key) {
      const read = mode === "source"
      const pick = await dialog.showOpenDialog(win, {
        title: read ? "选择材料目录，核对当前层的文件" : "选择只用于新建结果文件的目录",
        buttonLabel: read ? "核对目录" : "选择交付位置", properties: read ? ["openDirectory"] : ["openDirectory", "createDirectory"],
      })
      if (pick.canceled || !pick.filePaths[0]) return null
      directory = pick.filePaths[0]
    }
    const review = await folders("inspect", { directory, mode, key })
    if (review.mode !== mode) throw new Error("目录用途不符，请重新选择。")
    if (previous) drafts.delete(previous)
    if (drafts.size >= 8) drafts.delete(drafts.keys().next().value)
    const token = randomUUID()
    drafts.set(token, review)
    return { ...review, token }
  })
  handle("folders:discard", token => { drafts.delete(token) })
  handle("folders:confirm", async (token, label, chosen) => {
    const draft = drafts.get(token)
    if (!draft) throw new Error("目录预览已失效，请重新选择。")
    const result = await folders("confirm", { draft, label, chosen })
    drafts.delete(token)
    return result
  })
  handle("folders:revoke", key => folders("revoke", { key }))
  handle("folders:open", async key => {
    const { directory } = await folders("open", { key })
    if (await shell.openPath(directory)) throw new Error("无法打开目录，请检查文件夹。")
  })
}

module.exports = { register }
