import type { Slot, TaskState } from "../../task-reader.mts"
import type { Color } from "./model.mts"

type Discrepancy = { line: number; covered: number; parsed: number | null } |
  { line: number; id: string; kind: "skipped" | "written" | "flag" }
export type Revision = {
  digest: string; previousTaskId: string; fromParsed: number | null; toParsed: number
  added: string[] | null; changed: string[] | null; logChanged: boolean; logMismatch: Discrepancy | null
}
export type Check = {
  name: string; position: number; version: number; state: TaskState; taskId: string; reportId: string | null
  inputs: Record<Slot, string>; waitingFor: string[]; revision: number; generation?: number
  diagnosisTrace?: { operationId: string; status: string }; change: Revision | null
  result: {
    covered?: number; parsed: number | null; missing?: string[]; duplicates?: string[]; extra?: string[]
    failed: { id: string; line: number }[]; issue: { line: number; code: string; slot: Slot } | null
    logMismatch?: Discrepancy | null
  } | null
}
export const tools = { counts: "各组计数", rows: "未解析的题号和行号", threshold: "各组离要求还差多少", overlap: "多组没读出主答案的题" }
export type Tool = keyof typeof tools
export type Turn = {
  version: number; step: number; actor: string; name: string; role: string; avatar: Color
  status: "queued" | "running" | "done" | "invalid" | "unknown" | "rejected" | "withheld" | "unavailable" | "stopped"
  tool: Tool; observation: {
    groups?: { name: string; covered: number; parsed: number }[]
    omitted?: number | number[]
    shortfall?: number[]; items?: { id: string; groups: number[] }[]
    rows?: { id: string; line: number }[][]
  }
  answer: { action: Tool | "report" | "finish"; text?: string; evidence: Tool; focusId?: string } | null
  question: string; model: string; operationId: string; requests: number | null
  inputTokens: number | null; outputTokens: number | null; at: string
}
export type Run = {
  id: string; question: string; version: number; minimum: number; expected: number; at: string; protocol: string
  state: "checking" | "needs_input" | "reviewing" | "ready" | "closed"
  checks: Check[]; turns: Turn[]
  summary: { parsed: number; meetsMinimum: boolean; below: number[]; conflicts: number[] } | null
  followUp: { title: string; taskId: string; owner: string } | null
  decision: {
    choice: "save" | "follow_up" | "end"; cardId?: string | null; at: string
    assignment?: { owner: string; name: string; title: string } | null
  } | null
}
export type Journal = { current: Run | null; history: { id: string; at: string }[] }

export function activeChecks(run: Run) {
  return [...new Map(run.checks.map(c => [c.position, c])).values()]
}

export function reviewQuestion(run: Run) {
  const count = activeChecks(run).length
  const total = run.summary?.parsed
  if (run.summary?.meetsMinimum) return "各组都达到了可解析要求。还缺什么证据才能扩大试跑？"
  if (total != null && total >= run.minimum * count) {
    return "平均每组有 " + Number((total / count).toFixed(1)) + " 道能读出主答案，为什么还要等？先回查哪一道？"
  }
  return "哪组离要求最远？先回查哪一道？"
}

export function logDifference(change: Discrepancy, covered: number, parsed: number) {
  const line = "日志第 " + change.line + " 行"
  if ("kind" in change) {
    if (change.kind === "skipped") return line + "写着跳过 " + change.id + "，导出里却有记录。"
    if (change.kind === "written") return line + "写着已写入 " + change.id + "，导出里却没有这道题。"
    return line + "把 " + change.id + " 列为无法解析，导出里没有这条失败记录。"
  }
  if (change.covered !== covered) return line + "写着已导出 " + change.covered + " 条，实际有 " + covered + " 条。"
  return line + "写着有 " + change.parsed + " 道可解析，按导出逐题统计得到 " + parsed + " 道。"
}

