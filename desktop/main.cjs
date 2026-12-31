const { app } = require("electron")
const path = require("node:path")
const { launch } = require("./shell.cjs")
const { serviceOptions } = require("./host.cjs")

launch({
  ...serviceOptions(app.isPackaged, process.resourcesPath),
  userData: process.env.SPUR_WORKSPACE
    ? path.join(process.env.SPUR_WORKSPACE, "window")
    : process.env.LOCALAPPDATA && path.join(process.env.LOCALAPPDATA, "SpurV2", "window"),
  background: app.commandLine.hasSwitch("background"),
  quit: app.commandLine.hasSwitch("quit"),
})
