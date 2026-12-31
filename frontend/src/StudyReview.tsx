import { ArrowUpRight } from "lucide-react"
import { focusPost, goRoom, historical, type Room, type RoomPost, type StudySignal } from "./api"

const issues = {
  conflict: "同一指标的数值或单位不一致", untraced: "结果正文缺少来源编号或核对值",
  objection: "文件复核有异议", limit: "结果有局限", combine: "合并多方结果", updated: "研究目标已修订",
}
const limits: Record<string, string> = {
  no_peer: "没有可分配任务的成员", no_results: "未收到调查结果", budget: "剩余的发送次数不足",
  no_permission: "未获咨询权限", round_limit: "两轮方案复核后仍有分歧或新材料",
  missing_return: "有请求尚未收到答复", open: "还有复核意见未处理", conflict: "数值有分歧，尚未确定采用哪一项",
}
const actions = { change: "修改方案", keep: "保留原案", open: "暂未解决" }
export const stances = { support: "支持", revise: "建议修改", uncertain: "证据不足" }

function cause(signal: StudySignal) {
  return (signal.label ? "「" + signal.label + "」" : "") + issues[signal.kind]
}

export function StudyReview({ room, post, summary }: { room: Room; post: RoomPost; summary: boolean }) {
  const items = room.posts.filter(p => p.root_id === post.root_id)
  const reveal = (p: RoomPost) => summary ? goRoom(room.id, "tasks", post.root_id, p.id) : focusPost(p.id)
  const name = (p: RoomPost) => historical(room, p, p.sender_id)?.name || "成员"
  const link = (p: RoomPost, title: string) => (
    <button key={p.id} type="button" className="link small" onClick={() => reveal(p)}>
      {title} #{p.seq}<ArrowUpRight size={14} />
    </button>
  )
  if (post.autonomous) {
    const jobs = items.filter(p => p.kind === "assign_task" && !p.files.length)
    const returned = jobs.filter(j => items.some(p => p.reply_to === j.id && p.kind === "submit_result"))
    const rounds = items.filter(p => p.plan_review)
    const answers = items.filter(p => p.stance)
    const completed = items.find(p => p.plan_report)
    if (!returned.length && !rounds.length && !completed) return null
    return <div className="study-history">
      {!!returned.length && <span>收到 {returned.length} 份调查结果</span>}
      {!!rounds.length && <span>方案复核 {rounds.length} 轮 · {answers.length} 份意见</span>}
      {completed && link(completed, "正式报告")}
    </div>
  }
  const proposal = post.plan_review
  if (proposal) return (
    <div className="study-rationale">
      <strong>复核原因</strong>
      <p className="pre">{proposal.reason}</p>
      <div className="hint">目标第 {proposal.revision} 版
        {proposal.signals.map(s => " · " + cause(s))}</div>
      <div className="line">{items.filter(p => proposal.basis.includes(p.id)).map(p => link(p, name(p) + " 的依据"))}</div>
    </div>
  )
  const report = post.plan_report
  if (!report) return null
  const rounds = items.filter(p => p.plan_review)
  const unresolved = report.limits.length > 0
  if (!unresolved && !rounds.length) return null
  return (
    <div className="study-report">
      {unresolved && <p className="warn-text">待核对　{report.limits.map(k => limits[k] || k).join(" · ")}</p>}
      {!!rounds.length &&
        <details className="record-history">
          <summary>方案复核 · {rounds.length} 轮 · {report.actions.length} 份意见</summary>
          {rounds.map((p, i) => {
            const replies = items.filter(r => r.discussion_id === p.id && r.stance)
            return <section key={p.id}>
              <div className="line">
                <strong className="grow">第 {i + 1} 轮</strong>{link(p, "查看原提案")}
              </div>
              <p className="pre">{p.plan_review!.reason}</p>
              {!!p.plan_review!.signals.length && <p className="hint">{p.plan_review!.signals.map(cause).join(" · ")}</p>}
              {replies.map(r => {
                const answer = report.actions.find(a => a.reply_id === r.id)
                return <div className="study-response" key={r.id}>
                  <div className="line">
                    <strong className={r.stance === "support" ? "success" : "warn-text"}>{name(r)} · {stances[r.stance!]}</strong>
                    {link(r, "查看意见")}
                  </div>
                  {answer ? <p className="pre"><strong>负责人 · {actions[answer.action]}</strong>　{answer.reason}</p> :
                    <p className="warn-text">没有收到对应的处理说明。</p>}
                </div>
              })}
              {!replies.length && <p className="warn-text">没有正式复核意见。</p>}
            </section>
          })}
        </details>}
    </div>
  )
}
