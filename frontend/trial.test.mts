import assert from "node:assert/strict"
import test from "node:test"
import { brief, finding, reviewQuestion, type Run, type Turn } from "./src/research/trial.mts"

function trial(): Run {
  return {
    id: "trial1", version: 2, state: "ready", question: "哪些记录要回查？", minimum: 44,
    expected: 48, protocol: "short_answers/v1", at: "2026-12-26T02:00:00Z",
    decision: null, turns: [], followUp: null,
    summary: { below: [2], parsed: 132, conflicts: [], meetsMinimum: false },
    checks: ["直接组", "示例组", "分步组"].map((name, position) => ({
      name, position, taskId: "task" + position, version: 1, revision: 3, state: "Delivered",
      inputs: { expected: "list", log: "log", predictions: "export" + position },
      reportId: "report" + position, waitingFor: [], change: null,
      result: { covered: 48, parsed: [45, 44, 43][position], failed: [], issue: null },
    })),
  }
}

test("a brief distinguishes a stopped assignment from a finding and keeps the original assignee", () => {
  const run = trial()
  const request: Turn = {
    version: 2, step: 1, actor: "lead", name: "知远", role: "负责人", avatar: "jade",
    status: "done", tool: "counts", observation: {}, question: "先查哪些题？", model: "local",
    operationId: "op1", requests: 1, inputTokens: 20, outputTokens: 15, at: run.at,
    answer: { action: "rows", evidence: "counts", text: "请查失败原行。" },
  }
  run.turns = [request, { ...request, actor: "data", step: 2, operationId: "op2",
    status: "stopped", tool: "rows", answer: null, requests: 0 }]
  run.state = "closed"
  run.decision = { choice: "follow_up", at: run.at, cardId: "followUp",
    assignment: { owner: "data", name: "小数", title: "回查分步组的 5 道原答" } }
  const text = brief(run, "http://localhost", "scikg")
  assert.match(text, /复查已停止/)
  assert.doesNotMatch(text, /请查失败原行/)
  assert.match(text, /小数.*回查分步组的 5 道原答/)
  assert.match(text, /\?study=scikg&card=followUp/)
})

test("a conflicting log names the differing count or question, even with the same total", () => {
  const run = trial()
  run.summary!.conflicts = [2]
  const result = run.checks[2].result!
  result.logMismatch = { line: 4, covered: 47, parsed: 43 }
  assert.match(finding(run).detail, /第 4 行.*47.*48/)
  result.logMismatch = { line: 5, kind: "flag", id: "Q06" }
  assert.match(finding(run).detail, /第 5 行.*Q06/)
  result.logMismatch = { line: 3, kind: "skipped", id: "Q48" }
  assert.match(finding(run).detail, /跳过.*Q48.*有记录/)
  result.logMismatch = { line: 3, kind: "written", id: "Q48" }
  run.summary = null
  result.missing = ["Q48"]
  assert.match(finding(run).detail, /写入.*Q48.*没有/)
})

test("the proposed question reflects the current exports and the per-group requirement", () => {
  const run = trial()
  assert.match(reviewQuestion(run), /平均.*44/)
  run.checks[0].result!.parsed = 44
  run.summary!.parsed = 131
  assert.doesNotMatch(reviewQuestion(run), /平均.*44|合计够了|都达到/)
  run.checks[2].result!.parsed = 44
  run.summary = { parsed: 132, below: [], meetsMinimum: true, conflicts: [] }
  assert.match(reviewQuestion(run), /还缺什么证据/)
})
