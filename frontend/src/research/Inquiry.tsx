import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react"
import { useQuery, useQueryClient } from "@tanstack/react-query"
import { CirclePause, Download, FileText, History, MessageSquareText, RefreshCw, UsersRound } from "lucide-react"
import { HttpError } from "../api.mts"
import { Busy, compact, errorText, modelDestination, saveFile, when } from "../shared"
import { MaterialError, type Navigate, type Study } from "./model.mts"
import { Evidence, focusEvidence, References } from "./InquiryEvidence"
import { Delivery, Findings, ReviewFlags, TeamCites, TeamEvidence } from "./TeamEvidence"
import { Intake, SourceDialog } from "./InquiryMaterials"
import {
  assignments, goalStates, isTeamResult, operations, reasons, states, submittedAnswer, tools,
  type Desk, type Inquiry, type Selection, type Turn,
} from "./inquiry.mts"
import "./inquiry.css"

type Props = { desk: Desk; study: Study; selected: string; navigate: Navigate; openTools: () => void }
type Send = (command: object) => void

function working(state?: string) {
  return state === "running" || state === "unavailable"
}

function explanation(last: Turn) {
  const items = [...(last.fieldErrors ?? [])]
  if (last.unverified?.length) items.push("待核实 " + last.unverified.join("、"))
  const detail = items.length ? "（" + items.join("，") + "）" : ""
  return last.reason ? (reasons[last.reason] ?? "请核对当前操作") + detail : ""
}

function usage(run: Inquiry, id: string) {
  const coverage = run.coverage?.[id]
  if (coverage?.complete) return "原文已读完"
  if (coverage?.readLines) return "原文已读 " + coverage.readLines + " 行"
  let supplied = false
  for (const { observation: obs } of run.turns) {
    if (!obs) continue
    if (!isTeamResult(obs)) {
      if (obs.query.source === id) return "已查"
    } else if (!obs.error && obs.sources.includes(id)) {
      const tool = obs.originalQuery?.tool ?? obs.query.tool
      if (tool === "python" || tool === "analysis_job") {
        if (obs.facts.access?.sources.includes(id)) return "Python 已读取"
        supplied = true
      }
      else if (tool !== "sql" || !obs.facts.tables || obs.facts.tables.includes(id)) return coverage ? "已查询" : "已查"
    }
  }
  return supplied ? "已提供给 Python" : "未查"
}

function Receipts({ run }: { run: Inquiry }) {
  const calls = run.turns.filter(t => t.requests === 1).length
  return <details className="iq-receipts">
    <summary>调用记录 · 已确认 {calls} 次</summary>
    <p>各成员共用 {modelDestination(run)}，本轮最多请求 {run.maxTurns} 次。成员意见不代表独立复核。</p>
    {run.calling && <p>{run.provider} · {run.calling === "functions" ? "原生函数调用" : "结构化输出"}</p>}
    {run.modelDigest && <p>{run.modelUrl ? "服务配置摘要" : "模型版本"} <code>{run.modelDigest}</code></p>}
    {run.turns.map(t => <div key={t.operationId}>
      <b>{t.step} · {t.phase === "review" ? "核对" + t.name + "的答复" : t.name} · {operations[t.status]}</b>
      {t.reason && <p>{explanation(t)}</p>}
      <p>{when(t.at)} · {t.requests === null ? "待确认" : t.requests + " 次请求"}</p>
      {t.inputTokens != null && <p>输入 {t.inputTokens}，输出 {t.outputTokens ?? "—"} 个 token</p>}
      <p>操作号 <code>{t.operationId}</code></p>
      {t.functionCall && <p>函数 {t.functionCall.name} · <code>{t.functionCall.id}</code></p>}
      {t.trace && <details>
        <summary>核对数据摘要</summary>
        {t.trace.requestSha256 && <p>请求 <code>{t.trace.requestSha256}</code></p>}
        {t.trace.responseSha256 && <p>响应 <code>{t.trace.responseSha256}</code></p>}
        {t.trace.recordHash && <p>操作记录 <code>{t.trace.recordHash}</code></p>}
      </details>}
    </div>)}
  </details>
}

