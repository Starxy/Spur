import { useCallback, useEffect, useMemo, useRef, useState } from "react"
import { useQuery, useQueryClient } from "@tanstack/react-query"
import { ArrowRight, ArrowUpRight, Check, Download, FileCheck2, History, RefreshCw } from "lucide-react"
import { clientFor, HttpError } from "../api.mts"
import { revisedExport, shortAnswers } from "../examples"
import { Busy, Dialog, errorText, saveFile, when } from "../shared"
import { Original, type Selection } from "../Sources"
import { agentFor, researchClient, type Navigate, type Route, type Study } from "./model.mts"
import { activeChecks, brief, finding, type Check as Result, type Journal, type Revision, type Run } from "./trial.mts"
import { LogEntry, Results, RevisionDialog, type PickSource } from "./TrialEvidence"
import { Team } from "./TrialTeam"
import "./trial.css"

type Props = { bearer: string; study: Study; path: Route; navigate: Navigate; returnTo?: string }
type Files = typeof revisedExport
type Draft = { base: Result; version: number; initial?: { data: Files; change: Revision } }

function Introduction({ start, busy }: { start: () => void; busy: boolean }) {
  const rows = shortAnswers.groups[0].predictions.split(/\r?\n/)
  return <>
    <div className="trial-main">
      <h1>{shortAnswers.question}</h1>
      <p className="trial-lead">模型用三种方式回答了同一批 48 道题。批量读文献前，先查每组能否读出至少 <strong>44 道</strong>主答案。</p>
      <dl className="trial-methods">
        {["只看题目和选项，直接作答。", "先看四道示例，再回答同一批题。", "看完示例，先核对角色与语气，再作答。"].map((text, i) =>
          <div key={i}><dt>{shortAnswers.groups[i].name}</dt><dd>{text}</dd></div>)}
      </dl>
      <button className="primary" disabled={busy} onClick={start}>开始核对<ArrowRight size={16}/></button>
      <p className="trial-hint">程序会核对三组导出和日志。遇到缺题，可以换一份导出再查。</p>
    </div>
    <aside className="trial-side">
      <h2>有记录，就能用吗？</h2>
      <p>看直接组的两行导出。逗号前是题号，后面标记了能否读出主答案。</p>
      <div className="trial-example"><code>{rows.find(s => s.endsWith(",1"))}</code>读出了主答案</div>
      <div className="trial-example"><code>{rows.find(s => s.endsWith(",0"))}</code>有记录，没读出主答案</div>
      <p className="trial-hint">过了这一关，还要核对答案对错和原文依据。</p>
    </aside>
  </>
}

function dataPending(run?: Run | null) {
  return run?.state === "checking" || run?.state === "reviewing" ||
    run?.checks.some(c => c.state === "Review" || c.diagnosisTrace?.status === "in_flight")
}

