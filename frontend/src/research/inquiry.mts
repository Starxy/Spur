import type { Agent, Color, researchClient } from "./model.mts"
import type { Scopes } from "./toolbox.mts"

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
export type Finding = { result: string; cites: string[] }
type Conclusion = {
  action: "answer" | "needs_input" | "partial"; summary: string; next: string; cites?: string[]
  findings?: Finding[]
}
export const products = { table: "数据表格", plot: "分析图", checked_rule: "经换号和换序检验的规则" }
export type Product = keyof typeof products
type Delegate = { action: "delegate"; member: string; why: string; task: string }
type Report = { action: "report"; finding: string; limit: string; cites: string[] }
type Query = {
  tool: string; source?: string; term?: string; terms?: string[] | string; key?: string; column?: string
  name?: string
  left?: string; right?: string; sql?: string; code?: string; evidence?: string; pmcid?: string
  start?: string | number; count?: number; end?: string; maxDepth?: number
}
type Call = { action: "call"; why: string; query: Query }
export type Reference = { key: string; source: string; line: number }
export type Distribution = {
  source: string; column: string; rows: number; blank: number; groups: { value: string; count: number }[]
}
export type ResultRow = {
  excerpt?: string; label?: string; note?: string; value?: string | number | boolean; changed?: string[]
  source?: string; line?: number; text?: string; truncated?: boolean; column?: string; rows?: number; blank?: number
  uniqueKey?: boolean; numeric?: number; distinct?: number; frequencies?: { value: string; count: number }[]
  sample?: string[]; key?: string; status?: string; leftLine?: number; rightLine?: number; leftLines?: number[]
  rightLines?: number[]; left?: string; right?: string; fromNode?: string; fromState?: string; toNode?: string
  toState?: string; stance?: string; relation?: string; condition?: string; quote?: string; basis?: string; warning?: string
  path?: string; via?: string; reason?: string; compatible?: boolean; edges?: string[]; requestedLine?: number
  title?: string; pubYear?: string; id?: string; authorString?: string; abstractText?: string; doi?: string
  pmcid?: string; paragraph?: number; open?: boolean
  columns?: string[]; values?: (string | number | null)[][]; tables?: string[]; error?: string
}
export type TeamObservation = {
  id: string; label: string; query: Query; originalQuery?: Query; sources: string[]
  provenance?: { kind: string; parents: string[] }
  error?: string; image?: string; omitted: number; outputs?: Record<string, string>; workspaceInputs?: string[]
  facts: {
    stdout?: string; imageName?: string; warning?: string; truncated?: boolean; columns?: number | string[]
    returned?: number; matches?: number; pairs?: number; scope?: string; kind?: string; database?: string
    counts?: Record<string, number>; transitions?: { left: string; right: string; count: number }[]
    comparisons?: { criterion: string; satisfied: number[]; outside: number[] }[]
    otherTransitions?: number; blocked?: number; compatible?: number; excluded?: number
    paragraphs?: number; basis?: string; sha256?: string
    sets?: number; tables?: string[]; rejected?: string[]; extension?: string
    transport?: "cli" | "mcp"; structured?: Record<string, unknown>
    tested?: number; distinct?: number; renamed?: number; reordered?: number; rotated?: number; repeated?: number; limit?: string
    instructions?: string; digest?: string; description?: string; name?: string
    distribution?: Distribution[]
    access?: { sources: string[]; files: string[] }; inputNote?: string
    repeatedKeys?: { key: string; column: string; occurrences: Record<string, number> }[]
  }
  rows: (ResultRow | (string | number | null)[])[]
}

export function isTeamResult(data?: Observation | TeamObservation | null): data is TeamObservation {
  return !!data && "label" in data
}

export function citedLines(refs: Reference[], observations: TeamObservation[]) {
  const lines = new Map<string, { source: string; line: number; keys: string[]; text?: string }>()
  for (const { key, source, line } of refs) {
    const id = source + "/" + line
    const item = lines.get(id)
    if (item) item.keys.push(key)
    else lines.set(id, { source, line, keys: [key] })
  }
  for (const data of observations) {
    for (const row of data.rows) {
      if (Array.isArray(row) || row.truncated || !row.source || !row.line) continue
      const item = lines.get(row.source + "/" + row.line)
      if (item && (row.quote || row.text)) item.text = row.quote || row.text
    }
  }
  return [...lines.values()]
}

