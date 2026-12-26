import assert from "node:assert/strict"
import test from "node:test"
import { mentions } from "./src/research/model.mts"

const names = ["小数", "小数二号", "方差", "Alex"]

test("mentions support Chinese punctuation, multiple recipients and a question without a space", () => {
  assert.deepEqual(mentions("请@小数、@方差一起看下结果", names), {
    named: ["小数", "方差"], unknown: [], question: "请、一起看下结果",
  })
  assert.deepEqual(mentions("@方差@小数 @方差 有哪些证据？", names), {
    named: ["方差", "小数"], unknown: [], question: "有哪些证据？",
  })
  assert.deepEqual(mentions("@小数二号检查这个例子", names).named, ["小数二号"])
  assert.deepEqual(mentions("@小数 @方差", names).question, "")
})

test("unrecognized handles do not quietly route to a different agent", () => {
  const result = mentions("mail@example.org @Alex_2 @小书 我应该问谁？", names)
  assert.deepEqual(result.unknown, ["Alex_2", "小书"])
  assert.deepEqual(result.named, [])
})
