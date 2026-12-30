const path = require("node:path")
const { launch } = require("../shell.cjs")
const { Backend, serviceOptions } = require("../host.cjs")
const base = process.env.SPUR_TEST_ROOT
if (!base || !path.isAbsolute(base)) throw new Error("An isolated test directory is required")

const start = Backend.prototype.start
Backend.prototype.start = function (...args) {
  globalThis.disconnectTestService = () => this.child.kill()
  return start.apply(this, args)
}

launch({
  ...serviceOptions(false),
  script: path.join(__dirname, "service.py"),
  args: [base],
  userData: base,
  hidden: true,
  login: async name => {
    globalThis.testSignIns = [...(globalThis.testSignIns || []), name]
    return true
  },
})
