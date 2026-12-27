import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react"
import { useQuery, useQueryClient } from "@tanstack/react-query"
import { Check, CirclePause, FileText, History, RefreshCw, UsersRound } from "lucide-react"
import { HttpError } from "../api.mts"
import { Busy, compact, errorText, when } from "../shared"
import { MaterialError, type Navigate, type Study } from "./model.mts"
import { Evidence, focusEvidence, References } from "./InquiryEvidence"
import { Intake, SourceDialog } from "./InquiryMaterials"
import {
  assignments, operations, reasons, states, tools, type Desk, type Inquiry, type Selection, type Turn,
} from "./inquiry.mts"
import "./inquiry.css"

type Props = { desk: Desk; study: Study; selected: string; navigate: Navigate }
type Send = (command: object) => void

function working(state?: string) {
  return state === "running" || state === "unavailable"
}

function explanation(last: Turn) {
  return last.reason ? reasons[last.reason] ?? "请核对当前操作" : ""
}

function Receipts({ run }: { run: Inquiry }) {
  const calls = run.turns.filter(t => t.requests === 1).length
  return <details className="iq-receipts">
    <summary>调用记录 · 已确认 {calls} 次</summary>
    <p>各成员共用本机模型 {run.model}，本轮最多 {run.maxTurns} 次。成员意见不代表独立复核。</p>
    {run.turns.map(t => <div key={t.operationId}>
      <b>{t.step} · {t.name} · {operations[t.status]}</b>
      {t.reason && <p>{explanation(t)}</p>}
      <p>{when(t.at)} · {t.requests === null ? "待确认" : t.requests + " 次请求"}</p>
      {t.inputTokens != null && <p>输入 {t.inputTokens}，输出 {t.outputTokens ?? "—"} 个 token</p>}
      <p>操作号 <code>{t.operationId}</code></p>
    </div>)}
  </details>
}

function Progress({ run, busy, send, show }: { run: Inquiry; busy: boolean; send: Send; show: (s: Selection) => void }) {
  const lead = run.turns[0]
  const last = run.turns.at(-1)!
  const decision = last.answer?.move
  const correcting = run.turns.at(-2)?.status === "revise"
  const stage = correcting ? "在核对上次的表述" : last.step === 1 ? "在拆解问题" :
    last.actor === "lead" ? "在判断下一步" : "在查阅结果"
  const messages = {
    unavailable: "这一步还没发出请求。启动本机模型后可从这里继续。",
    unknown: "没收到确定的回执。请保留调用记录中的操作号，先核实这次请求。",
    stopped: "已停止派工。已经发出的请求可能仍在执行，迟到的结果不会改变本轮记录。",
    invalid: (explanation(last) || "模型未交回合格答复") + "。已保存此前的工具结果。",
    rejected: "本机模型拒绝了请求。请检查模型配置。",
    withheld: "原件、授权或可发送的内容有变化，请核对材料后重新开始。",
  }
  return <div className="iq-outcome" data-state={run.state}>
    {decision && decision.action !== "assign" ? <>
      <h2>{decision.action === "needs_input" ? <CirclePause size={18}/> : <Check size={18}/>}
        {lead.name}的判断{decision.action === "needs_input" && " · 还需补充材料"}</h2>
      <p>{decision.summary}</p>
      {decision.next.trim() && !/^(无|暂无)[。.]?$/.test(decision.next.trim()) && <div className="iq-next">
        <strong>{decision.action === "needs_input" ? "待补材料" : "下一步建议"}</strong><p>{decision.next}</p>
      </div>}
      <References run={run} show={show}/>
    </> : run.state === "running" ? <>
      <Busy>{last.name}正{stage}</Busy>
      <p className="iq-small">离开页面后，团队会继续处理这一轮。</p>
    </> : <div role="status">
      <h2>{states[run.state]}</h2>
      {run.state in messages && <p>{messages[run.state as keyof typeof messages]}</p>}
    </div>}
    {working(run.state) && <div className="iq-actions">
      {run.state === "unavailable" && <button className="primary" disabled={busy}
        onClick={() => send({ action: "resume", id: run.id, operationId: last.operationId })}>继续本轮</button>}
      <button className="rs-plain" disabled={busy} onClick={() => send({ action: "stop", id: run.id })}>停止本轮</button>
    </div>}
  </div>
}

