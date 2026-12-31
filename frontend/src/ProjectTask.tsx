import { useRef, useState, type ReactNode } from "react"
import {
  ArrowLeft, Check, ChevronRight, CircleHelp, Ellipsis, FileStack, FileText, MessageSquarePlus, Pencil, Plus,
} from "lucide-react"
import { api, goProjectTask, goRoom, historical, recordId, showTime, useAction,
  type ProjectQuestion, type Room, type TaskTopic } from "./api"
import { Busy, Dialog, ErrorNote, Icon } from "./shared"
import { Avatar } from "./Avatar"
import { QuestionEditor } from "./QuestionEditor"
import { questionPlan } from "./ProjectOverview"
import { GroupFeed, Status, type View } from "./RoomTimeline"
import { openProgress, type TaskProgress } from "./taskProgress"
import { type Assignment, type GroupDrafts } from "./RoomMessages"
import { excerpt } from "./excerpt"

function NewTopic({ room, task, close }: { room: Room; task: ProjectQuestion; close: () => void }) {
  const [id] = useState(recordId)
  const [title, name] = useState("")
  const action = useAction()
  return <Dialog title="另开讨论" close={close} busy={action.busy}>
    <form onSubmit={e => {
      e.preventDefault()
      if (!title.trim()) return
      void action.run(() => api<TaskTopic>("/rooms/" + room.id + "/questions/" + task.id + "/topics",
        "POST", { id, revision: room.revision, title: title.trim() }), topic => {
        close()
        goProjectTask(room.id, task.id, topic.id)
      })
    }}>
      <div className="dialog-body form-body">
        <label>讨论名称
          <input data-focus required value={title} maxLength={100} disabled={action.busy}
            onChange={e => name(e.target.value)} placeholder="这次想讨论什么？" />
        </label>
        <p className="hint">保留课题目标和工作目录。新讨论有独立的消息记录，点名后才会联系成员。</p>
        <ErrorNote message={action.error} />
      </div>
      <div className="actions">
        <button type="button" className="secondary" onClick={close} disabled={action.busy}>取消</button>
        <button className="primary" disabled={!title.trim() || action.busy}>{action.busy && <Busy />}创建讨论</button>
      </div>
    </form>
  </Dialog>
}

function TaskHistory({ room, work, close }: { room: Room; work: TaskProgress[]; close: () => void }) {
  return <Dialog title="委托与交付" close={close} className="project-history">
    <div className="dialog-body">
      {work.map(t => {
        const { root, result } = t
        const who = historical(room, root, root.recipients[0])
        return <section key={root.id} className="task-delivery">
          <div className="line">
            <strong>{who?.name}</strong><time>{showTime(root.created_at, true)}</time>
            <Status room={room} task={t}/>
          </div>
          <p className="pre">{excerpt(root.body.slice(0, 180))}</p>
          {result && <p className="summary-line">{excerpt(result.body.slice(0, 220))}</p>}
          <div className="line">
            <button className="link" onClick={() => goRoom(room.id, "tasks", root.id)}>查看委托</button>
            {result && <button className="link" onClick={() => goRoom(room.id, "reports", result.id)}>
              {result.kind === "submit_report" ? "查看报告" : "查看交回"}<ChevronRight size={15}/>
            </button>}
          </div>
        </section>
      })}
    </div>
  </Dialog>
}

function TaskActions({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false)
  const trigger = useRef<HTMLButtonElement>(null)
  function dismiss() {
    setOpen(false)
    trigger.current?.focus()
  }
  return <div className="task-actions"
    onBlur={e => { if (!e.currentTarget.contains(e.relatedTarget)) setOpen(false) }}
    onKeyDown={e => {
      if (open && e.key === "Escape") {
        e.stopPropagation()
        dismiss()
      }
    }}>
    <button type="button" className="icon" ref={trigger} aria-label="更多任务操作" title="更多任务操作"
      aria-expanded={open} onClick={() => setOpen(!open)}>
      <Ellipsis size={19}/>
    </button>
    {open && <div className="task-options" onClick={dismiss}>{children}</div>}
  </div>
}

