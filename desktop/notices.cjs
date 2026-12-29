const { readFileSync, writeFileSync } = require("node:fs")
const path = require("node:path")

function changes(previous, next) {
  const labels = []
  if (next.decision > previous.decision) labels.push("有新请示")
  if (next.report > previous.report) labels.push("收到正式报告")
  if (next.problem > previous.problem) labels.push("有任务需要核对")
  if (next.reply > previous.reply) labels.push("收到新答复")
  return labels.join("，")
}

// The window may be throttled or hidden. Only the native process tracks changes.
// Don't replay old activity at startup, after opting in or after a disconnection.
function notifications(userData, read, focused, show) {
  const file = path.join(userData, "notifications.json")
  let enabled = false, generation = 0, last, polling = false, timer
  try {
    enabled = JSON.parse(readFileSync(file, "utf8")).enabled === true
  } catch {
    // No preference or unreadable local configuration defaults to off.
  }

  async function poll() {
    if (!enabled || polling) return
    const current = generation
    polling = true
    try {
      const next = await read()
      if (current !== generation) return
      const text = last && next && changes(last, next)
      last = next
      if (text && !focused()) show(text)
    } catch {
      last = undefined
    } finally {
      polling = false
    }
  }

  function stop() {
    clearInterval(timer)
    generation++
    last = undefined
  }

  function start() {
    stop()
    if (enabled) {
      void poll()
      timer = setInterval(poll, 5000)
    }
  }

  return {
    start, stop, poll,
    get enabled() { return enabled },
    set(value) {
      writeFileSync(file, JSON.stringify({ enabled: value }))
      enabled = value
      start()
    },
  }
}

module.exports = { changes, notifications }
