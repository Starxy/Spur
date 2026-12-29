const { test } = require("node:test")
const assert = require("node:assert/strict")
const { mkdtemp, rm } = require("node:fs/promises")
const { tmpdir } = require("node:os")
const path = require("node:path")
const { setImmediate: tick } = require("node:timers/promises")
const { notifications } = require("../notices.cjs")

test("background notices are opt-in, aggregate only new work, and carry no private text", async t => {
  const temp = await mkdtemp(path.join(tmpdir(), "spur-notices-"))
  t.after(() => rm(temp, { recursive: true, force: true }))
  let state = { reply: "a", decision: 0, problem: "", report: 0 }, focused = false, checks = 0
  const shown = []
  function create() {
    const handler = notifications(temp, async () => {
      checks++
      if (!state) throw Error("offline")
      return state
    }, () => focused, text => shown.push(text))
    t.after(() => handler.stop())
    return handler
  }
  const first = create()
  first.start()
  await first.poll()
  assert.equal(checks, 0)
  first.set(true)
  await tick()
  assert.deepEqual(shown, [])
  state = { ...state, reply: "b", report: 4, decision: 2, name: "私人目录" }
  await first.poll()
  await first.poll()
  assert.deepEqual(shown, ["有新请示，收到正式报告，收到新答复"])
  focused = true
  state = { ...state, reply: "c" }
  await first.poll()
  focused = false
  await first.poll()
  state = null
  await first.poll()
  state = { reply: "d", decision: 2, problem: "", report: 5 }
  await first.poll()
  first.stop()
  const next = create()
  assert.ok(next.enabled)
  next.start()
  await tick()
  state = { ...state, problem: "e" }
  await next.poll()
  assert.deepEqual(shown, ["有新请示，收到正式报告，收到新答复", "有任务需要核对"])
  next.set(false)
  assert.ok(!create().enabled)
  const count = checks
  await next.poll()
  assert.equal(count, checks)
})