function GoalProgress({ run, jump }: { run: Inquiry; jump: (id: string) => void }) {
  const [open, setOpen] = useState(false)
  const goal = run.objective
  if (!goal) return null
  const met = goal.items.filter(i => i.status === "met").length
  const reviewed = run.turns.filter(t => t.answer?.decision).length
  return <section className="tm-goal" aria-label="本轮目标">
    {goal.lastCheck && run.state !== "completed" && <p className="tm-stop-reason">
      <b>{submittedAnswer(run) ? "结束原因" : "上次核对"}</b>{goal.lastCheck}</p>}
    <details onToggle={e => setOpen(e.currentTarget.open)}>
      <summary><strong>逐项核对</strong> · {met} / {goal.items.length} 已回应</summary>
      <p className="iq-small">本轮已核对 {reviewed} 份答复。核对使用同一模型，判断仍需人工复核。</p>
      <ol>{goal.items.map(item => <li key={item.id}>
        <div><b data-state={item.status}>{goalStates[item.status]}</b>{item.text}</div>
        {open && item.quote && <blockquote>答复原句　{item.quote}</blockquote>}
        {item.reason && <p>{item.reason}</p>}
        {item.cites.map(ref => <button key={ref} className="link" onClick={() => jump(ref)}
          aria-label={item.id + " 查看依据 " + ref}>{ref}</button>)}
      </li>)}</ol>
    </details>
  </section>
}

function Progress({ run, busy, send, show, jump }: {
  run: Inquiry; busy: boolean; send: Send; show: (s: Selection) => void; jump: (id: string) => void
}) {
  const lead = run.turns[0]
  const last = run.turns.at(-1)!
  const submitted = submittedAnswer(run)
  const decision = submitted?.answer?.move
  const recent = run.turns.findLast(t => isTeamResult(t.observation))
  const retained = run.turns.findLast(t => isTeamResult(t.observation) && !t.observation.error)?.observation
  const correcting = run.turns.at(-2)?.status === "revise"
  const stage = last.job?.state === "queued" ? "在等待后台计算" :
    last.job?.state === "running" ? "在离线容器中计算" :
    correcting ? "在核对上次的表述" : last.step === 1 ? "在拆解问题" :
    last.actor === "lead" ? "在判断下一步" : "在研究受托问题"
  const messages = {
    unavailable: "这一步还没发出请求。检查模型服务和凭据后可从这里继续。",
    unknown: "没收到确定的回执。请保留调用记录中的操作号，先核实这次请求。",
    stopped: "已停止派工。已经发出的请求可能仍在执行，迟到的结果不会改变本轮记录。",
    invalid: (explanation(last) || "模型未交回合格答复") + (recent ? "。已保存此前的工具结果。" : "。"),
    rejected: "模型服务拒绝了请求。请检查模型配置。",
    withheld: "原件、授权或可发送的内容有变化，请核对材料后重新开始。",
  }
  return <div className="iq-outcome" data-state={run.state}>
    {submitted && decision && "summary" in decision ? <>
      <h2>{run.state === "completed" || run.state === "answered" ? <MessageSquareText size={18}/> : <CirclePause size={18}/>}
        {run.objective && run.state !== "completed" ? "候选答复 · " + states[run.state] : lead.name + "的判断"}
        {!run.objective && decision.action === "needs_input" && " · 还需补充材料"}
        {!run.objective && decision.action === "partial" && " · 部分完成"}</h2>
      <GoalProgress run={run} jump={jump}/>
      <ReviewFlags turn={submitted} jump={jump}/>
      <Findings run={run} turn={submitted} jump={jump}/>
      {decision.next.trim() && !/^(无|暂无)[。.]?$/.test(decision.next.trim()) && <div className="iq-next">
        <strong>{decision.action === "needs_input" ? "待补材料" : "下一步建议"}</strong><p>{decision.next}</p>
      </div>}
      {run.members ? <TeamCites run={run} turn={submitted} show={show} jump={jump}/> : <References run={run} show={show}/>}
    </> : run.state === "running" ? <>
      <Busy>{last.phase === "review" ? "正在核对" + last.name + "的答复" : last.name + "正" + stage}</Busy>
      {run.members && <p className="iq-small">第 {last.step} / {run.maxTurns} 次模型请求 · 已返回 {run.turns.filter(t => t.observation).length} 次工具结果</p>}
      {recent && isTeamResult(recent.observation) && <button className="link tm-latest"
        onClick={() => jump(recent.observation!.id)}>最近一次 · {recent.name} · {recent.observation.label}
        {recent.observation.error ? "未成功" : " · " + recent.observation.id}</button>}
      <p className="iq-small">离开页面后，团队会继续处理这一轮。</p>
    </> : <div role="status">
      <h2>{states[run.state]}</h2>
      {run.state in messages && <p>{messages[run.state as keyof typeof messages]}</p>}
      {run.state === "invalid" && !!last.draftFindings?.length && <details>
        <summary>查看未定稿的分项结果 · {last.draftFindings.length} 项</summary>
        <p className="iq-small">仅保留通过单项引用和数字检查的文字。整份答复未通过，结论仍需复核。</p>
        <Findings run={run} turn={last} jump={jump}/>
      </details>}
      {isTeamResult(retained) && <button className="link tm-latest" onClick={() => jump(retained.id)}>
        查看最近的成功调用 · {retained.id} · {retained.label}</button>}
    </div>}
    {!submitted && <GoalProgress run={run} jump={jump}/>}
    <Delivery run={run} jump={jump}/>
    {working(run.state) && <div className="iq-actions">
      {run.state === "unavailable" && <button className="primary" disabled={busy}
        onClick={() => send({ action: "resume", id: run.id, operationId: last.operationId })}>继续本轮</button>}
      <button className="rs-plain" disabled={busy} onClick={() => send({ action: "stop", id: run.id })}>停止本轮</button>
    </div>}
  </div>
}

