const path = require("node:path")
const { launch } = require("../shell.cjs")
const { serviceOptions } = require("../host.cjs")
const base = process.env.SPUR_TEST_ROOT
if (!base || !path.isAbsolute(base)) throw new Error("An isolated test directory is required")

launch({
  ...serviceOptions(false),
  script: path.join(__dirname, "service.py"),
  args: [base],
  userData: base,
  hidden: true,
  login: async () => true,
})
