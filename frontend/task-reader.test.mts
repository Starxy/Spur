import assert from "node:assert/strict"
import { readFile } from "node:fs/promises"
import test from "node:test"
import { createTaskReader } from "./task-reader.mts"

const fixtures = new URL("../docs/examples/r17/", import.meta.url)
const ready = JSON.parse(await readFile(new URL("api/ready.json", fixtures), "utf8"))
const scope = { projectId: "R17", taskId: "T1", bearer: "synthetic-a" }

test("opening, refreshing and starting over use only authenticated task GETs", async () => {
  const calls: string[] = []
  const receive = async (url: string, init: RequestInit) => {
    calls.push(init.method + " " + url)
    assert.equal(new Headers(init.headers).get("Authorization"), "Bearer synthetic-a")
    assert.equal(init.body, undefined)
    assert.equal(init.cache, "no-store")
    assert.equal(init.credentials, "omit")
    assert.equal(init.redirect, "error")
    return Response.json(ready)
  }
  const first = createTaskReader(receive)
  await first.load(scope)
  await first.load(scope)
  const restarted = createTaskReader(receive)
  assert.deepEqual(restarted.getSnapshot(), { status: "idle" })
  await restarted.load(scope)
  assert.deepEqual(calls, Array(3).fill("GET /api/v1/projects/R17/tasks/T1"))
  const result = restarted.getSnapshot()
  assert.equal(result.status, "loaded")
  assert.equal(result.task.state, "Ready")
  assert.equal(result.task.coverage, null)
  assert.equal(result.task.candidateAvailable, false)
  assert.equal(result.task.reportAvailable, false)
  assert.ok(!JSON.stringify(result).includes(scope.bearer))
})

const coverage = JSON.parse(await readFile(new URL("reports/C1.json", fixtures), "utf8"))
const diagnosis = JSON.parse(await readFile(new URL("reports/diagnosis.json", fixtures), "utf8"))
const checked = {
  ...ready, revision: 3, generation: 1, state: "Waiting", waitingFor: ["diagnosis"], coverage,
}
const review = {
  ...checked, revision: 5, state: "Review", waitingFor: [], diagnosis,
  diagnosisTrace: {
    operationId: "op1", generation: 1, agent: "data", roleRevision: "data/v1",
    schema: "diagnosis/v1", executor: "synthetic", model: "stub",
    status: "candidate", reason: null, requests: 1,
    scope: {
      missingTotal: 1, missingSent: 1, missingOmitted: 0, logRev: "L1", lines: [3],
      truncated: false, omitted: { overlongLines: [], lineBudget: 0, count: 0 },
    },
    usage: { inputTokens: null, outputTokens: null, cost: null },
  },
}

test("only a delivered formal report exposes the judgment and links it to its originals", async () => {
  const report = {
    reportId: "R1", checkId: "C1", source: "program_and_member", deliveredAt: "2026-12-26T17:00:00+08:00",
    comparisonBlockedByCoverage: true, comparisonAutomaticallyApproved: false, computeRuns: 0,
    acceptance: {
      id: "A1", checker: "acceptance/v1", ruleRevision: "coverage/v1",
      checks: { coverage: "matched", items: [
        { id: "D04", status: "skip_recorded", expectedLine: 5, logLine: 3 },
      ], unassigned: 0 },
    },
    judgment: {
      id: "K1", author: "data", roleRevision: "data/v1", operationId: "op1", basis: ["C1", "L1"],
      observedAt: "2026-12-26T16:59:59+08:00", executor: "synthetic", model: "stub",
      scope: review.diagnosisTrace.scope, diagnosis,
    },
  }
  const replies = [
    { ...review, report },
    { ...checked, revision: 6, state: "Delivered", report, waitingFor: [] },
    { ...checked, revision: 6, waitingFor: ["acceptance_rejected"], acceptanceFailure: "invalid_citation" },
  ]
  const reader = createTaskReader(async () => Response.json(replies.shift()))
  for (const available of [false, true, false]) {
    await reader.load(scope)
    const current = reader.getSnapshot()
    assert.equal(current.status, "loaded")
    assert.equal(current.task.reportAvailable, available)
    assert.deepEqual(current.task.report, available ? report : null)
    assert.ok(!("diagnosis" in current.task))
    if (current.task.state === "Waiting") assert.equal(current.task.acceptanceFailure, "invalid_citation")
  }
})