function ResearchQuestion({ run }: { run: Inquiry }) {
  const long = run.question.length > 72
  const first = run.question.match(/^[^。？！\n?!]{1,60}[。？！?!]/)?.[0]
  const heading = long ? first || run.title : run.question
  return <>
    <h1 id="team-question" tabIndex={-1}>{heading}</h1>
    {long && <details className="tm-question">
      <summary>查看完整问题</summary>
      <p>{run.question}</p>
      {run.goal && run.question !== run.goal && <p>课题问题 · {run.goal}</p>}
    </details>}
    {!long && run.goal && run.question !== run.goal && <p className="iq-small iq-goal">课题问题 · {run.goal}</p>}
  </>
}

function RecordAside({ run, preview, navigate, study, jump }: {
  run: Inquiry; preview: (selection: Selection) => void; navigate: Navigate; study: Study; jump: (id: string) => void
}) {
  const plan = run.turns.findLast(t => t.answer?.plan?.length)?.answer?.plan
  const work = assignments(run)
  const calls = run.turns.flatMap(t => isTeamResult(t.observation) ? [{ member: t.name, data: t.observation }] : [])
  const labels = new Map(study.toolbox.tools.map(t => [t.id, t.label]))
  return <aside className="iq-aside" id="team-records" tabIndex={-1} aria-label="研究材料与工具记录">
    {run.members && <button className="link tm-record-jump" onClick={() => {
      document.getElementById("team-question")?.focus()
    }}>返回研究问题</button>}
    {run.members && <section className="tm-summary"><h2>本轮研究</h2>
      <p>{new Set(run.turns.filter(t => t.requests || t.status === "running").map(t => t.actor)).size} 位成员参与 · {calls.length} 次工具调用
        {calls.some(c => c.data.error) && "，其中 " + calls.filter(c => c.data.error).length + " 次未成功"}</p>
      <p className="iq-small">成员共用同一模型，意见需由人复核。本轮不改变正式报告或比较许可。</p>
      <details className="tm-grants"><summary>查看当时的授权 · {run.online ? "允许公开检索" : "不做公开检索"}</summary>
        <p>全队最多请求模型 {run.maxTurns} 次，成员每次受托最多调用 {run.maxCalls} 次工具。
          {run.objective?.maxIdle && <>各自连续 {run.objective.maxIdle} 次操作没有新增依据时，停止探索并汇报。</>}</p>
        {!!Object.keys(run.skillVersions ?? {}).length && <details>
          <summary>可查阅的方法与版本</summary>
          {Object.entries(run.skillVersions ?? {}).map(([name, digest]) =>
            <p key={name}>{name} · <code>{digest}</code></p>)}
        </details>}
        {run.members.map(a => <p key={a.id}><b>{a.name}</b> · {run.scopes?.[a.id]?.map(id => labels.get(id) ?? id).join("、") || "不调用工具"}</p>)}
      </details>
    </section>}
    {plan && <section><h2>{run.turns[0].name}{run.objective ? "的计划" : "拆出的问题"}</h2><ol>
      {plan.map((item, i) => <li key={i}>{item}</li>)}
    </ol></section>}
    {!!work.length && <section className="iq-path"><h2>实际分工</h2>
      {work.map(({ assignee, evidence }, index) =>
        <button className="link" key={evidence.id} onClick={() => focusEvidence(evidence.id)}>
          <span>{index + 1}</span>{assignee} · {tools[evidence.query.tool]} · {evidence.query.source}</button>)}
    </section>}
    {!!calls.length && <section className="iq-path"><h2>工具记录</h2>
      <div className="tm-index" role="region" aria-label="按证据定位">
        {calls.map(({ member, data }) => <button className="link" key={data.id} onClick={() => jump(data.id)}>
          <span>{data.id}</span>{member} · {data.label}{data.error && "（未成功）"}</button>)}
      </div>
    </section>}
    {calls.some(c => c.data.image || c.data.outputs) && <section className="iq-path"><h2>分析文件与图表</h2>
      {calls.filter(c => !c.data.originalQuery).map(({ member, data }) => {
        const names = Object.keys(data.outputs ?? {})
        if (data.image) names.push("分析图.png")
        return names.map(name => <button className="link" key={data.id + name} onClick={() => jump(data.id)}>
          <span>{data.id}</span>{member} · {name}</button>)
      })}
    </section>}
    <section><h2>本轮材料</h2>
      {!run.sources.length && <p className="iq-small">本轮未上传本机材料。</p>}
      {run.sources.map(source => <button className="iq-file-name" key={source.id}
        onClick={() => preview({ source })}>
        <FileText size={15}/><span>{source.id} · {source.name}</span>
        <small>{usage(run, source.id)}</small>
      </button>)}
      {run.parent && <button className="link iq-parent" onClick={() => navigate({ inquiry: run.parent! })}>
        <History size={15}/>查看调整前的记录</button>}
    </section>
    <Receipts run={run}/>
  </aside>
}

