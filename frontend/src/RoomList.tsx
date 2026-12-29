import { ChevronRight, FolderOpen, MessagesSquare } from "lucide-react"
import { goRoom, showTime, type RoomSummary } from "./api"
import { Avatar } from "./Avatar"
import type { Desk } from "./shared"

export function RoomList({ desk, rooms, work = false }: { desk: Desk; rooms: RoomSummary[]; work?: boolean }) {
  return (
    <div className="list room-list">
      {rooms.map((r) => {
        const people = desk.data.members.filter((m) => r.member_ids.includes(m.id) && !m.disabled)
        const lead = people.find((m) => m.id === r.lead_id)
        const Icon = r.kind === "project" ? FolderOpen : MessagesSquare
        const attention = r.issues || r.decisions
        const status =
          r.stage === "archived"
            ? "已归档"
            : r.stage === "paused"
              ? "已暂停"
              : r.decisions
                ? r.decisions + " 项等你决定"
                : r.issues > r.review_needed
                  ? (r.issues - r.review_needed) + " 项待处理"
                  : r.review_needed
                    ? ""
                  : r.active
                    ? r.active + " 轮进行中"
                    : r.pending
                      ? r.pending + " 项待交回"
                      : r.results
                        ? r.reports + r.results + " 份提交"
                        : r.reports
                          ? r.reports + " 份报告"
                          : ""
        return (
          <button key={r.id} className="list-row" onClick={() => goRoom(r.id,
            work && r.kind === "project" ? r.review_needed || r.decisions ? "reports" : "tasks" : undefined)}>
            <span className={"room-icon " + r.kind}>
              <Icon size={20} />
            </span>
            <span className="grow">
              <strong title={r.title}>{r.title}</strong>
              <span className="hint">
                <span>{r.kind === "group" ? "临时群聊" : lead ? "负责人 " + lead.name : "研究者带队"}</span>
                <span>{people.length} 位成员</span>
                {!!r.question_count && <span>已解决 {r.resolved_count} / {r.question_count} 个问题</span>}
              </span>
            </span>
            <span className="faces-line">
              {people.slice(0, 4).map((m) => (
                <Avatar key={m.id} color={m.color} size={27} working={r.working.includes(m.id)} />
              ))}
            </span>
            <span className="room-update">
              {status && <span className={attention ? "warn-text" : r.active ? "success" : ""}>{status}</span>}
              {!!r.review_needed && <span className="warn-text">{r.review_needed} 份提交待核对</span>}
              <time dateTime={r.latest}>{showTime(r.latest)}</time>
            </span>
            <ChevronRight size={16} />
          </button>
        )
      })}
    </div>
  )
}