export function finding(run: Run) {
  const groups = activeChecks(run)
  const summary = run.summary
  if (run.decision?.choice === "end") return { title: "本轮已结束", detail: "已停止后续复查，原核查记录仍可查看。" }
  if (run.state === "checking") {
    const remaining = groups.filter(c => !c.result).map(c => c.name)
    return { title: "正在核对" + remaining.join("、"), detail: "后台会继续核对。下次打开这里，可以接着看结果。" }
  }
  const conflict = groups.find(c => c.result?.logMismatch)
  if (conflict) {
    const result = conflict.result!
    return { title: conflict.name + "的导出与日志对不上",
      detail: logDifference(result.logMismatch!, result.covered!, result.parsed!) + "请确认两份文件是否来自同一次导出。" }
  }
  if (!summary) {
    const c = groups.find(c => !c.reportId || c.result?.parsed == null || c.result.missing?.length) ?? groups[0]
    const result = c.result
    if (result?.issue) return {
      title: c.name + "的导出需要更正",
      detail: "请核对第 " + result.issue.line + " 行。" + (result.issue.code === "invalid_flag" ?
        "这一列只接受 1（能读出主答案）或 0（没能读出）。" : "请检查题号、表头和列数。"),
    }
    if (result?.duplicates?.length || result?.extra?.length) return {
      title: c.name + "的题号与清单不符",
      detail: [result.missing?.length && "缺少 " + result.missing.join("、"),
        result.duplicates?.length && "重复 " + result.duplicates.join("、"),
        result.extra?.length && "多出 " + result.extra.join("、")].filter(Boolean).join("，") + "。请先核对导出。",
    }
    if (result?.missing?.length) return {
      title: c.name + "缺少 " + result.missing.slice(0, 3).join("、") + (result.missing.length > 3 ? " 等题" : ""),
      detail: "清单有 " + run.expected + " 道题，这份导出只找到 " + result.covered + " 道。先查导出记录，再看是否有新版。",
    }
    return { title: "还有一份材料需要核对", detail: "打开" + c.name + "的核查记录，查看原因。" }
  }
  if (summary.below.length) {
    const c = groups[summary.below[0]]
    const average = summary.parsed / groups.length
    const title = summary.below.length === 1 ?
      c.name + "还差 " + (run.minimum - c.result!.parsed!) + " 道" : summary.below.length + " 组没过线"
    return { title: "暂缓扩量，" + title,
      detail: groups.length + " 组平均每组有 " + Number(average.toFixed(1)) + " 道能读出主答案。约定是每组至少 " +
        run.minimum + " 道，" + c.name + "只有 " + c.result!.parsed + " 道。" }
  }
  return { title: "各组都达到了可解析要求", detail: "下一步核对评分规则和原文依据。导出只标记能否读出主答案，答对多少还要另算。" }
}

export function brief(run: Run, origin: string, study: string) {
  const { title, detail } = finding(run)
  const decision = run.decision
  const lines = [
    "Spur · 短答试跑组会简报（合成数据）", run.question, "", title, detail,
    "每组 " + run.expected + " 道题，至少 " + run.minimum + " 道可解析。score 为 1 只表示能读出主答案。",
  ]
  if (decision?.cardId) {
    lines.push("", decision.assignment ? "已交给" + decision.assignment.name + " · " + decision.assignment.title : "已安排回查",
      origin + "/?study=" + study + "&card=" + decision.cardId)
  } else lines.push("", !decision ? "等待研究者决定。" : decision.choice === "end" ?
    "研究者结束了本轮。" : "研究者已保存记录。")
  const turns = run.turns.filter(t => t.version === run.version)
  const last = turns.at(-1)
  if (last) {
    lines.push("", "团队复查（同一本机模型）", last.question)
    for (const { name, answer } of turns) {
      if (!answer?.text || !["report", "finish"].includes(answer.action)) continue
      const label = answer.action === "report" ? "提出回查" : "建议先查"
      lines.push(name + (answer.focusId ? label + " " + answer.focusId : "的意见") +
        " · " + tools[answer.evidence] + "　" + answer.text)
    }
    if (last.answer?.action !== "finish") {
      lines.push(last.status === "stopped" ? "复查已停止。" :
        last.status === "unknown" ? "复查回执待核实。操作号 " + last.operationId :
          run.state === "reviewing" ? "复查仍在进行。" : "复查未完成。")
    }
  }
  lines.push("", "核对记录 · 第 " + run.version + " 版",
    origin + "/?study=" + study + "&trial=" + run.id, "规则 " + run.protocol, "")
  const active = activeChecks(run)
  for (const c of [...active, ...run.checks.filter(c => !active.includes(c))]) {
    const r = c.result
    lines.push(c.name + (active.includes(c) ? "（本轮采用）" : "（旧版）"))
    if (r) {
      lines.push("有记录 " + (r.covered ?? "待查") + "/" + run.expected + "，可解析 " +
        (r.parsed === null ? "待查" : r.parsed + "/" + run.expected))
      if (r.missing?.length) lines.push("缺少 " + r.missing.join("、"))
      if (r.failed.length) lines.push("未解析 " + r.failed.map(f => f.id + "（第 " + f.line + " 行）").join("、"))
      if (c.change?.added?.length) lines.push("补回 " + c.change.added.join("、"))
    }
    lines.push(c.reportId ? "覆盖报告 " + c.reportId : "覆盖报告尚未交付",
      origin + "/?study=" + study + "&task=" + c.taskId, "导出版本 " + c.inputs.predictions, "")
  }
  return lines.join("\n")
}