test("C1, a visible review candidate and a formal report have distinct availability", async () => {
  const replies = [
    checked,
    { ...checked, revision: 4, state: "Reconcile", waitingFor: ["diagnosis_receipt"] },
    review,
    { ...checked, revision: 5, state: "Review", waitingFor: [] },
  ]
  const reader = createTaskReader(async () => Response.json(replies.shift()))
  for (const [state, candidate] of [
    ["Waiting", false], ["Reconcile", false], ["Review", true], ["Review", false],
  ] as const) {
    await reader.load(scope)
    const result = reader.getSnapshot()
    assert.equal(result.status, "loaded")
    assert.equal(result.task.state, state)
    assert.deepEqual(result.task.coverage, coverage)
    assert.equal(result.task.candidateAvailable, candidate)
    assert.equal(result.task.reportAvailable, false)
    if (state === "Reconcile") assert.deepEqual(result.task.waitingFor, ["diagnosis_receipt"])
  }
})

test("changing identity, project or task synchronously removes the previous task", async () => {
  const contexts = [
    scope,
    { ...scope, bearer: "synthetic-b" },
    { ...scope, bearer: "synthetic-b", projectId: "R18" },
    { ...scope, bearer: "synthetic-b", projectId: "R18", taskId: "T2" },
  ]
  const reader = createTaskReader(async (url, init) => {
    const selected = new Headers(init.headers).get("Authorization") === "Bearer synthetic-a" ? "a" : "b"
    const taskId = url.split("/").at(-1)
    return Response.json({ ...ready, taskId, question: selected + url })
  })
  const changes: string[] = []
  const stop = reader.subscribe(() => changes.push(reader.getSnapshot().status))
  for (const context of contexts) {
    const loading = reader.load(context)
    assert.deepEqual(reader.getSnapshot(), { status: "loading" })
    await loading
    const state = reader.getSnapshot()
    assert.equal(state.status, "loaded")
    assert.equal(state.task.question, context.bearer.at(-1) + "/api/v1/projects/"
      + context.projectId + "/tasks/" + context.taskId)
  }
  stop()
  reader.clear()
  assert.deepEqual(reader.getSnapshot(), { status: "idle" })
  assert.deepEqual(changes, Array(4).fill(["loading", "loaded"]).flat())
})

test("a revoked, hidden or expired read cannot expose cached task or response body", async () => {
  for (const status of [401, 403, 404]) {
    let allowed = true
    const reader = createTaskReader(async () => allowed ? Response.json(review)
      : Response.json({ code: "not_found", message: "untrusted", requestId: "r1" }, { status }))
    await reader.load(scope)
    assert.equal(reader.getSnapshot().status, "loaded")
    allowed = false
    await reader.load(scope)
    assert.deepEqual(reader.getSnapshot(), { status: "denied", httpStatus: status })
  }
})

test("background updates keep the same task mounted only for an unchanged reader scope", async () => {
  const again = Promise.withResolvers<Response>()
  let calls = 0
  const reader = createTaskReader(async () => {
    calls++
    if (calls === 2) return again.promise
    return calls === 4 ? new Response(null, { status: 403 }) : Response.json(ready)
  })
  const original = { ...scope }
  await reader.load(original)
  const pending = reader.refresh(original)
  assert.equal(reader.getSnapshot().status, "loaded")
  again.resolve(Response.json(checked))
  const result = await pending
  assert.equal(result?.status, "loaded")
  assert.equal(result.task.state, "Waiting")
  original.bearer = "another-student"
  const switched = reader.refresh(original)
  assert.deepEqual(reader.getSnapshot(), { status: "loading" })
  await switched
  await reader.refresh(original)
  assert.deepEqual(reader.getSnapshot(), { status: "denied", httpStatus: 403 })
})