function RecordAside({ run, preview, navigate }: {
  run: Inquiry; preview: (selection: Selection) => void; navigate: Navigate
}) {
  const plan = run.turns[0].answer?.plan
  const work = assignments(run)
  return <aside className="iq-aside">
    {plan && <section><h2>{run.turns[0].name}拆出的问题</h2><ol>
      {plan.map((item, i) => <li key={i}>{item}</li>)}
    </ol></section>}
    {!!work.length && <section className="iq-path"><h2>实际分工</h2>
      {work.map(({ assignee, evidence }, index) =>
        <button className="link" key={evidence.id} onClick={() => focusEvidence(evidence.id)}>
          <span>{index + 1}</span>{assignee} · {tools[evidence.query.tool]} · {evidence.query.source}</button>)}
    </section>}
    <section><h2>本轮材料</h2>
      {run.sources.map(source => <button className="iq-file-name" key={source.id}
        onClick={() => preview({ source })}>
        <FileText size={15}/><span>{source.id} · {source.name}</span>
        <small>{run.turns.some(t => t.observation?.query.source === source.id) ? "已查" : "未查"}</small>
      </button>)}
      {run.parent && <button className="link iq-parent" onClick={() => navigate({ inquiry: run.parent! })}>
        <History size={15}/>查看调整前的记录</button>}
    </section>
    <Receipts run={run}/>
  </aside>
}

