import { useEffect, useState, type ReactNode } from "react"
import { ArrowRight, ArrowUpRight, Check, ChevronRight, FileText, History } from "lucide-react"
import { createTaskReader } from "../../task-reader.mts"
import { HttpError, projectId, type Api } from "../api.mts"
import { revisedExport } from "../examples"
import { Busy, Dialog, errorText, modelDestination, states } from "../shared"
import type { Study } from "./model.mts"
import { useOriginal, type Selection } from "../Sources"
import { activeChecks, logDifference, type Check as Result, type Revision, type Run } from "./trial.mts"

export type PickSource = (c: Result, target: Selection) => void

function Priority({ run, source }: { run: Run; source: PickSource }) {
  const lead = run.turns.find(t => t.version === run.version && t.answer?.action === "finish")
  const id = lead?.answer?.focusId
  if (!id || !lead) return null
  const matches = activeChecks(run).flatMap(c => {
    const row = c.result?.failed.find(f => f.id === id)
    return row ? [{ check: c, line: row.line }] : []
  })
  if (!matches.length) return null
  function showEvidence() {
    const panel = document.getElementById("trial-evidence-" + lead!.operationId) as HTMLDetailsElement | null
    if (panel) {
      panel.open = true
      panel.querySelector("summary")?.focus()
      panel.scrollIntoView({ block: "center" })
    }
  }
  return <section className="trial-priority" aria-label="优先回查">
    <h2>{lead.name}建议先查 {id}</h2>
    <p>{matches.map(m => m.check.name).join("、")}{matches.length > 1 && "都"}有记录，但没读出主答案。</p>
    <div>{matches.map(({ check, line }) => <button className="link" key={check.taskId}
      onClick={() => source(check, { slot: "predictions", line })}>
      {check.name}第 {line} 行<ArrowUpRight size={13}/></button>)}
      <button className="link" onClick={showEvidence}>看团队依据<ChevronRight size={14}/></button></div>
  </section>
}

export function Results({ run, source, report }: {
  run: Run; source: PickSource; report: (id: string) => void
}) {
  const checks = activeChecks(run)
  return <section aria-label="分组结果">
    <table className="trial-table">
      <thead><tr><th>读法</th><th>有记录</th><th>读出主答案</th><th>距 {run.minimum} 道</th></tr></thead>
      <tbody>{checks.map(c => {
        const r = c.result
        const n = r?.parsed
        const gap = n == null ? null : run.minimum - n
        return <tr key={c.taskId}>
          <th scope="row"><button className="link" disabled={!r} id={"trial-report-" + c.taskId}
            aria-label={c.name + (c.reportId ? "的覆盖报告" : "的核查记录")} onClick={() => report(c.taskId)}>
            {c.name}<ArrowUpRight size={14}/></button></th>
          <td>{r?.covered === undefined ? r ? "待更正" : states[c.state] : r.covered + "/" + run.expected}</td>
          <td><div className="trial-count">
            {n != null && <span className="trial-track" aria-hidden="true">
              <i style={{ width: n / run.expected * 100 + "%" }}/>
              <b style={{ left: run.minimum / run.expected * 100 + "%" }}/>
            </span>}
            <strong>{n == null ? "—" : n + "/" + run.expected}</strong>
          </div></td>
          <td>{gap === null ? "—" : gap > 0 ? <span className="trial-warn">差 {gap} 道</span> :
            <span className="trial-met"><Check size={15}/>{gap < 0 ? "多 " + -gap + " 道" : "刚好"}</span>}</td>
        </tr>
      })}</tbody>
    </table>
    <p className="trial-hint">点组名看核查记录。能读出主答案，答得对不对还要另查。</p>
    <Priority run={run} source={source}/>
    {checks.map(c => {
      const mismatch = c.result?.logMismatch
      const issue = c.result?.issue
      return mismatch || issue ? <button key={c.taskId} className="link trial-row-link"
        onClick={() => source(c, { slot: mismatch ? "log" : issue!.slot, line: (mismatch ?? issue)!.line })}>
        {c.name} · 查看{mismatch ? "日志" : "导出"}第 {(mismatch ?? issue)!.line} 行<ArrowUpRight size={14}/></button> : null
    })}
    {checks.some(c => c.result?.failed.length) && <div className="trial-failures">
      <h2>哪些题没读出主答案？</h2>
      <p className="trial-hint">点题号核对导出原行。缺少的题单独记。</p>
      {checks.map(c => c.result?.failed.length ? <div className="trial-failure" key={c.taskId}>
        <span>{c.name}</span><div>
          {c.result.failed.map(f => <button key={f.id} aria-label={c.name + " " + f.id + "，导出第 " + f.line + " 行"}
            title={"导出第 " + f.line + " 行"} onClick={() => source(c, { slot: "predictions", line: f.line })}>
            {f.id}</button>)}
        </div>
      </div> : null)}
    </div>}
    {run.checks.filter(c => c.change).map(c => {
      const previous = run.checks.find(p => p.taskId === c.change!.previousTaskId)!
      const added = c.change!.added
      return <div key={c.taskId} className="trial-change">
        <History size={17}/>
        <div><strong>{c.name}{added?.length ? "补回了 " + added.join("、") : "已换用新版"}</strong>
          <p>有记录 {previous.result?.covered ?? "待查"} → {c.result?.covered ?? "核对中"}，
            可解析 {previous.result?.parsed ?? "待查"} → {c.result?.parsed ?? "核对中"}。</p>
          <button className="link" id={"trial-report-" + previous.taskId} onClick={() => report(previous.taskId)}>
            查看旧版{previous.reportId ? "报告" : "核查"}<ChevronRight size={14}/></button>
          <button className="link" onClick={() => source(previous, { slot: "log" })}>查看旧日志</button>
        </div>
      </div>
    })}
  </section>
}

