import { useState } from "react"
import { ChevronRight, Paperclip } from "lucide-react"
import { answerLead, type AnswerLead } from "./answerLead"
import { active, goRoom, historical, showTime, type ProjectQuestion, type Room, type RoomPost } from "./api"
import { Avatar } from "./Avatar"
import { Markdown } from "./Turn"
import type { TaskProgress } from "./taskProgress"

function Finding({ lead }: { lead: AnswerLead }) {
  return <>
    {lead.context && <p className="finding-context">{lead.context}</p>}
    <p className={lead.explicit ? "pre finding" : "pre"}>{lead.text}</p>
  </>
}

function Submitted({ room, result }: { room: Room; result: RoomPost }) {
  const lead = answerLead(result.body)
  const files = result.delivery_check?.submitted ?? result.files.length
  const author = historical(room, result, result.sender_id)
  return <section aria-label="最近交回">
    <h3>{result.kind === "submit_report" && lead.text ? lead.explicit ? "报告结论" : "报告摘要" : "交回结果"}</h3>
    {lead.text && <Finding lead={lead}/>}
    <div className="line task-source">
      {result.epoch !== room.epoch && <span>上次分工</span>}
      {author && <span>{author.name}</span>}
      <time dateTime={result.created_at}>{showTime(result.created_at, true)}</time>
      {!!files && <span><Paperclip size={13}/>{files} 个附件</span>}
    </div>
  </section>
}

// The revision or the most useful question can be the last paragraph. Keep
// the full synthesis and let the reader switch rounds without a model call.
function PanelAnswers({ rounds }: { rounds: RoomPost[] }) {
  const [selected, select] = useState(rounds.length - 1)
  const post = rounds[selected] ?? rounds.at(-1)!
  const chair = post.deliveries.find(t => t.member_id === post.panel_lead)
  const peers = post.deliveries.filter(t => t !== chair)
  return <section className="panel-answers">
    <div className="line">
      <strong>独立评议</strong>
      {rounds.length > 1 && <select aria-label="评议轮次" value={selected}
        onChange={e => select(Number(e.target.value))}>
        {rounds.map((r, n) => <option key={r.id} value={n}>第 {n + 1} 轮</option>)}
      </select>}
      <span className="spacer" />
      <time className="hint" dateTime={post.created_at}>{showTime(post.created_at, true)}</time>
    </div>
    <div key={post.id}>
      <details className="panel-question">
        <summary>查看本轮提问</summary>
        <p className="pre">{post.body}</p>
      </details>
      {chair?.status === "done" && chair.answer ? <div className="task-opinion">
        <div className="line">
          <Avatar color={chair.session.member.color} size={20}/>
          <strong>{chair.session.member.name}</strong>
          <span>综合建议</span>
        </div>
        <Markdown text={chair.answer}/>
      </div> : <p className="hint">本轮未收到综合建议。</p>}
      {peers.map(t => <details className="panel-opinion" key={t.id}>
        <summary className="line">
          <Avatar color={t.session.member.color} size={20}/>
          <strong>{t.session.member.name}</strong>
          <span>独立意见</span>
          <span className="spacer" />
          <ChevronRight size={15}/>
        </summary>
        {t.status === "done" && t.answer ? <Markdown text={t.answer}/> : <p className="hint">未收到完整意见。</p>}
      </details>)}
    </div>
  </section>
}

// The task owner can record a conclusion. A later discussion is scoped to its
// own topic, and the members' replies are separate opinions, never a vote.
function currentAnswer(room: Room, task: ProjectQuestion, posts: RoomPost[], work?: TaskProgress) {
  const tail = posts.at(-1)
  if (task.resolution) return <section>
    <h3>任务结论</h3>
    <p className="pre finding">{task.resolution}</p>
  </section>
  const request = work?.request
  if (request) return <section>
    <h3>{historical(room, request, request.sender_id)?.name} 的请示</h3>
    <p className="pre">{request.body}</p>
  </section>
  const result = work?.result
  if (result && (!tail || tail.epoch !== room.epoch || result.seq > tail.seq)) {
    return <Submitted room={room} result={result}/>
  }
  if (!tail) return <p className="task-prompt pre">{task.prompt}</p>
  if (tail.epoch !== room.epoch) return null
  if (tail.kind !== "message") return <section>
    <h3>{tail.kind === "decision" ? "我的决定" : "讨论记录"}</h3>
    <p className="pre">{tail.body}</p>
  </section>
  if (!tail.deliveries.length || tail.deliveries.some(t => t.status !== "done" || t.error)) return null
  if (tail.panel_lead) return <PanelAnswers key={tail.id}
    rounds={posts.filter(p => p.panel_lead && p.epoch === tail.epoch)}/>
  const automatic = tail.discussion_mode === "auto"
  const replies = tail.deliveries
    .filter(turn => !automatic || turn.answer)
    .map(turn => ({ turn, lead: answerLead(turn.answer, { includeQuestions: automatic }) }))
  if (!replies.length || replies.some(reply => !reply.lead.text)) return null
  return <section>
    <h3 className="line-clamp">{tail.body}</h3>
    {replies.map(({ turn, lead }) => <div className="task-opinion" key={turn.id}>
      <div className="line">
        <Avatar color={turn.session.member.color} size={20}/>
        <strong>{turn.session.member.name}</strong>
      </div>
      <Finding lead={lead}/>
    </div>)}
  </section>
}

export function taskOutcome(room: Room, task: ProjectQuestion, posts: RoomPost[], work?: TaskProgress) {
  // An ongoing delivery or unresolved receipt must keep its controls in view.
  if (posts.some(p => p.epoch === room.epoch && p.deliveries.some(t =>
    active(t.status) || t.status === "blocked" || t.status === "unknown"))) return null
  const answer = currentAnswer(room, task, posts, work)
  if (!answer) return null
  const result = work?.result
  return <div className="task-outcome">
    {answer}
    {result && <button type="button" className="link read-result"
      onClick={() => goRoom(room.id, "reports", result.id)}>
      {result.kind === "submit_report" ? "查看报告" : "查看结果"}<ChevronRight size={14}/>
    </button>}
  </div>
}
