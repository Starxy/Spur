import test from "node:test"
import assert from "node:assert/strict"
import { clientFor, HttpError, physicalLines, prepare } from "./src/api.mts"
import type { View } from "./task-reader.mts"

const files = {
  expected: new File(["id\nD01\n"], "E1.csv"),
  predictions: new File(["id,score\nD01,1\n"], "P1.csv"),
  log: new File(["ok\n"], "L1.txt"),
}

test("manual retry after a lost receipt uses the same three upload keys and analysis key", async () => {
  const submitted = prepare("范围齐了吗？", files)
  const calls: string[] = []
  const api = clientFor("test-secret", async (url, options) => {
    const headers = new Headers(options.headers)
    assert.equal(headers.get("Authorization"), "Bearer test-secret")
    assert.equal(options.method, "POST")
    assert.equal(options.redirect, "error")
    assert.equal(options.credentials, "omit")
    assert.ok(!url.includes("test-secret"))
    calls.push(headers.get("Idempotency-Key")!)
    if (url.endsWith("/artifacts")) {
      const form = options.body as FormData
      const kind = form.get("kind") as keyof typeof files
      assert.equal(await (form.get("file") as File).text(), await files[kind].text())
      return Response.json({ kind, rev: kind + "-1" }, { status: 201 })
    }
    assert.equal(url, "/api/v1/projects/R17/analyses")
    assert.deepEqual(JSON.parse(String(options.body)), {
      kind: "coverage_diagnosis", question: "范围齐了吗？",
      inputs: { expected: "expected-1", predictions: "predictions-1", log: "log-1" },
    })
    if (calls.length === 4) throw new TypeError("disconnected")
    return Response.json({ taskId: "T1", statusUrl: "/api/v1/projects/R17/tasks/T1" }, { status: 202 })
  })
  await assert.rejects(api.submit(submitted))
  assert.equal(calls.length, 4)
  assert.equal(await api.submit(submitted), "T1")
  assert.equal(new Set(calls).size, 4)
  assert.deepEqual(calls.slice(0, 4), calls.slice(4))
  assert.notEqual(prepare(submitted.question, files).key, submitted.key)
})

test("source text uses the original physical line numbers and guarded download path", async () => {
  const bytes = new TextEncoder().encode("\ufeffA\r\nB\u2028C\n\nD04 skipped: input missing\n")
  const calls: string[] = []
  const api = clientFor("test", async (url, init) => {
    calls.push(init.method + " " + url)
    assert.equal(init.cache, "no-store")
    return new Response(bytes, { headers: { "Content-Type": "application/octet-stream" } })
  })
  const original = await api.original("L1")
  assert.deepEqual(new Uint8Array(original), bytes)
  assert.deepEqual(physicalLines(original), ["A", "B\u2028C", "", "D04 skipped: input missing"])
  for (const bad of [".", "..", "A/a", "A?source", "1#"]) await assert.rejects(api.original(bad))
  assert.deepEqual(calls, ["GET /api/v1/projects/R17/artifacts/L1/content"])
})

test("an explicit approval binds revision and lines, without sending the raw log or retrying", async () => {
  const task = {
    taskId: "T1", generation: 1, revision: 3, inputs: { log: "L1" },
    state: "Waiting", coverage: { passed: false }, waitingFor: ["diagnosis"],
  } as View
  let calls = 0
  const api = clientFor("test", async (url, init) => {
    calls++
    assert.equal(url, "/api/v1/projects/R17/tasks/T1/diagnosis")
    assert.deepEqual(JSON.parse(String(init.body)), {
      first: 3, last: 3, logRev: "L1", revision: 3, generation: 1, consent: "one_local_request",
    })
    return new Response(null, { status: 409 })
  })
  await assert.rejects(api.diagnose({ ...task, state: "Reconcile" }, 3, 3))
  await assert.rejects(api.diagnose(task, 1, 33))
  await assert.rejects(api.diagnose(task, 3, 3), HttpError)
  assert.equal(calls, 1)
})

test("a network diagnosis confirms the displayed destination without sending its address or a model key", async () => {
  const modelBinding = "e".repeat(64)
  const task = {
    taskId: "T1", generation: 1, revision: 3, inputs: { log: "L1" },
    state: "Waiting", coverage: { passed: false }, waitingFor: ["diagnosis"],
    diagnosisModel: { model: "fixture", modelUrl: "https://example.invalid/v1", modelBinding },
  } as View
  const api = clientFor("workbench", async (url, init) => {
    assert.equal(url, "/api/v1/projects/R17/tasks/T1/diagnosis")
    assert.deepEqual(JSON.parse(String(init.body)), {
      first: 3, last: 3, logRev: "L1", revision: 3, generation: 1, consent: "one_model_request", modelBinding,
    })
    return Response.json({ taskId: "T1" }, { status: 202 })
  })
  await api.diagnose(task, 3, 3)
})