export function LogEntry({ check: c, api, bearer, study, source, refresh, disabled, onDenied, children }: {
  study: Study
  check: Result; api: Api; bearer: string; source: PickSource; refresh: () => void
  disabled: boolean; onDenied: (error: unknown) => void; children?: ReactNode
}) {
  const { data, error } = useOriginal(api, c.inputs.log)
  const [sending, setSending] = useState(false)
  const [unknown, setUnknown] = useState(false)
  const [submitted, setSubmitted] = useState<number>()
  const index = data?.findIndex(s => c.result?.missing?.some(id => s.startsWith(id + " skipped: "))) ?? -1
  const line = index + 1
  useEffect(() => { if (error) onDenied(error) }, [error, onDenied])
  const canAsk = c.state === "Waiting" && ["diagnosis", "diagnosis_executor"].includes(c.waitingFor[0])
  // HTTP acceptance can precede the first background state change. Poll reads only.
  useEffect(() => {
    if (submitted === undefined || submitted !== c.revision) return
    const poll = window.setInterval(refresh, 1000)
    const timeout = window.setTimeout(() => {
      setSubmitted(undefined)
      setUnknown(true)
    }, 15000)
    return () => { window.clearInterval(poll); window.clearTimeout(timeout) }
  }, [submitted, c.revision, refresh])
  async function ask() {
    if (sending || !canAsk || unknown || submitted === c.revision) return
    setSending(true)
    try {
      const reader = createTaskReader(api.read)
      const result = await reader.refresh({ projectId, taskId: c.taskId, bearer })
      if (result?.status !== "loaded" || result.task.inputs.log !== c.inputs.log) throw new Error()
      if (result.task.diagnosisModel?.modelBinding !== study.modelBinding) throw new HttpError(409)
      await api.diagnose(result.task, line, line)
      setSubmitted(c.revision)
    } catch (err) {
      setUnknown(true)
      onDenied(err)
    } finally {
      setSending(false)
      refresh()
    }
  }
  return <section className="trial-log">
    <h2>导出时发生了什么？</h2>
    {error ? <p role="alert">{errorText(error)}</p> : !data ? <Busy>正在读日志</Busy> : <>
      <button className="link" onClick={() => source(c, { slot: "log", line: line || undefined })}>
        <FileText size={15}/>{c.name}日志{line ? "第 " + line + " 行" : ""}<ArrowUpRight size={14}/></button>
      {line > 0 && <>
        <blockquote>{data[index]}</blockquote>
        <p>这次导出跳过了这道题。{children ? "还有一份新版，可以看看是否补上了。" : "请核对其他版本。"}</p>
      </>}
      {children}
      {line > 0 && <>
        {c.reportId ? <p className="trial-met"><Check size={15}/>诊断报告已保存，点组名查看引用。</p> :
          submitted === c.revision || c.diagnosisTrace?.status === "in_flight" ?
            <Busy>正在核对第 {line} 行</Busy> :
          unknown ? <p>回执还没确认。请打开{c.name}的核查记录查看。</p> :
          canAsk ? <div>
            <button className="link" disabled={sending || disabled} onClick={ask}>请数据核查员核对第 {line} 行</button>
            <span className="trial-hint">仅向 {modelDestination(study)} 发送一次计数、版本号、缺项和这一行。</span>
            {c.waitingFor[0] === "diagnosis_executor" && <p>模型尚未就绪。</p>}
          </div> : <p>{c.state === "Review" ? "正在验收日志引用" : c.state === "Reconcile" ?
            "等待核实诊断回执，可在核查记录中查看操作号。" : "完整进度见该组核查记录。"}</p>}
      </>}
    </>}
  </section>
}

