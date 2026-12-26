import { useState } from "react"
import { ArrowUpRight, Check, ChevronDown, ChevronLeft, ChevronRight, Download, ListChecks, ScanText, ShieldCheck } from "lucide-react"
import type { Coverage, Judgment, Report } from "../task-reader.mts"
import { CopyButton, when } from "./shared"
import { nextSteps } from "./report-text.mts"
import type { Selection } from "./Sources"

type Focus = (target: Selection) => void

function Ref({ slot, line, end, focus, children }: Selection & { focus: Focus; children: string }) {
  return <button className="ref" onClick={() => focus({ slot, line, end })}>
    {children}<ArrowUpRight size={13} /></button>
}

function Issues({ coverage, focus }: { coverage: Coverage; focus: Focus }) {
  const types = [
    { title: "缺项", rows: coverage.missingEvidence },
    { title: "重复", rows: coverage.duplicates },
    { title: "额外", rows: coverage.extra },
  ]
  const [tab, choose] = useState(() => types.findIndex(t => t.rows.length > 0))
  const [page, setPage] = useState(0)
  const { rows } = types[tab]
  const { startLine, endLine } = coverage.scanned
  return <div className="issues">
    <div role="group" className="issue-tabs" aria-label="异常类型">
      {types.map(({ title, rows }, index) => <button key={title} aria-pressed={index === tab}
        disabled={!rows.length} onClick={() => { choose(index); setPage(0) }}>{title} <b>{rows.length}</b></button>)}
    </div>
    {rows.slice(page * 6, page * 6 + 6).map(row => <div className="issue" key={row.id}>
      <strong>{row.id}</strong>
      {"expectedLine" in row ? <div>
        <Ref slot="expected" line={row.expectedLine} focus={focus}>{"清单第 " + row.expectedLine + " 行"}</Ref>
        <Ref slot="predictions" line={startLine ?? 1} end={endLine ?? 1} focus={focus}>
          {startLine ? "导出第 " + startLine + "–" + endLine + " 行未找到" : "导出只有表头"}</Ref>
      </div> : <div className="occurrences">导出第
        {row.lines.map(n => <Ref slot="predictions" key={n} line={n} focus={focus}>{String(n)}</Ref>)}行</div>}
    </div>)}
    {rows.length > 6 && <div className="pager">
      <button className="icon" aria-label="上一组" disabled={!page} onClick={() => setPage(page - 1)}><ChevronLeft size={16} /></button>
      {page + 1} / {Math.ceil(rows.length / 6)}
      <button className="icon" aria-label="下一组" disabled={(page + 1) * 6 >= rows.length}
        onClick={() => setPage(page + 1)}><ChevronRight size={16} /></button>
    </div>}
  </div>
}

export function CoverageMeter({ covered, expected, compact = false }: {
  covered: number; expected: number; compact?: boolean
}) {
  const segmented = expected <= (compact ? 8 : 24)
  return <span className={"meter" + (segmented ? "" : " continuous")} role="img"
    aria-label={"已覆盖 " + covered + " 项，应有 " + expected + " 项"}>
    {segmented ? Array.from({ length: expected }, (_, i) =>
      <i key={i} className={i < covered ? "covered" : "missing"} />)
      : <>
        <i className="covered" style={{ flexGrow: covered }} />
        <i className="missing" style={{ flexGrow: expected - covered }} />
      </>}
  </span>
}

export function CoverageSection({ coverage, focus }: { coverage: Coverage; focus: Focus }) {
  const { coveredCount, expectedCount, passed, missing, duplicates, extra } = coverage
  const blocked = [missing.length && "缺项", duplicates.length && "重复", extra.length && "额外项"].filter(Boolean)
  return <section className="coverage">
    <div className="section-label"><ListChecks size={18} />程序核查</div>
    <div className="verdict">
      <h2>{passed ? "覆盖完整" : "暂缓比较"}</h2>
      <div className="ratio"><b>{coveredCount.toLocaleString()}</b> / {expectedCount.toLocaleString()} 项</div>
    </div>
    <CoverageMeter covered={coveredCount} expected={expectedCount} />
    <p className="verdict-note">{passed ? "没有缺项、重复或额外记录。比较前仍须核对其他研究条件。"
      : "导出存在" + blocked.join("、") + "，暂不满足共同比较条件。"}</p>
    {!passed && <Issues coverage={coverage} focus={focus} />}
  </section>
}

export function RoleJudgment({ judgment, focus }: { judgment: Judgment; focus: Focus }) {
  const { diagnosis, scope } = judgment
  return <section className="judgment">
    <h2><ScanText size={19} />数据角色诊断</h2>
    {diagnosis.findings.map(({ id, citation }) => citation ?
      <button key={id} className="quote" onClick={() => focus({ slot: "log", line: citation.line })}>
        <span>日志第 {citation.line} 行 <ArrowUpRight size={14} /></span>
        <code>{citation.quote}</code>
      </button> : <p key={id} className="unexplained">{id} 在本次片段中未找到解释。</p>)}
    <p className="explanation">{diagnosis.explanation}</p>
    <p className="limit">仅依据获准的日志片段，尚未核实根因或其他导出。
      {scope.missingOmitted > 0 && <>另有 {scope.missingOmitted} 个缺项未交给角色。</>}
      {scope.truncated && <>片段省略了 {scope.omitted.count} 行。</>}</p>
    <div className="next-step"><b>建议</b>{nextSteps[diagnosis.nextStep]}</div>
  </section>
}

export function Delivery({ report, save }: { report: Report; save: () => Promise<void> }) {
  const judgment = report.judgment
  const [saving, setSaving] = useState(false)
  return <section className="delivery">
    <div className="section-label"><ShieldCheck size={18} />正式报告
      <button className="quiet" disabled={saving} onClick={async () => {
        setSaving(true)
        try { await save() } finally { setSaving(false) }
      }}><Download size={15} />{saving ? "正在保存" : "保存报告"}</button>
    </div>
    <div className="report-meta"><span>{report.source === "program" ? "由程序生成" : "程序核查与数据角色诊断"}</span>
      <span>{when(report.deliveredAt)}</span></div>
    <div className="report-id">报告号 <span data-testid="report-id">{report.reportId}</span>
      <CopyButton name="报告号" value={report.reportId} /></div>
    <details>
      <summary>验收与执行记录<ChevronDown size={16} /></summary>
      <p><Check size={15} />原件复算一致{judgment && "，已核对诊断范围与逐项依据"}。</p>
      <dl>
        <dt>核查编号</dt><dd>{report.checkId}</dd>
        <dt>验收编号</dt><dd>{report.acceptance.id}</dd>
        <dt>核查规则</dt><dd>{report.acceptance.ruleRevision}</dd>
        <dt>验收规则</dt><dd>{report.acceptance.checker}</dd>
        {judgment && <>
          <dt>判断编号</dt><dd>{judgment.id}</dd>
          <dt>角色版本</dt><dd>{judgment.roleRevision}</dd>
          <dt>本机模型</dt><dd>{judgment.model}</dd>
          <dt>日志行号</dt><dd>{judgment.scope.lines.join("、")}</dd>
          <dt>派发编号</dt><dd>{judgment.operationId}</dd>
        </>}
        <dt>计算作业</dt><dd>{report.computeRuns} 项</dd>
      </dl>
    </details>
  </section>
}
