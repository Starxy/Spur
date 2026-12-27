import assert from "node:assert/strict"
import test from "node:test"
import { allowedTools, matchingTools, roundTools, type Toolbox } from "./src/research/toolbox.mts"

const catalog: Toolbox = {
  presets: { lead: ["read", "sql", "literature"], custom: ["read"] },
  tools: [
    { id: "read", label: "阅读原文", category: "阅读", description: "读指定行", access: "本轮材料" },
    { id: "sql", label: "SQL 查询", category: "计算", description: "可关联两张表", access: "本轮材料" },
    { id: "literature", label: "检索公开文献", category: "阅读", description: "向 Europe PMC 发词", access: "联网查询", online: true },
  ],
}

test("searching for a registered method finds its reader without changing its category or permissions", () => {
  const box: Toolbox = { ...catalog, skills: [{ name: "record-judgments", digest: "fixed", description: "按内容标注" }],
    tools: [...catalog.tools, { id: "read_skill", label: "查阅方法", category: "研究方法", description: "查阅", access: "只读" }] }
  assert.deepEqual(matchingTools(box, "内容标注", "").map(t => t.id), ["read_skill"])
  assert.deepEqual(matchingTools(box, "RECORD-", "研究方法").map(t => t.id), ["read_skill"])
  assert.deepEqual(matchingTools(box, "内容标注", "阅读"), [])
  assert.deepEqual(allowedTools(box, { id: "new" }), ["read"])
})

test("the catalogue respects explicit empty tool assignments and custom agent defaults", () => {
  assert.deepEqual(allowedTools(catalog, { id: "lead", tools: null }), ["read", "sql", "literature"])
  assert.deepEqual(allowedTools(catalog, { id: "lead", tools: [] }), [])
  assert.deepEqual(allowedTools(catalog, { id: "new" }), ["read"])
  assert.deepEqual(allowedTools(catalog, { id: "toString" }), ["read"])
})

test("a one-run grant can only narrow the saved selection and must opt in to public lookup", () => {
  const agent = { id: "lead", tools: ["sql", "literature"] }
  assert.deepEqual(roundTools(catalog, agent, {}, false), ["sql"])
  assert.deepEqual(roundTools(catalog, agent, { lead: ["read", "literature"] }, true), ["literature"])
  assert.deepEqual(roundTools(catalog, agent, { lead: [] }, true), [])
  assert.deepEqual(agent.tools, ["sql", "literature"])
})

test("category and free text filters compose, including long descriptions and access labels", () => {
  const match = (query: string, group = "") => matchingTools(catalog, query, group).map(t => t.id)
  assert.deepEqual(match(" sql "), ["sql"])
  assert.deepEqual(match("原文", "计算"), [])
  assert.deepEqual(match("pmc"), ["literature"])
  assert.deepEqual(match("联网"), ["literature"])
  assert.deepEqual(match("", "阅读"), ["read", "literature"])
})