type Replacement = { predictions: string; log: string }

export function RevisionDialog({ base, expected, initial, preview, close, confirm, busy, problem }: {
  base: Result; expected: number; initial?: { data: Replacement; change: Revision }; preview: (data: Replacement) => Promise<Revision>
  close: () => void; confirm: (data: Replacement, digest: string) => void; busy: boolean; problem: string
}) {
  const [loaded, setLoaded] = useState(initial)
  const [files, setFiles] = useState<Partial<Record<keyof Replacement, File>>>({})
  const [error, setError] = useState("")
  const [reading, setReading] = useState(false)
  const change = loaded?.change
  async function compare() {
    if (!files.predictions || !files.log) return
    setReading(true)
    setError("")
    try {
      const decode = async (file: File) => {
        if (file.size > 16000) throw new HttpError(413)
        return new TextDecoder("utf-8", { fatal: true, ignoreBOM: true }).decode(await file.arrayBuffer())
      }
      const data = { predictions: await decode(files.predictions), log: await decode(files.log) }
      setLoaded({ data, change: await preview(data) })
    } catch (err) {
      setError(err instanceof HttpError && err.status === 413 ? "演示请选 16 KB 以内的合成小文件。" :
        err instanceof HttpError && err.status === 409 ? "文件相同或本轮已更新。请关闭后重新核对。" :
          "请选配套的 UTF-8 导出和日志。题号须与清单一一对应，score 只能是 0 或 1。")
    } finally { setReading(false) }
  }
  return <Dialog title={base.name + " · 换版预览"} close={close} className="trial-dialog">
    {loaded && change ? <>
      <div className="trial-delta"><span>可解析</span><b>{change.fromParsed ?? "待查"}</b><ArrowRight size={20}/>
        <b>{change.toParsed} 道</b></div>
      <p>{change.added === null ? "旧版题号或格式有误，无法逐条对照。" :
        [change.added?.length ? "增加 " + change.added.join("、") : "题号没变",
          change.changed?.length ? "解析标记变化 " + change.changed.join("、") : "原有标记没变"].join("，") + "。"}</p>
      <p>{change.logChanged ? "同时换用新版日志。" : "沿用原日志。"}原清单和其他组保持不变，旧版仍可查看。</p>
      {change.logMismatch && <p className="trial-warn" role="alert">
        {logDifference(change.logMismatch, expected, change.toParsed)}请核对文件。换用后需先解决这处差异，才能请团队复查。
      </p>}
      {loaded.data === revisedExport && <p className="trial-hint">合成材料 · complete.csv 和 complete.txt</p>}
      {problem && <p className="error" role="alert">{problem}</p>}
      <div className="actions"><button className="secondary" onClick={close}>取消</button>
        <button className="primary" disabled={busy} onClick={() => confirm(loaded.data, change.digest)}>只重查{base.name}</button></div>
    </> : <form onSubmit={e => { e.preventDefault(); void compare() }}>
      <p>选择同一批题的合成导出和配套日志。导出首行写 id,score，1 表示可解析，0 表示无法解析。</p>
      {(["predictions", "log"] as const).map(key => <label key={key}>{key === "log" ? "日志 · TXT" : "导出 · CSV"}
        <input type="file" required disabled={reading} accept={key === "log" ? ".txt" : ".csv"}
          onChange={e => setFiles({ ...files, [key]: e.target.files?.[0] })}/></label>)}
      {error && <p className="error" role="alert">{error}</p>}
      <div className="actions"><button className="secondary" type="button" onClick={close}>取消</button>
        <button className="primary" disabled={reading}>预览改动</button></div>
    </form>}
  </Dialog>
}
