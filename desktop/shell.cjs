const { app, BrowserWindow, Menu, Tray, dialog, protocol, session, shell } = require("electron")
const path = require("node:path")
const { Backend, route, isApp, externalLink, ROOT } = require("./host.cjs")
const { register } = require("./actions.cjs")
const { notifications } = require("./notices.cjs")

protocol.registerSchemesAsPrivileged([{
  scheme: "spur", privileges: { standard: true, secure: true, supportFetchAPI: true },
}])

async function openLink(url) {
  const target = externalLink(url)
  if (!target) return
  const result = await dialog.showMessageBox({
    type: "question", title: "打开外部链接", message: "用默认浏览器访问 " + target.hostname + "？",
    detail: target.href, buttons: ["取消", "打开链接"], cancelId: 0, defaultId: 0, noLink: true,
  })
  if (result.response === 1) await shell.openExternal(target.href)
}

function secureWindow(win, quit) {
  const page = win.webContents
  page.on("will-navigate", (event, url) => {
    if (!isApp(url)) event.preventDefault()
  })
  page.on("will-attach-webview", event => event.preventDefault())
  page.setWindowOpenHandler(({ url }) => {
    void openLink(url).catch(() => dialog.showErrorBox("Spur", "无法打开这个链接。"))
    return { action: "deny" }
  })
  page.on("before-input-event", (event, key) => {
    if (key.type !== "keyDown" || !key.control || key.alt || key.shift) return
    const letter = key.key.toLowerCase()
    if (letter !== "w" && letter !== "q") return
    event.preventDefault()
    if (letter === "w") win.close()
    else void quit()
  })
}

