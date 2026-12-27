import assert from "node:assert/strict"
import test from "node:test"
import { asMaterial, assignments, linesOf, materialList, number, type Original, type Turn } from "./src/research/inquiry.mts"

const file: Original = {
  id: "M1", name: "客流.csv", rev: "old", sizeBytes: 30, sha256: "stored",
  lines: 2, rows: 1, columns: ["日期", "人数"],
}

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