export function InquiryPage({ desk, study, selected, navigate, openTools }: Props) {
  const cache = useQueryClient()
  const title = useRef<HTMLDivElement>(null)
  const live = useRef(true)
  const [edit, setEdit] = useState(false)
  const [selection, setSelection] = useState<Selection>()
  const [busy, setBusy] = useState(false)
  const [denied, setDenied] = useState(false)
  const [problem, setProblem] = useState("")
  const [uncertain, setUncertain] = useState<object>()
  const [filter, setFilter] = useState("")
  function jump(id: string) {
    setFilter("")
    requestAnimationFrame(() => focusEvidence(id))
  }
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
  async function exportRecord() {
    const result = await query.refetch()
    if (!result.isSuccess || !result.data.current || !live.current || result.data.current.id !== run?.id) return
    const current = result.data.current
    saveFile("Spur-团队研究-" + current.id.slice(-8) + ".json",
      new Blob([JSON.stringify(current, null, 2)], { type: "application/json;charset=utf-8" }))
  }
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
    {showIntake ? <Intake study={study} openTools={openTools} busy={busy || !!uncertain} previous={edit ? run : undefined}
      problem={uncertain ? "" : problem} preview={setSelection} cancel={edit || (newRound && run) ? () => {
        setProblem(""); setEdit(false)
        if (newRound) navigate({ inquiry: "latest" })
      } : undefined}
      start={(materials, options) => send({
        action: "start", id: crypto.randomUUID().replaceAll("-", ""), revision: study.revision,
        consent: "team_goals_v3", modelBinding: study.modelBinding, materials, parent: edit ? run?.id : undefined, ...options,
      })}/> : <div className="iq-grid">
        <div className="iq-main">
          <ResearchQuestion run={run}/>
          {(run.goal ?? run.question) !== study.goal && <p className="iq-small">这是当时的研究问题。课题现已更新。</p>}
          <Progress run={run} send={send} busy={busy || !!uncertain} show={setSelection} jump={jump}/>
          {run.members && <button className="link tm-record-jump" onClick={() => {
            const records = document.getElementById("team-records")
            records?.focus({ preventScroll: true })
            records?.scrollIntoView({ block: "start" })
          }}>材料与工具记录</button>}
          {!uncertain && problem && <p role="alert" className="iq-error">{problem}</p>}
          {!working(run.state) && <div className="iq-actions">
            {active ? <button className="link" onClick={() => navigate({ inquiry: latest!.id })}>回到进行中的研究</button> : <>
              <button className="secondary" onClick={() => { setEdit(true); setProblem("") }}>
                <RefreshCw size={15}/>调整材料再研究</button>
              <button className="rs-plain" onClick={() => navigate({ inquiry: "new" })}>用新材料开始</button>
            </>}
            {run.members && <button className="link" disabled={busy} title="保存问题、授权、材料版本、工具参数与结果（JSON）"
              onClick={exportRecord}><Download size={15}/>导出研究记录</button>}
          </div>}
          {run.members ? <TeamEvidence run={run} show={setSelection} jump={jump} filter={filter} choose={setFilter}/> :
            <Evidence run={run} show={setSelection}/>}
        </div>
        <RecordAside run={run} preview={setSelection} navigate={navigate} study={study} jump={jump}/>
      </div>}
    {selection && <SourceDialog selection={selection} desk={desk} study={study.id} run={run?.id}
      close={() => setSelection(undefined)} onDenied={access}/>}
  </div>
}
