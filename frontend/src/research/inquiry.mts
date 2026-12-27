import type { Color, researchClient } from "./model.mts"

export type Desk = ReturnType<typeof researchClient>
export type Material = { name: string; text: string }
export type Original = {
  id: string; name: string; rev: string; sha256: string; sizeBytes: number
  lines: number; columns: string[]; rows: number | null
}
export type Selection = { source: Material | Original; line?: number }
export type Tool = "compare" | "read" | "search" | "summarize" | "count" | "ratio"
export type Observation = {
  id: string
  query: {
    tool: Tool; source: string; start?: number; term?: string; columns?: string[]
    column?: string; groupBy?: string; numerator?: string; denominator?: string
  }
  facts: {
    skipped?: number; skippedLines?: number[]; pairs?: number; increased?: number; decreased?: number
    unchanged?: number; meanChange?: number | null; meanBefore?: number | null; meanAfter?: number | null
    matches?: number; total?: number; groups?: number; blank?: number
  }
  rows: {
    line?: number; text?: string; truncated?: boolean; label?: string
    before?: string; after?: string; change?: number | null
    group?: string | null; count?: number; lines?: number[]; sum?: number | null; mean?: number | null
    numeratorSum?: number | null; denominatorSum?: number | null; percent?: number | null
    min?: number | null; max?: number | null
  }[]
  omitted: number
}

type Assignment = { member: string; question: string; query: Observation["query"] }
type Choice = { action: "assign"; why: string; assignment: Assignment }
type Conclusion = { action: "answer" | "needs_input"; summary: string; next: string }

export const states = {
  running: "进行中", answered: "已答复", needs_input: "待补材料", unavailable: "模型未连接",
  stopped: "已停止", rejected: "请求被拒绝", unknown: "回执待核实", invalid: "答复未通过", withheld: "已暂停",
}
export const operations = { ...states, queued: "等待执行", done: "已交回", revise: "已要求修订" }
export const reasons: Record<string, string> = {
  "unsupported number": "有数字或编号缺少依据", "causal claim": "把共同出现的现象写成了因果",
  "unread source": "预判了未查材料的内容",
  "missing input": "仍缺必要材料，需说明待补内容",
  "unverified percent": "百分比缺少对应的原文或计算结果",
  "unknown evidence": "引用了本次未查到的依据", "repeated query": "提出了重复查询",
  "unknown column": "列名与表头不符", "invalid action": "请求的操作或结果格式不符合要求",
}
export const tools = {
  compare: "逐行比较", count: "统计频次", summarize: "汇总数值", read: "读原文", search: "查找原文",
  ratio: "计算占比",
}
export type Turn = {
  step: number; actor: string; name: string; role: string; avatar: Color; operationId: string
  status: keyof typeof operations; reason: string | null; at: string
  answer: {
    plan?: string[]; assignment?: Assignment; cites?: string[]; move?: Choice | Conclusion
    finding?: string; limit?: string; lines?: number[]
  } | null
  observation: Observation | null
  requests: number | null; inputTokens: number | null; outputTokens: number | null
}
export type Inquiry = {
  id: string; parent: string | null; question: string; title: string; at: string; revision: number
  sources: Original[]; maxTurns: number; turns: Turn[]; model: string; state: keyof typeof states
}
export type Journal = { current: Inquiry | null; history: Pick<Inquiry, "id" | "state" | "at">[] }

export function number(value?: number | null) {
  if (value == null) return "—"
  if (value === 0) return "0"
  return value.toLocaleString("zh-CN", Math.abs(value) < 0.001
    ? { maximumSignificantDigits: 3 } : { maximumFractionDigits: 3 })
}

export function assignments(run: Pick<Inquiry, "sources" | "turns">) {
  return run.turns.flatMap((turn, i) => {
    const move = turn.answer?.move
    const work = move?.action === "assign" ? move.assignment : turn.answer?.assignment
    if (!work || !turn.observation) return []
    const source = run.sources.find(s => s.id === work.query.source)!
    const member = run.turns.slice(i + 1).find(t => t.status !== "revise")
    const prior = run.turns[i - 1]
    const revision = prior?.status === "revise" && prior.reason ? reasons[prior.reason] : undefined
    return [{ ...work, assignee: work.member, evidence: turn.observation, source, member, revision,
      why: move?.action === "assign" ? move.why : "" }]
  })
}

export async function asMaterial(file: File): Promise<Material> {
  if (file.size > 65536) throw new Error(file.name + " 超过 64 KiB，请分成较小的文件。")
  let text: string
  try {
    text = new TextDecoder("utf-8", { fatal: true, ignoreBOM: true }).decode(await file.arrayBuffer())
  } catch {
    throw new Error(file.name + " 无法按 UTF-8 读取，请导出为文本或表格。")
  }
  validateMaterial({ name: file.name, text })
  return { name: file.name, text }
}

export function validateMaterial({ name, text }: Material) {
  if (!name.trim() || name.length > 120) throw new Error("请填写 120 字以内的材料名。")
  if (!text.trim() || text.includes("\0")) throw new Error(name + " 需要有可读的文字。")
  if (new TextEncoder().encode(text).length > 65536) throw new Error(name + " 超过 64 KiB。")
}

export function linesOf(text: string) {
  const lines = text.replace(/^\uFEFF/, "").split(/\r\n?|\n/)
  if (lines.at(-1) === "") lines.pop()
  return lines
}

export function materialList(items: (Original | Material)[]) {
  const names = new Set<string>()
  let size = 0
  if (!items.length || items.length > 6) throw new Error("请选择 1 至 6 份材料。")
  for (const item of items) {
    const key = item.name.trim().toLowerCase()
    if (names.has(key)) throw new Error(item.name + " 与另一份材料同名，请换个名字。")
    names.add(key)
    if ("rev" in item) size += item.sizeBytes
    else {
      validateMaterial(item)
      size += new TextEncoder().encode(item.text).length
    }
    if (size > 262144) throw new Error("材料总量超过 256 KiB，请减少内容。")
  }
  return items.map(item => "rev" in item ? { rev: item.rev } : item)
}
