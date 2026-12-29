const { app } = require("electron")
const { launch } = require("./shell.cjs")
const { serviceOptions } = require("./host.cjs")

launch(serviceOptions(app.isPackaged, process.resourcesPath))