function launch(options) {
  app.setName("Spur")
  app.setAppUserModelId("ai.spur.desktop")
  if (options.userData) app.setPath("userData", options.userData)
  // The second launch can show the existing window or request a graceful quit.
  // Never take over a web service just because -Stop was used.
  const command = options.quit ? "quit" : options.background ? "background" : "show"
  if (!app.requestSingleInstanceLock({ command }) || options.quit) {
    app.quit()
    return
  }

  let main, tray, service, notices
  let exiting = false, confirming = false, restoring = false
  const icon = path.join(__dirname, "spur.ico")

  function show() {
    if (!main || main.isDestroyed()) return
    if (main.isMinimized()) main.restore()
    main.show()
    main.focus()
  }

  async function connect() {
    let takeover
    while (!exiting) {
      service = new Backend(options, recover)
      const reply = await service.start(takeover)
      if (reply.event === "ready") return true
      await service.close()
      const working = reply.active > 0
      const { response } = await dialog.showMessageBox({
        type: "question", title: "Spur", noLink: true, cancelId: 0, defaultId: 0,
        message: working ? "网页后台还有 " + reply.active + " 条任务" : "从网页版切换到桌面版？",
        detail: working
          ? "任务会继续在原后台进行。完成后再试，或者先回网页版处理。"
          : "请先保存网页中未发的草稿。切换会停止本机网页后台，再由桌面版接手原来的成员、会话和材料。",
        buttons: ["暂不切换", working ? "重新检查" : "切换到桌面版"],
      })
      if (response !== 1) return false
      takeover = working ? undefined : reply.instance
    }
    return false
  }

  async function recover() {
    if (exiting || restoring) return
    restoring = true
    notices?.stop()
    try {
      while (!exiting) {
        const { response } = await dialog.showMessageBox({
          type: "warning", title: "Spur", message: "本机后台已断开", noLink: true,
          detail: "重新连接时会保留当前窗口。请先查看工作记录，确认上一条消息是否已送达。",
          buttons: ["重新连接", "退出应用"], defaultId: 0, cancelId: 1,
        })
        if (response !== 0) break
        try {
          if (await connect()) {
            notices?.start()
            main?.webContents.send("spur:reconnected")
            return
          }
          break
        } catch (error) {
          dialog.showErrorBox("未能重新连接", error.message)
        }
      }
      await quit(false)
    } finally {
      restoring = false
    }
  }

  async function quit(check = true) {
    if (exiting || confirming) return
    confirming = true
    try {
      if (check && service) {
        const count = await service.send({ op: "activity" }).then(r => r.active).catch(() => undefined)
        if (count !== 0) {
          const { response } = await dialog.showMessageBox({
            type: "warning", title: "退出 Spur", noLink: true, cancelId: 0, defaultId: 0,
            message: count ? "还有 " + count + " 条任务在排队或运行" : "暂时无法核对后台任务",
            detail: "退出可能中断已发送的任务。选择留在托盘可以继续工作，随时从托盘返回。",
            buttons: ["留在托盘", "退出应用"],
          })
          if (response !== 1) {
            main?.hide()
            return
          }
        }
      }
      exiting = true
      notices?.stop()
      main?.hide()
      tray?.setToolTip("Spur · 正在退出")
      await service?.close()
      tray?.destroy()
      app.quit()
    } finally {
      confirming = false
    }
  }

  app.on("before-quit", event => {
    if (!exiting) {
      event.preventDefault()
      void quit()
    }
  })
  let openWhenReady = !options.background && !options.hidden
  app.on("second-instance", (_event, _args, _cwd, extra) => {
    if (extra?.command === "quit") {
      void quit()
    } else if (extra?.command !== "background") {
      openWhenReady = true
      show()
    }
  })
  app.on("activate", show)

  async function start() {
    Menu.setApplicationMenu(null)
    if (!(await connect()) || exiting) return quit(false)
    const local = session.defaultSession
    local.setPermissionCheckHandler(() => false)
    local.setPermissionRequestHandler((_contents, _permission, callback) => callback(false))
    local.on("will-download", (event, item, page) => {
      if (page !== main?.webContents || !item.getURL().startsWith("blob:spur://desk/")) {
        event.preventDefault()
        return
      }
      item.setSaveDialogOptions({ title: "将文件保存到本机" })
    })
    protocol.handle("spur", req => route(req, options.ui, msg => service.send(msg)))
    main = new BrowserWindow({
      width: 1320, height: 864, minWidth: 320, minHeight: 520, backgroundColor: "#fcfcfd",
      title: "Spur", show: false, icon, autoHideMenuBar: true,
      titleBarStyle: "hidden", titleBarOverlay: { color: "#f6f8fa", symbolColor: "#374151", height: 40 },
      webPreferences: {
        preload: path.join(__dirname, "preload.cjs"),
        backgroundThrottling: !options.hidden,
        contextIsolation: true, nodeIntegration: false, sandbox: true,
        webSecurity: true, devTools: !app.isPackaged, webviewTag: false,
      },
    })
    secureWindow(main, quit)
    main.on("close", event => {
      if (!exiting) {
        event.preventDefault()
        main.hide()
      }
    })
    tray = new Tray(icon)
    tray.setToolTip("Spur · 科研团队工作台")
    tray.on("click", show)
    tray.on("balloon-click", show)
    notices = notifications(app.getPath("userData"),
      () => service.send({ op: "notices" }).then(msg => msg.value),
      () => main.isFocused() && main.isVisible() && !main.isMinimized(),
      text => tray.displayBalloon({ icon, title: "Spur", content: text, noSound: true, respectQuietTime: true }))
    notices.start()
    function menu(inTray) {
      return Menu.buildFromTemplate([
        inTray ? { label: "打开 Spur", click: show }
          : { label: "最小化到托盘", accelerator: "Ctrl+W", click: () => main.hide() },
        {
          label: "后台答复与待办提醒", type: "checkbox", checked: notices.enabled,
          click(item) {
            try {
              notices.set(item.checked)
              if (!notices.enabled) tray.removeBalloon()
            } catch {
              dialog.showErrorBox("Spur", "无法保存提醒设置，请检查工作台目录。")
            }
            tray.setContextMenu(menu(true))
          },
        },
        { type: "separator" },
        { label: "退出应用", accelerator: "Ctrl+Q", click: () => void quit() },
      ])
    }
    tray.setContextMenu(menu(true))
    register(main, msg => service.send(msg), options.login || (name => service.login(name)), () => {
      menu(false).popup({ window: main })
    })
    await main.loadURL(ROOT)
    if (openWhenReady) show()
  }
  app.whenReady().then(start).catch(async error => {
    if (options.hidden) console.error(error)
    else dialog.showErrorBox("Spur 未能启动", error.message)
    await quit(false)
  })
}

module.exports = { launch }