export const states = {
  running: "进行中", answered: "已答复", needs_input: "待补材料", unavailable: "模型未连接",
  stopped: "已停止", rejected: "请求被拒绝", unknown: "回执待核实", invalid: "答复未通过", withheld: "已暂停",
  completed: "已完成核对", partial: "部分完成", blocked: "条件受限", stalled: "进展停滞", budget_limited: "请求预算不足",
}
export const operations = { ...states, queued: "等待执行", done: "已交回", revise: "已要求修订" }
export const reasons: Record<string, string> = {
  "invalid assessment": "核对没有逐项覆盖问题或引用不符",
  "evidence gap": "修订后仍有主张缺少依据",
  "false comparison": "列出的两个数与比较符号矛盾",
  "unknown location": "引文位置与该项所引的原文不符",
  "repeated assignment": "向同一成员重复委派了刚交回的问题",
  "repeated finding": "同一项结果和依据重复提交",
  "output limit": "模型输出达到长度上限，未执行该动作",
  "missing deliverable": "仍有承诺的成果未交付",
  "wrong artifact": "文件位置与实际产出不一致",
  "count conflict": "计数与所引表格不符",
  "source conflict": "把已有内容的材料说成了空文件",
  "unsupported number": "有数字或编号缺少依据", "causal claim": "因果措辞需要复核",
  "unread source": "预判了未查材料的内容",
  "missing input": "仍缺必要材料，需说明待补内容",
  "unverified percent": "百分比缺少对应的原文或计算结果",
  "unknown evidence": "引用了本次未查到的依据", "repeated query": "提出了重复查询",
  "unknown column": "列名与表头不符", "invalid action": "请求的操作或结果格式不符合要求",
  "invalid response": "服务返回了无法核实的答复",
  "unknown material": "所选材料不适用于这个工具", "tool forbidden": "工具不在当前可用范围内",
  "same record": "把取值相同的记录说成了差异", "unfinished answer": "引文或建议不完整",
  "contradicted bound": "达标判断和列出的数值矛盾",
  "shared key": "把跨表同号当成了原表重复",
}
export const tools = {
  compare: "逐行比较", count: "统计频次", summarize: "汇总数值", read: "读原文", search: "查找原文",
  ratio: "计算占比",
}
export const goalStates = { open: "待查", met: "已回应", needs_input: "待补材料", blocked: "条件受限" }
export type GoalItem = { id: string; text: string; status: keyof typeof goalStates; quote?: string; reason?: string; cites: string[] }
export type GoalDecision = {
  target: string; proposalStep: number; items: GoalItem[]; reason: string; accepted: boolean
  result: "continue" | "handback" | "completed" | "needs_input" | "partial" | "blocked" | "stalled" | "budget_limited"
  lastGain?: number | null; idleActions?: number
}
export type Turn = {
  phase?: "review"
  step: number; actor: string; name: string; role: string; avatar: Color; operationId: string
  functionCall?: { id: string; name: string }
  trace?: { requestSha256?: string; responseSha256?: string; recordHash?: string }
  status: keyof typeof operations; reason: string | null; at: string
  answer: {
    plan?: string[]; assignment?: Assignment; cites?: string[]; move?: Choice | Conclusion | Delegate | Report | Call | { action: "assess" }
    decision?: GoalDecision
    finding?: string; limit?: string; lines?: number[]
  } | null
  observation: Observation | TeamObservation | null
  references?: Reference[]
  job?: { state: "queued" | "running" | "done" | "failed" | "stopped" | "unknown" | "withheld"; code: string }
  duplicateOf?: string
  reviewFlags?: { evidence: string; criterion: string; values: number[] }[]
  causalityReview?: boolean
  profileOnly?: boolean
  draftFindings?: Finding[]
  valueChecks?: { criterion: string; satisfied: number[]; outside: number[]; evidence: string[] }[]
  attributeChecks?: { node: string; incoming: string; outgoing: string; edges: [string, string] }[]
  codeChecks?: { evidence: string; keys: string[]; copied?: boolean }[]
  sourceCheck?: { key: string; column: string; values: Record<string, string> }[]
  unverified?: string[]
  fieldErrors?: string[]
  distributions?: (Distribution & { evidence: string })[]
  requests: number | null; inputTokens: number | null; outputTokens: number | null
}
export type Inquiry = {
  objective?: { status: string; question: string; items: GoalItem[]; missing: Product[]; proposalStep?: number; lastCheck?: string; maxIdle?: number }
  id: string; parent: string | null; question: string; title: string; at: string; revision: number
  sources: Original[]; maxTurns: number; turns: Turn[]; model: string; state: keyof typeof states
  protocol?: string; goal?: string; scopes?: Scopes; online?: boolean; maxCalls?: number
  calling?: "structured" | "functions"; provider?: string; modelDigest?: string; modelUrl?: string
  skillVersions?: Record<string, string>
  delivery?: {
    requested: Product[]; planned: Product[]; missing: Product[]; unproduced?: Product[]
    artifacts: { type: Product; evidence: string; file?: string; rows?: number; columns?: string[]; kind: string }[]
    differences?: {
      refs: string[]; files: string[]; columns: string[]; key: string; count: number
      examples: { id: string; values: string[] }[]
    }[]
  }
  coverage?: Record<string, { readLines: number; complete: boolean; evidence: string[] }>
  members?: Pick<Agent, "id" | "name" | "role" | "avatar">[]
}
export type Journal = { current: Inquiry | null; history: Pick<Inquiry, "id" | "state" | "at">[] }

export function deliveryLinks(artifacts: NonNullable<Inquiry["delivery"]>["artifacts"]) {
  const tables = new Set(artifacts.filter(p => p.type === "table" && p.kind === "tested").map(p => p.evidence))
  return artifacts.filter(p => p.type !== "checked_rule" || !tables.has(p.evidence))
}

export function submittedAnswer(run: {
  state: Inquiry["state"]; turns: readonly Turn[]; objective?: { proposalStep?: number }
}) {
  if (!run.objective) return run.turns.at(-1)
  if (!["completed", "needs_input", "blocked", "partial", "stalled", "budget_limited"].includes(run.state)) return
  return run.turns.find(turn => turn.step === run.objective?.proposalStep && turn.actor === "lead")
}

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
    if (!work || !turn.observation || isTeamResult(turn.observation)) return []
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
