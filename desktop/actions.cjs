const { ipcMain, dialog, shell } = require("electron")
const { isApp } = require("./host.cjs")

function register(win, send) {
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
}

module.exports = { register }
