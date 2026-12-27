import type { View } from "../task-reader.mts"
import { exampleStudy, projectId, vesselStudy } from "./api.mts"

export const nextSteps = {
  inspect_latest_export: "检查是否有更新的导出文件",
  request_evidence: "补充相关日志或其他证据",
  recheck_input: "核对输入材料与处理范围",
}

export function reportText(task: View, study = projectId) {
  const { report, coverage, inputs } = task
  if (task.state !== "Delivered" || !report || !coverage) throw new Error("尚无正式报告")
  const { judgment, acceptance } = report
  const { scanned } = coverage
  const name = study === exampleStudy ? "分子调控网络构建" : study === vesselStudy ? "血管切片视野" : study
  const lines = [
    "Spur · " + name + " 合成课题核查报告",
    task.question, "",
    "报告号  " + report.reportId,
    "任务号  " + task.taskId,
    "交付时间  " + report.deliveredAt,
    "",
    "一、程序核查",
    "覆盖 " + coverage.coveredCount + "/" + coverage.expectedCount + " 项。" +
      (coverage.passed ? "覆盖完整，比较前仍需核对其他研究条件。" : "暂缓比较。"),
    "缺项 " + coverage.missing.length + "，重复 ID " + coverage.duplicates.length
      + "，额外 ID " + coverage.extra.length + "。",
    scanned.startLine ? "核查了结果导出第 " + scanned.startLine + " 至 " + scanned.endLine + " 行。" : "结果导出只有表头。",
  ]
  for (const row of coverage.missingEvidence) {
    lines.push("缺项  " + row.id + "，预期清单第 " + row.expectedLine + " 行")
  }
  for (const [kind, rows] of [["重复", coverage.duplicates], ["额外", coverage.extra]] as const) {
    for (const row of rows) lines.push(kind + "  " + row.id + "，结果导出第 " + row.lines.join("、") + " 行")
  }
  if (judgment) {
    const { scope, diagnosis } = judgment
    lines.push("", "二、数据角色诊断", "本次读取日志第 " + scope.lines.join("、") + " 行。")
    for (const { id, citation } of diagnosis.findings) {
      lines.push(citation ? id + "  日志第 " + citation.line + " 行原文  " + citation.quote
        : id + "  获准片段中未找到解释。")
    }
    if (scope.missingOmitted) lines.push("另有 " + scope.missingOmitted + " 个缺项未交给角色。")
    if (scope.truncated) lines.push("获准范围内省略了 " + scope.omitted.count + " 行。")
    lines.push("角色解释  " + diagnosis.explanation, "仅依据所列片段，尚未核实根因或其他导出。",
      "建议  " + nextSteps[diagnosis.nextStep], "判断编号  " + judgment.id,
      "角色版本  " + judgment.roleRevision, "执行端  " + judgment.executor + " · " + judgment.model,
      "派发编号  " + judgment.operationId)
  }
  lines.push("", (judgment ? "三" : "二") + "、验收与原件",
    "原件复算一致" + (judgment ? "，已核对诊断范围与逐项依据。" : "，由程序生成。"),
    "本次未自动批准比较，未提交计算作业。",
    "核查编号  " + report.checkId + "  " + acceptance.ruleRevision,
    "验收编号  " + acceptance.id + "  " + acceptance.checker,
    "预期清单  " + inputs.expected, "结果导出  " + inputs.predictions, "运行日志  " + inputs.log, "")
  return lines.join("\r\n")
}
