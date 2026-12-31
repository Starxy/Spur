import { useQuery } from "@tanstack/react-query"
import { ChevronRight, FolderPlus, UserPlus } from "lucide-react"
import { api, goRoom, type Member, type Room } from "./api"
import { AssignmentForm } from "./RoomMessages"
import { QuestionEditor } from "./QuestionEditor"
import { RoomEditor } from "./Rooms"
import { Busy, Dialog, ErrorNote, type Desk } from "./shared"
import { isTask } from "./taskProgress"
import type { Transfer } from "./ChangeImpact"
import "./project.css"

export type MemberAction = Transfer & { assign?: Member; invite?: Member }

export function ProjectPicker({ member, desk, select, close }: {
  member: Member
  desk: Desk
  select: (action: MemberAction) => void
  close: () => void
}) {
  const projects = desk.data.rooms.filter(r => r.kind === "project" && r.stage === "active")
  const joined = projects.filter(r => r.member_ids.includes(member.id))
  const others = projects.filter(r => !r.member_ids.includes(member.id) && r.member_ids.length < 16)
  return <Dialog title={"给" + member.name + "分派任务"} close={close}>
    <div className="dialog-body member-projects">
      {joined.length ? <>
        <h3>选择课题</h3>
        {joined.map(r => <button key={r.id} className="list-row" onClick={() => select({ room: r.id, assign: member })}>
          <span className="grow">{r.title}<span className="hint">{r.lead_id === member.id ? "负责人" : "课题成员"}</span></span>
          <ChevronRight size={16} />
        </button>)}
      </> : <p>这位成员还没有参与进行中的课题。先邀请加入课题，保存分工后即可指派。</p>}
      {!!others.length && <details open={!joined.length}>
        <summary>邀请加入其他课题</summary>
        {others.map(r => <button key={r.id} className="list-row" onClick={() => select({ room: r.id, invite: member })}>
          <span className="grow">{r.title}</span><UserPlus size={16} />
        </button>)}
      </details>}
      <button className="link" onClick={() => select({ room: "", invite: member })}>
        <FolderPlus size={16} /> 新建课题
      </button>
    </div>
  </Dialog>
}

export function MemberProject({ target, desk, close }: {
  target: MemberAction
  desk: Desk
  close: () => void
}) {
  const query = useQuery({
    queryKey: ["room", target.room], queryFn: () => api<Room>("/rooms/" + target.room),
    enabled: !!target.room, refetchInterval: 6000,
  })
  if (!target.room) return <RoomEditor kind="project" invite={target.invite} desk={desk} close={close} />
  const room = query.data
  const item = room?.questions.find(q => q.id === target.task)
  if (query.error || !room || (target.task && !item)) return (
    <Dialog title="课题分工" close={close}>
      <div className="dialog-body">
        {query.isPending ? <Busy>正在读取课题…</Busy> :
          <ErrorNote message={query.error?.message || "任务已变化，请重新核对。"} />}
      </div>
    </Dialog>
  )
  if (target.assign) {
    const id = target.assign.id
    if (room.stage !== "active" || !room.members.some(m => m.member_id === id && !m.disabled))
      return <Dialog title="分派任务" close={close}>
        <div className="dialog-body">成员或课题状态已改变，请重新选择。</div>
      </Dialog>
    return <AssignmentForm room={room} desk={desk} close={close} plan={{
      kind: "assign_task", target: id,
      onSent: p => { if (location.hash === "#person/" + id) goRoom(room.id, "tasks", p.id) },
    }} />
  }
  if (item) return <QuestionEditor room={room} desk={desk} item={item}
    tasks={room.posts.filter(p => isTask(p) && p.project_question?.id === item.id)} close={close} />
  return <RoomEditor room={room} invite={target.invite} desk={desk} kind={room.kind} close={close} />
}