test("a cancelled background update cannot hand back a report to a closed page", async () => {
  const reply = Promise.withResolvers<Response>()
  let count = 0
  const reader = createTaskReader(async () => ++count === 1 ? Response.json(ready) : reply.promise)
  await reader.load(scope)
  const result = reader.refresh(scope)
  reader.clear()
  reply.resolve(Response.json(ready))
  assert.equal(await result, undefined)
  assert.deepEqual(reader.getSnapshot(), { status: "idle" })
})

for (const status of [200, 401, 403, 404]) {
  test(`a late ${status} cannot overwrite a new context, revocation, refresh or logout`, async () => {
    for (const replacement of ["identity", "project", "task", "refresh", 401, 403, 404, "logout"]) {
      // A response already in transit can ignore cancellation.
      const pending = Promise.withResolvers<Response>()
      const next = { ...scope }
      if (replacement === "identity") next.bearer = "synthetic-b"
      if (replacement === "project") next.projectId = "R18"
      if (replacement === "task") next.taskId = "T2"
      let oldSignal: AbortSignal | undefined
      const reader = createTaskReader(async (_, init) => {
        if (!oldSignal) {
          oldSignal = init.signal ?? undefined
          return pending.promise
        }
        if (typeof replacement === "number") return new Response(null, { status: replacement })
        return Response.json({ ...review, taskId: next.taskId })
      })
      let notifications = 0
      reader.subscribe(() => notifications++)
      const late = reader.load(scope)
      if (replacement === "logout") reader.clear()
      else await reader.load(next)
      assert.ok(oldSignal?.aborted)
      const current = reader.getSnapshot()
      const count = notifications
      pending.resolve(status === 200 ? Response.json(ready) : new Response(null, { status }))
      await late
      assert.equal(reader.getSnapshot(), current)
      assert.equal(notifications, count)
    }
  })
}

test("late transport errors and pending JSON parsing cannot repopulate a cleared session", async () => {
  const first = Promise.withResolvers<Response>()
  const parsing = Promise.withResolvers<void>()
  const parsed = Promise.withResolvers<unknown>()
  class DelayedBody extends Response {
    override json() {
      parsing.resolve()
      return parsed.promise
    }
  }
  let request = 0
  const reader = createTaskReader(async () => ++request === 1 ? first.promise : new DelayedBody())
  const lateFailure = reader.load(scope)
  const lateBody = reader.load({ ...scope, bearer: "synthetic-b" })
  await parsing.promise
  reader.clear()
  first.reject(new Error("synthetic network failure"))
  parsed.resolve(review)
  await Promise.all([lateFailure, lateBody])
  assert.deepEqual(reader.getSnapshot(), { status: "idle" })
})

test("invalid task or project IDs cannot address any other resource", async () => {
  let calls = 0
  const reader = createTaskReader(async () => {
    calls++
    return Response.json(ready)
  })
  await reader.load(scope)
  for (const key of ["taskId", "projectId"]) {
    for (const value of ["", ".", "..", "t?other", "abc\n", "abc/extra", "a".repeat(65)]) {
      await reader.load({ ...scope, [key]: value })
      assert.deepEqual(reader.getSnapshot(), { status: "error" })
    }
  }
  await reader.load({ ...scope, bearer: "" })
  assert.deepEqual(reader.getSnapshot(), { status: "error" })
  assert.equal(calls, 1)
})

test("a failed GET or an unrelated task response does not display content or retry", async () => {
  const cases = [
    () => Response.json({ ...review, taskId: "T2" }),
    () => Response.json({ code: "unavailable", requestId: "r1" }, { status: 503 }),
    () => new Response("broken"),
    () => { throw new TypeError("unreachable") },
  ]
  for (const reply of cases) {
    let count = 0
    const reader = createTaskReader(async () => ++count === 1 ? Response.json(checked) : reply())
    await reader.load(scope)
    await reader.load(scope)
    assert.deepEqual(reader.getSnapshot(), { status: "error" })
    assert.equal(count, 2)
  }
})
