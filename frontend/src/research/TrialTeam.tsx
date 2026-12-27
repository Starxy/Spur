import { useState } from "react"
import { ChevronDown, CornerDownRight, Square } from "lucide-react"
import { Avatar } from "./Avatar"
import { Busy, compact, modelDestination, when } from "../shared"
import type { Study } from "./model.mts"
import { activeChecks, reviewQuestion, tools, type Run, type Turn } from "./trial.mts"

const stopped = {
  invalid: "答复没有通过依据检查，复查已暂停。仍可核对各组原件。",
  unknown: "没有收到回执。请用操作号核实这次请求。",
  rejected: "模型服务没有接受这次请求。",
  unavailable: "还没发出请求。请检查模型服务和凭据后继续。",
  withheld: "没有继续传递材料。请核对原件和查看权限。",
  stopped: "已停止后续请求。",
}

function Observation({ run, turn }: { run: Run; turn: Turn }) {
  const data = turn.observation
  const names = activeChecks(run).map(c => c.name)
  if (data.groups) return <p>读出主答案的题数为{data.groups.map(g => g.name + " " + g.parsed + "/" + g.covered).join("，")}。</p>
  if (data.shortfall) return <p>{data.shortfall.map((n, i) => names[i] + (n ? "还差 " + n + " 道" : "已达标")).join("，")}。</p>
  if (data.items) return <p>{data.items.length ? data.items.map(r =>
    r.id + "（" + r.groups.map(i => names[i]).join("、") + "）").join("，") : "没有两组共同失败的题。"}
    {!!data.omitted && "另有 " + data.omitted + " 道未发给模型。"}</p>
  if (data.rows) return <>{data.rows.map((rows, i) => <p key={i}>
    {names[i]}　{rows.map(r => r.id + " · 第 " + r.line + " 行").join("，") || "没有失败项"}
    {Array.isArray(data.omitted) && !!data.omitted[i] && "，另有 " + data.omitted[i] + " 道未发给模型。"}</p>)}</>
  return <p>按每组至少 {run.minimum} 道的规则查看分组计数。</p>
}

function Contribution({ turn: t, run }: { turn: Turn; run: Run }) {
  const { answer, status } = t
  const next = run.turns.find(other => other.version === t.version && other.step === t.step + 1)
  const request = next && answer && answer.action === next.tool
    ? "请" + next.name + "核对" + tools[next.tool] + "。" : undefined
  return <div className="trial-note">
    <Avatar color={t.avatar} size={29}/>
    <div>
      <div className="trial-by"><strong>{t.name}</strong><span>{t.role}</span>
        <time dateTime={t.at}>{when(t.at).split(" ").at(-1)}</time></div>
      {status === "queued" || status === "running" ?
        <Busy>{status === "queued" ? "等候模型" : t.actor === "lead" ? "在看已有证据" : "在核对" + tools[t.tool]}</Busy>
        : status === "done" ? <p>{answer?.focusId && !answer.text?.includes(answer.focusId) && <strong>{answer.focusId}　</strong>}
          {answer?.text ?? request}</p> : <p className="trial-warn">{stopped[status]}</p>}
      <details id={"trial-evidence-" + t.operationId}>
        <summary><ChevronDown size={13}/>{answer ? "依据 · " + tools[answer.evidence] : "请求记录"}</summary>
        <Observation run={run} turn={run.turns.find(other => other.version === t.version &&
          other.tool === (answer?.evidence ?? t.tool)) ?? t}/>
        <p>{t.model} · {t.requests == null ? "次数待核实" : t.requests + " 次请求"}
          {t.inputTokens != null && t.outputTokens != null && " · 输入 " + t.inputTokens + "，输出 " + t.outputTokens + " tokens"}</p>
        <p>操作号 <code>{t.operationId}</code></p>
      </details>
    </div>
  </div>
}

export function Team({ run, study, busy, submit }: {
  run: Run; study: Study; busy: boolean; submit: (value: object) => void
}) {
  const [draft, setQuestion] = useState<string>()
  const question = draft ?? reviewQuestion(run)
  const active = run.turns.filter(t => t.version === run.version)
  const past = run.turns.filter(t => t.version !== run.version)
  const last = active.at(-1)
  const lead = study.agents.find(a => a.id === "lead")
  if (!last && !past.length && (run.state !== "ready" || !!run.summary?.conflicts.length)) return null
  return <section className="trial-team" aria-label="团队复查">
    <h2>团队复查</h2>
    {last ? <>
      <p className="trial-focus">{last.question}</p>
      <div aria-live="polite">
        {active.map(t => <Contribution key={t.operationId} turn={t} run={run}/>)}
      </div>
      {run.state === "reviewing" && <button className="secondary" disabled={busy}
        onClick={() => submit({ action: "stop" })}><Square size={12}/>停止后续请求</button>}
      {run.state === "ready" && last.status === "unavailable" &&
        <button className="secondary" disabled={busy} onClick={() => submit({ action: "resume", operationId: last.operationId })}>
          继续复查</button>}
      <p className="trial-hint">各角色共用同一个模型。</p>
    </> : run.state === "ready" && !run.summary?.conflicts.length && <>
      <div className="trial-invite"><Avatar color={lead?.avatar} size={32}/><p>{lead?.name}会根据你的问题，
        请成员核对各组差距，或查哪些题在多组都没读出主答案。</p></div>
      <textarea aria-label="想请团队复查什么" value={question} maxLength={300} rows={2}
        onChange={e => setQuestion(e.target.value)}/>
      <p className="trial-hint">最多请求 {modelDestination(study)} 5 次。成员可见问题、各组计数、失败题号和行号，以及本轮复查意见。</p>
      <button className="secondary" disabled={busy || !question.trim()} onClick={() => submit({
        action: "review", question: question.trim(), consent: study.modelBinding ? "team_review_5" : "local_team_5",
        modelBinding: study.modelBinding,
        purpose: !run.summary?.meetsMinimum && question.trim() === reviewQuestion(run) ? "prioritize" : "explain",
      })}><CornerDownRight size={16}/>请团队复查</button>
    </>}
    {!!past.length && <details className="trial-past"><summary>旧版意见 · {compact(run.id)}</summary>
      {past.map(t => <div key={t.operationId}>第 {t.version} 版<Contribution turn={t} run={run}/></div>)}
    </details>}
  </section>
}
