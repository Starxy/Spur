import { useState } from "react"
import { ArrowLeft, ChevronRight, FileStack, MessageSquarePlus, Pencil, Plus } from "lucide-react"
import { api, goProjectTask, goRoom, historical, recordId, showTime, useAction,
  type ProjectQuestion, type Room, type TaskTopic } from "./api"
import { Busy, Dialog, ErrorNote, Icon } from "./shared"
import { ResultFile } from "./Files"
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
          {result?.files.map(f => <ResultFile key={f.id} file={f}/>)}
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

export function ProjectTask({ room, desk, assign, drafts, taskId, topicId, anchor, tasks, edit }: View & {
  drafts: GroupDrafts
  taskId: string
  topicId?: string
  anchor?: string
  tasks: TaskProgress[]
  edit: () => void
}) {
  const [dialog, show] = useState<"new" | "edit" | "history">()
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
  const result = work.find(t => t.result)?.result
  const ongoing = last && !last.closed
  const owner = room.members.find(m => m.member_id === task.owner_id && !m.disabled)
  const active = room.stage === "active" && !task.resolution
  const ready = active && !ongoing && (owner || (!task.owner_id && room.members.some(p => !p.disabled)))
  const close = () => show(undefined)
  function commission(plan: Assignment) {
    if (!task || !ready) return
    const assignment = questionPlan(room, task)
    assign({ ...plan, ...assignment, kind: plan.autonomous ? "brief" : assignment.kind })
  }
  return <div className="chat project-task">
    <div className="project-task-head">
      <div className="task-title">
        <Icon label="返回课题概览" onClick={back}><ArrowLeft size={18}/></Icon>
        <h2 className="grow" title={task.title}>{task.title}</h2>
        <Icon label={room.stage === "archived" || ongoing ? "查看任务详情" : "编辑任务"}
          onClick={() => show("edit")}><Pencil size={16}/></Icon>
        {ready && <button className="secondary task-commission" onClick={() => assign(questionPlan(room, task))}>
          <Plus size={15}/>{last ? "再次委托" : "发起委托"}
        </button>}
      </div>
      <div className="task-summary">
        <span>{owner?.name || "待分派"}</span>
        {task.resolution ? <span className="success">已完成</span> :
          task.blocker ? <span className="warn-text ellipsis" title={task.blocker}>受阻 · {task.blocker}</span> :
          last ? <button className="link small" onClick={() => openProgress(room, last)}>
            <Status room={room} task={last}/><ChevronRight size={14}/>
          </button> : null}
        {work.length > 0 && <button className="link small" onClick={() => show("history")}>
          <FileStack size={15}/>委托与交付 ({work.length})
        </button>}
      </div>
      <div className="topic-switch">
        <select aria-label="切换讨论" value={activeTopic.id} onChange={event => goProjectTask(room.id, taskId, event.target.value)}>
          {topics.map(t => <option key={t.id} value={t.id}>{t.title}</option>)}
        </select>
        {active && <button type="button" className="quiet" onClick={() => show("new")}>
          <MessageSquarePlus size={16}/>另开讨论
        </button>}
      </div>
    </div>
    <GroupFeed key={activeTopic.id} room={room} desk={desk} assign={commission}
      edit={edit} drafts={drafts} anchor={anchor} topic={activeTopic} canAssign={!!ready} lastResult={result}/>
    {dialog === "new" && <NewTopic room={room} task={task} close={close}/>}
    {dialog === "edit" && <QuestionEditor room={room} desk={desk} item={task}
      tasks={work.map(t => t.root)} close={close}/>}
    {dialog === "history" && <TaskHistory room={room} work={work} close={close}/>}
  </div>
}
