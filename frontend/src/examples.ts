import { CircleCheckBig, FileWarning, ScanText, TriangleAlert, type LucideIcon } from "lucide-react"
import { exampleStudy, projectId, vesselStudy } from "./api.mts"
import expected from "../../docs/examples/r17/inputs/E1.csv?raw"
import missing from "../../docs/examples/r17/inputs/P1.csv?raw"
import complete from "../../docs/examples/r17/inputs/P2.csv?raw"
import repeated from "../../docs/examples/r17/inputs/P3.csv?raw"
import log1 from "../../docs/examples/r17/inputs/L1.txt?raw"
import log2 from "../../docs/examples/r17/inputs/L2.txt?raw"
import fields from "../../docs/examples/vessel/inputs/fields.csv?raw"
import partial from "../../docs/examples/vessel/inputs/partial.csv?raw"
import full from "../../docs/examples/vessel/inputs/complete.csv?raw"
import mixed from "../../docs/examples/vessel/inputs/mixed.csv?raw"
import partialLog from "../../docs/examples/vessel/inputs/partial.txt?raw"
import fullLog from "../../docs/examples/vessel/inputs/complete.txt?raw"
import mixedLog from "../../docs/examples/vessel/inputs/mixed.txt?raw"
import questions from "../../docs/examples/scikg/inputs/questions.csv?raw"
import incomplete from "../../docs/examples/scikg/inputs/partial.csv?raw"
import incompleteLog from "../../docs/examples/scikg/inputs/partial.txt?raw"
import stepwise from "../../docs/examples/scikg/inputs/complete.csv?raw"
import stepwiseLog from "../../docs/examples/scikg/inputs/complete.txt?raw"
import anomalous from "../../docs/examples/scikg/inputs/mixed.csv?raw"
import anomalousLog from "../../docs/examples/scikg/inputs/mixed.txt?raw"
import direct from "../../docs/examples/scikg/inputs/direct.csv?raw"
import directLog from "../../docs/examples/scikg/inputs/direct.txt?raw"
import examples from "../../docs/examples/scikg/inputs/examples.csv?raw"
import examplesLog from "../../docs/examples/scikg/inputs/examples.txt?raw"
import windows from "../../docs/examples/scikg/inputs/windows.csv?raw"
import evidence from "../../docs/examples/scikg/inputs/evidence.csv?raw"
import evidenceLog from "../../docs/examples/scikg/inputs/evidence.txt?raw"

// Keep the trial on the same original files as manual checks. No expected answers here.
export const shortAnswers = {
  question: "这批短答能用来批量建网吗？",
  minimum: 44, expected: questions, protocol: "short_answers/v1",
  groups: [
    { name: "直接组", predictions: direct, log: directLog },
    { name: "示例组", predictions: examples, log: examplesLog },
    { name: "分步组", predictions: incomplete, log: incompleteLog },
  ],
}
export const revisedExport = { predictions: stepwise, log: stepwiseLog }

type Sample = {
  name: string; description: string; icon: LucideIcon
  csv: string; csvName: string; log: string; logName: string
  question?: string; list?: string; expected?: string
}

type Example = {
  name: string; question: string; list: string; expected: string; samples: Sample[]
  hint?: string; note?: string
}

const scikg: Example = {
  name: "分子调控网络", question: "分步组的 48 道开发题都有原答记录吗？",
  hint: "只核对题号或窗口编号。记录齐全后，还要分别检查答案和建边证据。",
  note: "短答样例中，score 为 1 表示主答案可解析。窗口样例中，1 表示预设候选边。",
  list: "questions.csv", expected: questions,
  samples: [
    { name: "分步组 · 缺少一项", description: "缺 Q48，查日志第 3 行", icon: FileWarning,
      csv: incomplete, log: incompleteLog, csvName: "partial.csv", logName: "partial.txt" },
    { name: "分步组 · 完整导出", description: "补齐 Q48，仍有 5 条主答案无法解析", icon: CircleCheckBig,
      csv: stepwise, log: stepwiseLog, csvName: "complete.csv", logName: "complete.txt" },
    { name: "分步组 · 重复与额外项", description: "导出 48 行，重复 Q46，混入 Q49", icon: TriangleAlert,
      csv: anomalous, log: anomalousLog, csvName: "mixed.csv", logName: "mixed.txt" },
    { name: "直接组 · 48 题", description: "无示例，45 条主答案可解析", icon: CircleCheckBig,
      question: "直接组的 48 道开发题都有原答记录吗？",
      csv: direct, log: directLog, csvName: "direct.csv", logName: "direct.txt" },
    { name: "示例组 · 48 题", description: "四个固定示例，44 条主答案可解析", icon: CircleCheckBig,
      question: "示例组的 48 道开发题都有原答记录吗？",
      csv: examples, log: examplesLog, csvName: "examples.csv", logName: "examples.txt" },
    { name: "补证 · 8 个窗口", description: "调试、复查各 4 段，原文见日志", icon: ScanText,
      question: "调试和复查的 8 个原文窗口都有记录吗？", list: "windows.csv", expected: windows,
      csv: evidence, log: evidenceLog, csvName: "evidence.csv", logName: "evidence.txt" },
  ],
}

const vessel: Example = {
  hint: "核对原切片的视野记录。记录齐全也不能说明细胞为何衰老。",
  note: "近、远指离衰老细胞团的距离。score 是视野中衰老细胞的模拟比例。",
  name: "血管切片", question: "甲、乙两组视野，近处和远处的计数记录都齐了吗？",
  list: "fields.csv", expected: fields,
  samples: [
    { name: "缺少一项", description: "乙组少了远处的记录，可查日志", icon: FileWarning,
      csv: partial, log: partialLog, csvName: "partial.csv", logName: "partial.txt" },
    { name: "完整导出", description: "两组都有近处和远处的记录", icon: CircleCheckBig,
      csv: full, log: fullLog, csvName: "complete.csv", logName: "complete.txt" },
    { name: "重复与额外项", description: "甲组有重复，混入了丙组的视野", icon: TriangleAlert,
      csv: mixed, log: mixedLog, csvName: "mixed.csv", logName: "mixed.txt" },
  ],
}
const legacy: Example = {
  name: "供体比较", question: "方法 B 的预测结果齐了吗？有缺项先查哪里？",
  list: "E1.csv", expected,
  samples: [
    { name: "缺少一项", description: "缺 D04，可授权查阅日志", icon: FileWarning,
      csv: missing, log: log1, csvName: "P1.csv", logName: "L1.txt" },
    { name: "完整导出", description: "4 项齐全，程序直接出报告", icon: CircleCheckBig,
      csv: complete, log: log2, csvName: "P2.csv", logName: "L2.txt" },
    { name: "重复与额外项", description: "共 4 行，实际覆盖 2 项", icon: TriangleAlert,
      csv: repeated, log: log1, csvName: "P3.csv", logName: "L1.txt" },
  ],
}

export function exampleFor(study: string): Example {
  if (study === projectId) return legacy
  if (study === vesselStudy) return vessel
  if (study === exampleStudy) return scikg
  return { ...scikg, hint: undefined, question: "清单中的记录都齐了吗？" }
}
