import { ChevronRight, Paperclip } from "lucide-react"
import { answerLead, type AnswerLead } from "./answerLead"
import { active, goRoom, historical, showTime, type ProjectQuestion, type Room, type RoomPost } from "./api"
import { Avatar } from "./Avatar"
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

// The task owner can record a conclusion. A later discussion is scoped to its
// own topic, and the members' replies are separate opinions, never a vote.
function currentAnswer(room: Room, task: ProjectQuestion, tail?: RoomPost, work?: TaskProgress) {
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
  const answer = currentAnswer(room, task, posts.at(-1), work)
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
