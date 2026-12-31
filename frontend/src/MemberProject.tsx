import { useQuery } from "@tanstack/react-query"
import { api, type Room } from "./api"
import { QuestionEditor } from "./QuestionEditor"
import { RoomEditor } from "./Rooms"
import { Busy, Dialog, ErrorNote, type Desk } from "./shared"
import { isTask } from "./taskProgress"
import type { Transfer } from "./ChangeImpact"
import "./project.css"

export function MemberProject({ target, desk, close }: {
  target: Transfer
  desk: Desk
  close: () => void
}) {
  const query = useQuery({
    queryKey: ["room", target.room], queryFn: () => api<Room>("/rooms/" + target.room),
  })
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
  if (item) return <QuestionEditor room={room} desk={desk} item={item}
    tasks={room.posts.filter(p => isTask(p) && p.project_question?.id === item.id)} close={close} />
  return <RoomEditor room={room} desk={desk} kind={room.kind} close={close} />
}
