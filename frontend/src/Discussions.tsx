import { useState } from "react"
import { ChevronRight, MessagesSquare } from "lucide-react"
import { goRoom, historical, labels, showTime, type Room, type RoomPost } from "./api"
import { Avatar } from "./Avatar"
import { Dialog, type Desk } from "./shared"
import { Markdown } from "./Turn"
import { ResearchRecords } from "./ResearchLog"

function responseState(question: RoomPost, reply: RoomPost | undefined, posts: RoomPost[]) {
  if (!reply) {
    if (question.failure) return "已结束等待，未答复"
    const turn = question.deliveries[0]
    if (!turn) return "没有发送记录"
    if (turn.status === "done") return "本轮结束，未正式答复"
    return "问题 · " + labels[turn.status]
  }
  const first = reply.delivered_with ? posts.find((p) => p.id === reply.delivered_with) : reply
  const receipt = first?.deliveries[0]
  if (!receipt) return "没有这条答复的发送记录"
  if (receipt.status === "done") return "已送达发起人"
  if (receipt.status === "running") return "发起人正在处理"
  return receipt.status === "sending" ? "正在发送答复" : "答复 · " + labels[receipt.status]
}

function DiscussionText({ text, question = false }: { text: string; question?: boolean }) {
  const [expanded, setExpanded] = useState(false)
  const full = question ? <h3 className="pre">{text}</h3> : <Markdown text={text} />
  if (text.length <= 180 && text.split("\n").length <= 5) return full
  const label = question ? "问题" : "答复"
  const excerpt = Array.from(text.replace(/\*\*|\x60/g, "").replace(/\s+/g, " "))
  return (
    <div className="discussion-text">
      {!expanded && <p className="line-clamp">{excerpt.slice(0, 140).join("")}{excerpt.length > 140 && "…"}</p>}
      <button type="button" className="link small" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>
        {expanded ? "收起" : "展开完整"}{label}
      </button>
      {expanded && full}
    </div>
  )
}

export function Discussions({ room, root, desk, reveal }: { room: Room; root: RoomPost; desk: Desk; reveal: (id: string) => void }) {
  const [open, show] = useState(false)
  const thread = room.posts.filter((p) => p.root_id === root.id)
  const posts = thread.filter((p) => p.discussion_id)
  const questions = posts.filter((p) => p.kind === "send_message")
  if (!questions.length) return null
  const replies = new Map(posts.filter((p) => p.kind === "reply_message").map((p) => [p.reply_to, p]))
  const topics = questions.filter((p) => p.discussion_id === p.id)
  function visit(post: RoomPost) {
    show(false)
    requestAnimationFrame(() => {
      if (document.getElementById("post-" + post.id)) reveal(post.id)
      else goRoom(room.id, "tasks", root.id, post.id)
    })
  }
  return (
    <>
      <button type="button" className="link discussion-link" onClick={() => show(true)}>
        <MessagesSquare size={16} />
        查看会商 · 已答复 {replies.size}/{questions.length}
        <ChevronRight size={14} />
      </button>
      {open && (
        <Dialog title="专题会商" close={() => show(false)} className="drawer research-detail discussions">
          <div className="dialog-body">
            <p className="hint">同一问题分别发送。这里只汇集正式答复，发起人是否采纳请看报告。</p>
            {topics.map((first) => {
              const author = historical(room, first, first.sender_id)
              const group = questions.filter((q) => q.discussion_id === first.id)
              return (
                <section key={first.id}>
                  <div className="hint">{author?.name} 发起 · {showTime(first.created_at, true)} · {group.length} 位成员参与</div>
                  <DiscussionText text={first.body} question />
                  {group.map((q) => {
                    const person = historical(room, q, q.recipients[0])
                    const reply = replies.get(q.id)
                    const work = reply && thread.flatMap((p) => p.deliveries).find((t) =>
                      t.id === reply.source_turn && t.member_id === reply.sender_id
                    )
                    return (
                      <article className="opinion" key={q.id}>
                        <div className="line">
                          <Avatar size={28} color={person?.color} />
                          <strong>{person?.name}</strong>
                          <span className="hint">{responseState(q, reply, posts)}</span>
                        </div>
                        {reply && <DiscussionText text={reply.body} />}
                        {work && (!!work.research?.length || !!work.findings?.length) && (
                          <details className="response-records">
                            <summary>答复当轮的研究记录</summary>
                            <ResearchRecords desk={desk} turn={work} />
                          </details>
                        )}
                        <div className="line">
                          <button className="link small" onClick={() => visit(q)}>查看提问 #{q.seq}</button>
                          {reply && <button className="link small" onClick={() => visit(reply)}>查看答复 #{reply.seq}</button>}
                          {reply?.delivered_with && <span className="hint">与 #{posts.find((p) => p.id === reply.delivered_with)?.seq} 一起发送</span>}
                        </div>
                      </article>
                    )
                  })}
                </section>
              )
            })}
          </div>
        </Dialog>
      )}
    </>
  )
}
