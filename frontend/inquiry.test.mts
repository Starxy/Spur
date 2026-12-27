import assert from "node:assert/strict"
import test from "node:test"
import { asMaterial, assignments, citedLines, deliveryLinks, linesOf, materialList, number, submittedAnswer, type Original, type Turn } from "./src/research/inquiry.mts"

test("a tested table and its rule share a destination while each actual version retains its own columns", () => {
  const first = { type: "table" as const, kind: "tested", evidence: "E2", file: "测量.csv", columns: ["行号", "结果"] }
  const second = { ...first, evidence: "E3", columns: ["批次", "结果"] }
  const rule = { type: "checked_rule", kind: "tested", evidence: "E2" } as const
  assert.deepEqual(deliveryLinks([first, rule, second]), [first, second])
  assert.deepEqual(deliveryLinks([second, rule]), [second, rule])
})

test("only reviewed proposals are shown as results, and unfinished work keeps its own status", () => {
  const reply = { actor: "lead", step: 2, answer: { move: { action: "answer", summary: "已有结果", next: "" } } } as Turn
  const check = { step: 3, phase: "review" } as Turn
  const run = { state: "running", turns: [reply, check], objective: { proposalStep: 2 } } as const
  assert.equal(submittedAnswer(run), undefined)
  assert.equal(submittedAnswer({ ...run, state: "completed" }), reply)
  assert.equal(submittedAnswer({ ...run, state: "budget_limited" }), reply)
  assert.equal(submittedAnswer({ ...run, state: "invalid" }), undefined)
  assert.equal(submittedAnswer({ state: "answered", turns: [reply] }), reply)
})

const file: Original = {
  id: "M1", name: "客流.csv", rev: "old", sizeBytes: 30, sha256: "stored",
  lines: 2, rows: 1, columns: ["日期", "人数"],
}

test("one reference per physical line, with only the complete text actually cited", () => {
  const refs = ["R1", "R2", "R2", "R3"].map((key, i) => ({ key, source: "M1", line: Math.max(1, i) }))
  const answer = citedLines(refs, [{
    id: "E1", label: "阅读原文", query: { tool: "read" }, sources: ["M1"], facts: {}, omitted: 0,
    rows: [
      { source: "M1", line: 1, text: "排班 R1、R2" },
      { source: "M1", line: 2, text: "R2 未记录检修" },
      { source: "M1", line: 3, text: "R3 仅节选", truncated: true },
      { source: "M1", line: 4, text: "未引用的行" },
    ],
  }])
  assert.equal(answer.length, 3)
  assert.deepEqual(answer[0].keys, ["R1", "R2"])
  assert.equal(answer[1].text, "R2 未记录检修")
  assert.equal(answer[2].text, undefined)
})

test("decode strictly, keep the source bytes in the order, and use physical lines for navigation", async () => {
  const bytes = "\uFEFF地点,人数\r\n北\u2028街,19\r南街,20\n"
  const item = await asMaterial(new File([bytes], "样本.csv"))
  assert.equal(item.text, bytes)
  assert.deepEqual(linesOf(item.text), ["地点,人数", "北\u2028街,19", "南街,20"])
  assert.deepEqual(materialList([file, item]), [{ rev: "old" }, item])
  await assert.rejects(asMaterial(new File([new Uint8Array([0xc3, 0x28])], "data.csv")), /UTF-8/)
  await assert.rejects(asMaterial(new File(["\0"], "data.txt")), /可读/)
})

test("validate combined byte size and names across reused and freshly chosen materials", () => {
  assert.throws(() => materialList([]), /请选择/)
  assert.throws(() => materialList([file, { name: "客流.CSV", text: "1" }]), /同名/)
  assert.throws(() => materialList([{ name: "新", text: "界".repeat(22000) }]), /64 KiB/)
  const items = Array.from({ length: 4 }, (_, n) => ({ name: n + ".txt", text: "x".repeat(65536) }))
  assert.equal(materialList(items).length, 4)
  assert.throws(() => materialList([file, ...items]), /256 KiB/)
})

test("evidence stays with the member who returned a checked answer after a correction", () => {
  const query = { tool: "summarize" as const, column: "人数", groupBy: "", source: "M1" }
  function turn(step: number, values: Partial<Turn>): Turn {
    return { step, actor: "stats", name: "统计员", role: "统计", avatar: "jade", operationId: "op" + step,
      status: "done", requests: 1, inputTokens: 50, outputTokens: 20, at: "2026-12-26T02:00:00Z",
      answer: null, reason: null, observation: null, ...values }
  }
  const turns = [
    turn(1, { actor: "lead", name: "负责人", answer: { assignment: { member: "统计员", question: "查均值", query } },
      observation: { id: "E1", query, facts: {}, rows: [], omitted: 0 } }),
    turn(2, { status: "revise", reason: "unsupported number" }),
    turn(3, { answer: { cites: ["E1"], finding: "已核实" } }),
    turn(4, { actor: "lead", name: "负责人", answer: {
      cites: ["E1"], move: { action: "answer", summary: "有可用数据。", next: "检查记录。" },
    } }),
  ]
  const [entry] = assignments({ turns, sources: [file] })
  assert.equal(entry.member, turns[2])
  assert.equal(entry.source, file)
  assert.equal(entry.evidence.id, "E1")
})

test("a nonzero measured value must not be displayed as zero", () => {
  assert.equal(number(0), "0")
  assert.equal(number(undefined), "—")
  assert.equal(number(-0.0000123), "-0.0000123")
  assert.equal(number(1 / 3), "0.333")
})