export function ProjectTask({ room, desk, assign, drafts, taskId, topicId, anchor, tasks, edit }: View & {
  drafts: GroupDrafts
  taskId: string
  topicId?: string
  anchor?: string
  tasks: TaskProgress[]
  edit: () => void
}) {
  const [dialog, show] = useState<"new" | "edit" | "history">()
  const [reason, explain] = useState(false)
  const task = room.questions.find(item => item.id === taskId)
  const topics = room.topics.filter(t => t.task_id === taskId)
  // Open the most recent discussion when returning from a report or the inbox.
  // Updates in another window must not switch a discussion under an open draft.
  const [initialTopic] = useState(() => room.posts.findLast(p =>
    p.topic_id && topics.some(t => t.id === p.topic_id))?.topic_id || taskId)
  const activeTopic = topics.find(t => t.id === (topicId || initialTopic))
  const back = () => goRoom(room.id)
  if (!task || !activeTopic) return <div className="center">
    <ErrorNote message="找不到这项任务或讨论。"><button className="link" onClick={back}>返回课题概览</button></ErrorNote>
  </div>
  const work = tasks.filter(t => t.root.project_question?.id === taskId).sort((a, b) => b.root.seq - a.root.seq)
  const last = work[0]
  const result = last?.result
  const ongoing = last && !last.closed
  const owner = room.members.find(m => m.member_id === task.owner_id && !m.disabled)
  const active = room.stage === "active" && !task.resolution
  const ready = active && !ongoing && (owner || (!task.owner_id && room.members.some(p => !p.disabled)))
  const readOnly = room.stage === "archived" || ongoing
  const offer = ready && (
    <button type="button" className="secondary task-commission" onClick={() => assign(questionPlan(room, task))}>
      <Plus size={15}/>{last ? "再次委托" : "发起委托"}
    </button>
  )
  const close = () => show(undefined)
  function commission(plan: Assignment) {
    if (!task || !ready) return
    const assignment = questionPlan(room, task)
    assign({ ...plan, ...assignment, kind: plan.autonomous ? "brief" : assignment.kind })
  }
  return <div className="chat project-task">
    <div className="project-task-head">
      <Icon label="返回课题概览" className="task-back" onClick={back}><ArrowLeft size={18}/></Icon>
      <h2 className="task-title" title={task.title}>{task.title}</h2>
      <div className="task-summary">
        {owner && <Avatar color={owner.color} size={20}/>}
        <span className="ellipsis">{owner?.name || "待分派"}</span>
        {task.resolution ? <span className="task-tag done"><Check size={13}/>已完成</span> :
          task.blocker ? <button className="task-tag attention" type="button" aria-label="受阻原因"
            aria-expanded={reason} onClick={() => explain(!reason)}
            onKeyDown={e => { if (e.key === "Escape") explain(false) }}>
            受阻<CircleHelp size={13}/>
          </button> :
          result?.delivery_check?.incomplete ? <span className="task-tag attention">待核对</span> :
          last && <span className="task-tag"><Status room={room} task={last}/></span>}
      </div>
      <div className="task-next">
        {result ? <button type="button" className="link" onClick={() => openProgress(room, last)}>
          <FileText size={16}/>{result.kind === "submit_report" ? "查看报告" : "查看结果"}
        </button> : ongoing ? <button className="link" onClick={() => openProgress(room, last)}>
          {last.request && active ? "答复请示" : "查看进展"}<ChevronRight size={15}/>
        </button> : !task.blocker && offer}
      </div>
      <TaskActions>
        <button type="button" onClick={() => show("edit")}>
          <Pencil size={15}/>{readOnly ? "查看任务详情" : "编辑任务"}
        </button>
        {active && <button type="button" onClick={() => show("new")}>
          <MessageSquarePlus size={15}/>另开讨论
        </button>}
        {(task.blocker || result) && offer}
        {work.length > 1 ? <button type="button" onClick={() => show("history")}>
          <FileStack size={15}/>委托与交付 ({work.length})
        </button> : last?.closed && <button type="button" onClick={() => goRoom(room.id, "tasks", last.root.id)}>
          <FileStack size={15}/>查看原委托
        </button>}
      </TaskActions>
      {topics.length > 1 && (
        <select className="topic-switch" aria-label="切换讨论" title={activeTopic.title} value={activeTopic.id}
          onChange={event => goProjectTask(room.id, taskId, event.target.value)}>
          {topics.map(t => <option key={t.id} value={t.id}>{t.title}</option>)}
        </select>
      )}
      {reason && task.blocker && <p className="task-reason pre">{task.blocker}</p>}
    </div>
    <GroupFeed key={activeTopic.id} room={room} desk={desk} assign={commission}
      edit={edit} drafts={drafts} anchor={anchor} topic={activeTopic} canAssign={!!ready} lastResult={result}/>
    {dialog === "new" && <NewTopic room={room} task={task} close={close}/>}
    {dialog === "edit" && <QuestionEditor room={room} desk={desk} item={task}
      tasks={work.map(t => t.root)} close={close}/>}
    {dialog === "history" && <TaskHistory room={room} work={work} close={close}/>}
  </div>
}