export function InquiryPage({ desk, study, selected, navigate }: Props) {
  const cache = useQueryClient()
  const title = useRef<HTMLDivElement>(null)
  const live = useRef(true)
  const [edit, setEdit] = useState(false)
  const [selection, setSelection] = useState<Selection>()
  const [busy, setBusy] = useState(false)
  const [denied, setDenied] = useState(false)
  const [problem, setProblem] = useState("")
  const [uncertain, setUncertain] = useState<object>()
  const query = useQuery({
    queryKey: ["inquiry", study.id, selected],
    queryFn: ({ signal }) => desk.inquiries(study.id, selected, signal),
    retry: false, gcTime: 0, refetchOnWindowFocus: "always",
    refetchInterval: q => !q.state.error && q.state.data?.current?.state === "running" ? 1000 : false,
  })
  const history = query.data?.history ?? []
  const latest = study.latestInquiry
  const run = query.data?.current ?? undefined
  const active = working(latest?.state)
  const newRound = selected === "new" && !active && !working(run?.state)
  const header = run?.id
  useLayoutEffect(() => {
    title.current?.focus({ preventScroll: true })
    title.current?.closest(".rs-work")?.scrollTo(0, 0)
  }, [header, edit, newRound])
  useEffect(() => {
    live.current = true
    return () => { live.current = false }
  }, [])
  useEffect(() => {
    if (run) void cache.invalidateQueries({ queryKey: ["research", study.id] })
  }, [cache, study.id, run?.id, run?.state])
  const access = useCallback((error: unknown) => {
    if (error instanceof HttpError && [401, 403, 404].includes(error.status)) {
      setSelection(undefined)
      setEdit(false)
      setUncertain(undefined)
      setDenied(true)
      void cache.invalidateQueries({ queryKey: ["research", study.id] })
    }
  }, [cache, study.id])
  useEffect(() => { if (query.error) access(query.error) }, [query.error, access])
  async function send(body: object) {
    if (busy) return
    setBusy(true)
    setProblem("")
    try {
      const result = await desk.investigate(study.id, body)
      await cache.invalidateQueries({ queryKey: ["research", study.id] })
      if (!live.current) return
      setUncertain(undefined)
      if ("action" in body && body.action === "start") navigate({ inquiry: result.id })
      else if (denied) navigate({ inquiry: "new" })
      else await query.refetch()
    } catch (error) {
      if (!live.current) return
      if (error instanceof MaterialError) {
        setProblem("第 " + error.file + " 份材料，第 " + error.line + " 行。" + error.message)
      } else if (error instanceof HttpError && error.status < 500) {
        setUncertain(undefined)
        access(error)
        setProblem(error.status === 409 ? "课题或本轮已有变化，请刷新后核对。" :
          error.status === 413 ? "提交内容太大，请减少材料。" : errorText(error))
        if (error.status === 409) {
          void query.refetch()
          void cache.invalidateQueries({ queryKey: ["research", study.id] })
        }
      } else {
        setUncertain(body)
        setProblem("没收到提交回执。可先查看最近一轮，或用原请求重试。")
      }
    } finally { if (live.current) setBusy(false) }
  }
  const blocked = !!query.error || denied
  const showIntake = !run || edit || newRound
  if (query.isPending && !denied) return <div className="iq"><Busy>正在打开研究记录</Busy></div>
  if (blocked && !(newRound && denied)) return <div className="iq">
    <h1>这轮研究暂时无法读取</h1>
    <p role="alert">{denied ? "请核对课题和原件的查看权限。" : errorText(query.error)}</p>
    <div className="iq-actions">
      <button className="secondary" onClick={async () => {
        const result = await query.refetch()
        if (!result.error) setDenied(false)
      }}>重新读取</button>
      {active ? <button className="link" disabled={busy} onClick={() => send({ action: "stop", id: latest!.id })}>
        停止本轮</button> : <button className="link" onClick={() => navigate({ inquiry: "new" })}>用新材料开始</button>}
    </div>
    {problem && <p className="iq-error">{problem}</p>}
  </div>
  return <div className="iq">
    <div className="iq-header" tabIndex={-1} ref={title}>
      <strong><UsersRound size={17}/>团队研究</strong>
      {!showIntake && <span>{when(run.at)} · {states[run.state]}</span>}
      {history.length > 0 && !blocked && <label><History size={15}/>研究记录
        <select aria-label="研究记录" value={run && !newRound ? run.id : "new"}
          onChange={e => { setEdit(false); navigate({ inquiry: e.target.value }) }}>
          {newRound && <option value="new">新一轮</option>}
          {history.map(h => <option key={h.id} value={h.id}>
            {when(h.at)} · {states[h.state]} · {compact(h.id).slice(-4)}</option>)}
        </select>
      </label>}
    </div>
    {uncertain && <div className="iq-uncertain">
      <p role="alert">{problem}</p>
      <button className="secondary" disabled={busy} onClick={() => send(uncertain)}>用原请求重试</button>
      <button className="link" onClick={() => { setUncertain(undefined); setEdit(false); setProblem("")
        if (selected === "latest") void query.refetch()
        else navigate({ inquiry: "latest" }) }}>查看最近一轮</button>
    </div>}
    {showIntake ? <Intake study={study} busy={busy || !!uncertain} previous={edit ? run : undefined}
      problem={uncertain ? "" : problem} preview={setSelection} cancel={edit || (newRound && run) ? () => {
        setProblem(""); setEdit(false)
        if (newRound) navigate({ inquiry: "latest" })
      } : undefined}
      start={materials => send({
        action: "start", id: crypto.randomUUID().replaceAll("-", ""), revision: study.revision,
        consent: "local_inquiry_9", materials, parent: edit ? run?.id : undefined,
      })}/> : <div className="iq-grid">
        <div className="iq-main">
          <h1>{run.question}</h1>
          {run.question !== study.goal && <p className="iq-small">这是当时的研究问题。课题现已更新。</p>}
          <Progress run={run} send={send} busy={busy || !!uncertain} show={setSelection}/>
          {!uncertain && problem && <p role="alert" className="iq-error">{problem}</p>}
          {!working(run.state) && <div className="iq-actions">
            {active ? <button className="link" onClick={() => navigate({ inquiry: latest!.id })}>回到进行中的研究</button> : <>
              <button className="secondary" onClick={() => { setEdit(true); setProblem("") }}>
                <RefreshCw size={15}/>调整材料再研究</button>
              <button className="rs-plain" onClick={() => navigate({ inquiry: "new" })}>用新材料开始</button>
            </>}
          </div>}
          <Evidence run={run} show={setSelection}/>
        </div>
        <RecordAside run={run} preview={setSelection} navigate={navigate}/>
      </div>}
    {selection && <SourceDialog selection={selection} desk={desk} study={study.id} run={run?.id}
      close={() => setSelection(undefined)} onDenied={access}/>}
  </div>
}
