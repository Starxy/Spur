import { useLayoutEffect } from "react"
import { ChevronRight, CornerUpLeft, FileCheck2, List } from "lucide-react"
import { Avatar } from "./Avatar"
import { canRestoreFocus, goRoom, historical, showTime, type Room, type RoomPost } from "./api"
import { excerpt } from "./excerpt"
import { answerLead } from "./answerLead"
import { Record, type View } from "./RoomTimeline"
import { current, isReturn, latestQuestion, needsDecision } from "./taskProgress"
import "./reports.css"

function ReportRow({ room, post, root, judgment }: { room: Room; post: RoomPost; root?: RoomPost; judgment?: string }) {
  const author = historical(room, post, post.sender_id)
  const question = post.kind === "request_decision"
  const pending = current(room, post) && needsDecision(room, post)
  const label = question ? pending ? "待决定" : "成员请示"
    : post.kind === "decision" ? "我的决定" : post.kind === "submit_report" ? "正式报告" : "任务结果"
  const answer = isReturn(post) ? answerLead(post.body).text : undefined
  return (
    <a className="report-row" id={"report-" + post.id} href={"#room/" + room.id + "/reports/" + post.id}
      onClick={() => history.replaceState({ ...history.state, reportRow: post.id }, "")}>
      {author ? <Avatar color={author.color} size={35} /> : <span className="researcher">我</span>}
      <span className="grow">
        <span className="line">
          {author && <strong>{author.name}</strong>}
          <span className={pending ? "warn-text" : ""}>{label}</span>
          {post.delivery_check?.incomplete ? <span className="warn-text">待核对</span> :
            judgment && <span className="warn-text">待确认</span>}
          <time dateTime={post.created_at}>{showTime(post.created_at)}</time>
        </span>
        <span className="line-clamp">{answer || excerpt(post.body.slice(0, 180))}</span>
        {root && (post.kind === "submit_report" || post.kind === "submit_result") && (
          <span className="request-preview"><CornerUpLeft size={13} />
            <span className="ellipsis">{judgment || excerpt(root.body.slice(0, 180))}</span>
          </span>
        )}
      </span>
      <ChevronRight size={16} />
    </a>
  )
}

export function Reports({ anchor, ...view }: View & { anchor?: string }) {
  const { room } = view
  const posts = room.posts.filter(p => isReturn(p) || p.kind === "request_decision" || p.kind === "decision").reverse()
  // Only an explicit link pins a record. The index follows new submissions.
  const selected = anchor ? posts.find(p => p.id === anchor) : posts.length === 1 ? posts[0] : undefined
  const root = selected && room.posts.find(p => p.id === selected.root_id)
  const id = selected && root ? selected.id : undefined
  useLayoutEffect(() => {
    const row = history.state?.reportRow
    if (!id && !row) return
    const frame = requestAnimationFrame(() => {
      if (!canRestoreFocus()) return
      const target = document.getElementById(id ? "post-" + id : "report-" + row)
      target?.focus({ preventScroll: true })
      if (!id) target?.scrollIntoView({ block: "nearest" })
    })
    return () => cancelAnimationFrame(frame)
  }, [id])
  if (selected && root) return (
    <div key={selected.id} className="page-scroll report-reader">
      <div className="work-width report-list">
        {posts.length > 1 && <button className="quiet all-reports" onClick={() => goRoom(room.id, "reports")}>
          <List size={16} />全部记录
        </button>}
        <Record {...view} root={root} post={selected} summary />
      </div>
    </div>
  )
  const roots = new Map(room.posts.filter(p => p.root_id === p.id).map(p => [p.id, p]))
  const judgments = new Map<string, string>()
  for (const p of posts) {
    if (p.kind !== "submit_report" && p.kind !== "submit_result") continue
    const task = roots.get(p.root_id)
    const question = task && latestQuestion(room, task)
    if (question && !question.resolution) judgments.set(p.id, question.title)
  }
  const priority = (p: RoomPost) => !current(room, p) ? 0 : needsDecision(room, p) ? 3 :
    p.delivery_check?.incomplete ? 2 : judgments.has(p.id) ? 1 : 0
  const urgent = posts.filter(priority).sort((a, b) => priority(b) - priority(a))
  const other = posts.filter(p => !priority(p))
  const row = (p: RoomPost) => <ReportRow key={p.id} room={room} post={p} root={roots.get(p.root_id)} judgment={judgments.get(p.id)} />
  return (
    <div className="page-scroll">
      <div className="work-width report-index">
        {anchor && <p className="note">未找到这条记录。请在本课题的报告与决定中重新选择。</p>}
        {!!urgent.length && <section>
          <h2>待处理</h2>
          {urgent.map(row)}
        </section>}
        {!!other.length && <section>
          <h2>{urgent.length ? "其他记录" : "报告与决定"}</h2>
          {other.map(row)}
        </section>}
        {!posts.length && (
          <div className="empty-view">
            <FileCheck2 size={30} />
            <h3>还没有报告或决定</h3>
            <p>这里会保留正式报告、任务结果、成员请示和你的决定。</p>
          </div>
        )}
      </div>
    </div>
  )
}