export function Trial({ bearer, study, path, navigate, returnTo }: Props) {
  const desk = useMemo(() => researchClient(bearer), [bearer])
  const api = useMemo(() => clientFor(bearer, fetch, study.id), [bearer, study.id])
  const cache = useQueryClient()
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState("")
  const [draft, setDraft] = useState<Draft>()
  const [original, setOriginal] = useState<{ check: Result; target: Selection }>()
  const [denied, setDenied] = useState(false)
  const [end, setEnd] = useState(false)
  const [startId] = useState(() => crypto.randomUUID().replaceAll("-", ""))
  const live = useRef(true)
  const heading = useRef<HTMLDivElement>(null)
  const query = useQuery<Journal>({
    queryKey: ["trial", study.id, path.trial],
    queryFn: ({ signal }) => desk.runs(study.id, path.trial, signal),
    refetchOnWindowFocus: "always", refetchInterval: q => dataPending(q.state.data?.current) ? 1000 : false,
  })
  const latest = query.data?.current
  // A fresh entry can show the introduction again without creating or abandoning work.
  const run = path.trial === "new" && latest?.state === "closed" ? null : latest
  const refresh = useCallback(() => {
    void cache.invalidateQueries({ queryKey: ["trial", study.id] })
    void cache.invalidateQueries({ queryKey: ["research", study.id] })
  }, [cache, study.id])
  const onDenied = useCallback((error: unknown) => {
    if (error instanceof HttpError && [401, 403, 404].includes(error.status)) {
      setDenied(true)
      setOriginal(undefined)
      setDraft(undefined)
      refresh()
    }
  }, [refresh])
  useEffect(() => {
    live.current = true
    return () => { live.current = false }
  }, [])
  useEffect(() => {
    const link = returnTo && document.getElementById("trial-report-" + returnTo)
    if (link) link.focus()
    else heading.current?.focus({ preventScroll: true })
  }, [run?.id, returnTo])
  useEffect(() => {
    if (run && !dataPending(run)) void cache.invalidateQueries({ queryKey: ["research", study.id] })
  }, [cache, run?.id, run?.state, study.id])

  async function act(body: object) {
    if (busy) return
    setBusy(true)
    setProblem("")
    try {
      const response = await desk.act(study.id, body)
      if (!live.current) return
      setDraft(undefined)
      setEnd(false)
      if ("action" in body && body.action === "start") navigate({ trial: response.id })
      else {
        await query.refetch()
        if (live.current) {
          setDenied(false)
          if ("action" in body && body.action === "end") navigate({ trial: undefined, card: undefined })
          if ("action" in body && (body.action === "decide" || body.action === "confirm")) {
            heading.current?.focus({ preventScroll: true })
            heading.current?.closest(".rs-work")?.scrollTo(0, 0)
          }
        }
      }
      void cache.invalidateQueries({ queryKey: ["research", study.id] })
    } catch (error) {
      if (!live.current) return
      setProblem(error instanceof HttpError && error.status === 409 ? "另一处已更新这轮试跑。请按当前记录继续。" :
        !(error instanceof HttpError) || error.status >= 500 ? "没收到确认。请先刷新查看记录，同一操作可以用原内容重试。" : errorText(error))
      onDenied(error)
      setDraft(undefined)
      refresh()
    } finally { if (live.current) setBusy(false) }
  }
  const order = { id: run?.id, version: run?.version }
  const submit = (command: object) => void act({ ...order, ...command })
  const source: PickSource = (check, target) => setOriginal({ check, target })
  const report = (id: string) => navigate({ trial: run?.id, direct: undefined, report: id })
  const preview = async (base: Result, files: Files): Promise<Revision> =>
    desk.act(study.id, { ...order, action: "preview", taskId: base.taskId, ...files })

  async function showChange(base: Result) {
    if (busy || !run) return
    setBusy(true)
    setProblem("")
    try {
      const change = await preview(base, revisedExport)
      setDraft({ base, version: run.version, initial: { data: revisedExport, change } })
    } catch (error) {
      setProblem(error instanceof HttpError && error.status === 409 ? "这份导出已在使用。请核对当前记录。" : errorText(error))
      onDenied(error)
      refresh()
    } finally { setBusy(false) }
  }
  async function download() {
    const latest = await query.refetch()
    if (!latest.isSuccess || !latest.data.current || !live.current) return
    const fresh = latest.data.current
    saveFile("Spur-三组试跑-" + fresh.id.slice(-8) + ".txt", new Blob([
      brief(fresh, location.origin, study.id),
    ], { type: "text/plain;charset=utf-8" }))
  }
  if (query.isPending) return <div className="rs-loading"><Busy>正在打开试跑记录</Busy></div>
  const canEnd = study.openRun && (!path.trial || path.trial === "latest" || path.trial === study.openRun.id)
  const start = () => void act({ ...shortAnswers, action: "start", id: startId })
  if (query.isError || denied) return <div className="rs-empty">
    <h2>暂时无法打开本轮资料</h2>
    <p>{problem || (denied ? "原件访问权限已变化。" : errorText(query.error))}</p>
    <button className="link" onClick={() => { setDenied(false); refresh() }}>重新读取</button>
    {canEnd && <button className="secondary" onClick={() => setEnd(true)}>结束本轮</button>}
    {study.openRun && !canEnd && <button className="secondary" onClick={() => navigate({ trial: study.openRun!.id })}>继续当前试跑</button>}
    {!study.openRun && (denied || (query.error instanceof HttpError && [403, 404].includes(query.error.status))) &&
      <button className="primary" disabled={busy} onClick={start}>用合成样例开始新一轮</button>}
    {end && <Dialog title="结束本轮试跑？" close={() => setEnd(false)}>
      <p>停止后续复查，保留已有记录。已受理的核查仍会完成。</p>
      <div className="actions"><button onClick={() => setEnd(false)}>取消</button>
        <button className="primary" disabled={busy} onClick={() => act({ action: "end", ...study.openRun })}>确认结束</button></div>
    </Dialog>}
  </div>

  const checks = run ? activeChecks(run) : []
  const gap = checks.find(c => c.result?.missing?.length)
  const outcome = run && finding(run)
  const next = checks.find(c => c.taskId === run?.followUp?.taskId)
  const editable = run?.state === "ready" || run?.state === "needs_input"
  const history = query.data.history
  return <div className="trial" data-state={run?.state}>
    <div className="trial-top" ref={heading} tabIndex={-1}>
      <span><FileCheck2 size={17}/>短答试跑 <span>合成数据</span></span>
      {history.length > (run ? 1 : 0) && <label><History size={15}/>历史
        <select aria-label="切换试跑记录" value={run?.id ?? ""} onChange={e => navigate({ trial: e.target.value })}>
          {!run && <option value="">选择上次试跑</option>}
          {history.map(h => <option key={h.id} value={h.id}>{when(h.at)} · {h.id.slice(-4)}</option>)}
        </select></label>}
      {run && run.state !== "checking" && <button className="link" onClick={download}><Download size={15}/>下载组会简报</button>}
    </div>
    {problem && !draft && <div className="trial-problem" role="alert">{problem}</div>}
    <div className="trial-sheet">
      {run && outcome ? <>
        <div className="trial-main">
          <div role="status">
            <h1>{outcome.title}</h1>
            <p className="trial-lead">{outcome.detail}</p>
          </div>
          <Results run={run} report={report} source={source}/>
          {editable && <details className="trial-other">
            <summary>换用自己的合成导出</summary>
            <p className="trial-hint">保留题号清单，只重查所选的一组。</p>
            {checks.map(c => <button className="link" key={c.taskId}
              onClick={() => { setProblem(""); setDraft({ base: c, version: run.version }) }}>更换{c.name}</button>)}
          </details>}
        </div>
        <aside className="trial-side">
          {run.state === "checking" && <div><Busy>正在核对原件</Busy>
            <p className="trial-hint">同一批 {run.expected} 道题，每组至少 {run.minimum} 道可解析。</p></div>}
          {run.state === "needs_input" && gap && <>
            <LogEntry key={gap.taskId} check={gap} api={api} bearer={bearer} study={study} source={source}
              refresh={refresh} onDenied={onDenied} disabled={busy}>
              {gap.position === 2 && gap.version === 1 &&
                <button className="primary" aria-disabled={busy} onClick={() => showChange(gap)}>查看新版变化<ArrowRight size={16}/></button>}
            </LogEntry>
          </>}
          {run.state === "closed" && <div className="trial-action">
            <h2><Check size={19}/>{run.decision?.choice === "follow_up" ? "已安排回查" : "本轮已结束"}</h2>
            <p>{run.decision?.assignment ?
              run.decision.assignment.name + "的任务“" + run.decision.assignment.title + "”已加入「待开展」。任务卡里有题号和原始导出。" :
              "已有的核查和决定可从这里查回。"}</p>
            {run.decision?.cardId && <button className="primary"
              onClick={() => navigate({ view: "board", card: run.decision?.cardId ?? undefined, trial: undefined })}>
              打开回查任务<ArrowUpRight size={16}/></button>}
            {study.openRun ? <button className="link" onClick={() => navigate({ trial: study.openRun!.id })}>继续当前试跑</button> :
              <button className="link" disabled={busy} onClick={start}><RefreshCw size={14}/>再试一轮</button>}
          </div>}
          <Team key={run.version} run={run} study={study} busy={busy} submit={submit}/>
          {editable && <div className="trial-action">
            {run.state === "ready" && <>
              <h2>下一步</h2>
              <p>{next ? "请找回" + next.name + "这 " + next.result!.failed.length + " 道题的原答，逐条核对是没有作答，还是解析程序漏读。"
                : run.summary?.conflicts.length ? "请先找回同一次导出的日志。" : "核对评分规则和原文后，再决定是否扩量。"}</p>
            </>}
            {next && <button className="primary" disabled={busy} onClick={() => submit({ action: "decide", choice: "follow_up" })}>
              给{agentFor(study, "data")?.name}建一项回查任务</button>}
            <button className="link" disabled={busy} onClick={() => submit({ action: "decide", choice: "save" })}>
              只保存记录并结束</button>
          </div>}
        </aside>
      </> : <Introduction start={start} busy={busy}/>}
    </div>
    {draft && run?.version === draft.version && <RevisionDialog {...draft} expected={run.expected} busy={busy} problem={problem}
      close={() => setDraft(undefined)} preview={files => preview(draft.base, files)}
      confirm={(files, digest) => submit({ action: "confirm", taskId: draft.base.taskId, ...files, digest })}/>}
    {original && <Dialog title={original.check.name + " · 核对原行"} close={() => setOriginal(undefined)} className="trial-source">
      <Original api={api} inputs={original.check.inputs} target={original.target}
        select={target => setOriginal({ ...original, target })} onDenied={onDenied}/>
    </Dialog>}
  </div>
}
