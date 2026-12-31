import { useState } from "react"
import {
  ArrowRight, ArrowUpRight, Check, CheckCircle2, ChevronRight, CircleHelp, MessageCircle,
  Circle, FileStack, ListChecks, Plus, Settings2, X,
} from "lucide-react"
import { Avatar } from "./Avatar"
import { Reconnect } from "./Connections"
import { memoryChanged, MemoryButton } from "./Memory"
import { QuestionEditor } from "./QuestionEditor"
import { Status, TaskRow, type View } from "./RoomTimeline"
import { AssignmentForm, GroupComposer, publicPost, type Assignment, type GroupDrafts } from "./RoomMessages"
import { finished, isReturn, isTask, openProgress, taskSections, type TaskProgress } from "./taskProgress"
import { goProjectTask, goRoom, returnToHome, type ProjectQuestion, type Room } from "./api"
import { excerpt } from "./excerpt"
import "./project.css"

type Item = { question: ProjectQuestion; work: TaskProgress[] }

export function questionPlan(room: Room, question: ProjectQuestion): Assignment {
  const target = question.owner_id || undefined
  return { kind: target && target === room.lead_id ? "brief" : "assign_task", target, question }
}

export function QuestionWork({ room, desk, questionId, edit }: View & { questionId: string; edit: () => void }) {
  const [draft, start] = useState<Assignment>()
  const [editing, arrange] = useState(false)
  const overview = () => goRoom(room.id)
  // Follow roster changes until a draft opens. From then on, preserve the original recipient and text.
  if (draft) return <AssignmentForm inline plan={draft} room={room} desk={desk}
    close={history.state?.homeSteps ? returnToHome : overview} />
  const question = room.questions.find(q => q.id === questionId)
  const tasks = room.posts.filter(p => p.project_question?.id === questionId && isTask(p))
  const work = tasks.findLast(p => p.epoch === room.epoch)
  const report = work && room.posts.find(p => p.root_id === work.id && isReturn(p))
  const people = room.members.filter(m => !m.disabled)
  const owner = people.some(m => !question?.owner_id || m.member_id === question.owner_id)
  if (!editing && question && !question.resolution && room.stage === "active" && owner &&
      (!work || (finished(room, work) && !report))) {
    start(questionPlan(room, question))
    return null
  }
  return <div className="page-scroll">
    <div className="work-width question-state">
      <h2>{question?.title || "未找到这项任务"}</h2>
      {question?.resolution ? <p className="pre">{question.resolution}</p> :
        report ? <button className="primary" onClick={() => goRoom(room.id, "reports", report.id)}>查看交回</button> :
        work && !finished(room, work) ? <button className="primary"
          onClick={() => goRoom(room.id, "tasks", work.id)}>查看进展</button> :
        question && !owner && room.stage === "active" ? <>
          <p>{people.length ? "原接手人已离开课题。" : "请先为课题添加成员。"}</p>
          {people.length ? <button className="primary" onClick={() => arrange(true)}>更换接手人</button> :
            <button className="primary" onClick={edit}>添加成员</button>}
        </> : null}
      <button className="link" onClick={overview}>查看课题概览<ArrowRight size={15} /></button>
      {editing && question && <QuestionEditor room={room} desk={desk} item={question} tasks={tasks} close={() => arrange(false)} />}
    </div>
  </div>
}

function QuestionRow({ item, room, assign, edit }: Pick<View, "room" | "assign"> & {
  item: Item; edit: () => void
}) {
  const { question: q, work } = item
  const latest = work.at(-1)
  const task = latest && !latest.closed ? latest : undefined
  const report = latest?.result
  const owner = room.members.find(m => !m.disabled && m.member_id === (task?.root.recipients[0] || q.owner_id))
  const needsAnswer = task?.request
  const ready = room.stage === "active" && (owner || (!q.owner_id && room.members.some(m => !m.disabled)))
  const topics = new Set(room.topics.filter(t => t.task_id === q.id).map(t => t.id))
  const discussion = room.posts.findLast(p => p.topic_id && topics.has(p.topic_id) && p.epoch === room.epoch)
  const returned = work.filter(t => t.result).length
  const open = () => goProjectTask(room.id, q.id)
  return <div id={"question-" + q.id} className={"plan-item" + (q.resolution ? " concluded" : "")}>
    <button className="question-name" onClick={open} title={q.title}>
      {q.resolution ? <CheckCircle2 size={18} /> : needsAnswer || q.blocker ? <CircleHelp size={18} /> : <Circle size={16} />}
      <span className="grow">
        <strong>{q.title}</strong>
        {memoryChanged(latest?.root) && <span className="warn-text small">　所用记忆有变化</span>}
        {q.resolution
          ? <span className="summary-line">{q.resolution}</span>
          : <span className="line question-meta">
            {task ? <Status room={room} task={task} /> : q.blocker ? <span className="warn-text">受阻</span> : report ? (
              report.epoch !== room.epoch ? <span>已有交回</span> :
                <span className="warn-text">{report.delivery_check?.incomplete ? "提交待核对" : "待确认"}</span>
            ) : latest ? <span>上次委托已停止</span> : <span>{discussion ? "讨论中" : owner ? "待开始" : "待分派"}</span>}
            {q.blocker ? <span className="grow ellipsis" title={q.blocker}>{q.blocker}</span> :
              <>{discussion && <span>{topics.size} 段讨论</span>}{!!returned && <span>{returned} 次交回</span>}</>}
          </span>}
      </span>
    </button>
    {q.resolution ? <button className="conclusion-open" onClick={edit} aria-label={"查看完成情况 · " + q.title}>
      <ChevronRight size={17} />
    </button> : <>
      <button className="person-on-task" onClick={edit} aria-label={"查看分工 · " + q.title}>
        {owner ? <><Avatar color={owner.color} size={25} /><span className="ellipsis">{owner.name}</span></> : <span>待分派</span>}
      </button>
      {task ? <button className="plan-next" onClick={() => openProgress(room, task)}>
        {needsAnswer ? "答复" : "进展"}<ChevronRight size={15} />
      </button> : report ? <button className="plan-next" onClick={() => goRoom(room.id, "reports", report.id)}>
        {report.kind === "submit_report" ? "报告" : "结果"}<ChevronRight size={15} />
      </button> : q.blocker || discussion ? <button className="plan-next" onClick={open}>
        查看<ChevronRight size={15} />
      </button> : ready ? <button className="plan-next" aria-label={(owner ? "委托给 " + owner.name : "选择接手人") + " · " + q.title}
        onClick={() => assign(questionPlan(room, q))}>{owner ? "委托" : "分派"}<ArrowUpRight size={15} /></button> :
        <button className="plan-next" onClick={edit}>{room.stage === "active" ? "安排" : "查看"}<ChevronRight size={15} /></button>}
    </>}
  </div>
}

function WorkList({ room, tasks, title, more }: { room: Room; tasks: TaskProgress[]; title: string; more: boolean }) {
  return <section className="plan-section">
    <div className="plan-heading">
      <h2>{title}{title !== "最近委托" && <span className="count">{tasks.length}</span>}</h2>
      {more && <button className="quiet" onClick={() => goRoom(room.id, "tasks")}>全部委托<ArrowRight size={14} /></button>}
    </div>
    {tasks.slice(0, 3).map(task => <TaskRow key={task.root.id} room={room} task={task} overview />)}
  </section>
}

export function ProjectOverview({ room, desk, assign, tasks, details, edit, drafts }: View & {
  tasks: TaskProgress[]; details: () => void; edit: () => void; drafts: GroupDrafts
}) {
  const [owner, filterOwner] = useState<string>()
  const [editing, open] = useState<string>()
  const people = room.members.filter(m => !m.disabled)
  const files = new Set(people.flatMap(m => [...m.materials, ...(m.library ?? [])])).size
  const filterPerson = people.find(p => p.member_id === owner)
  const items = room.questions.map(question => ({
    question, work: tasks.filter(t => t.root.project_question?.id === question.id).sort((a, b) => a.root.seq - b.root.seq),
  }))
  const selected = items.find(i => i.question.id === editing)
  const filtered = items.filter(({ question: q, work }) => {
    const last = work.at(-1)
    const assigned = last && !last.closed ? last.root.recipients[0] : q.owner_id
    return !filterPerson || assigned === owner
  })
  const todos = filtered.filter(i => !i.question.resolution)
  const known = filtered.filter(i => i.question.resolution)
  const unplanned = tasks.filter(t => !t.root.project_question && t.root.epoch === room.epoch &&
    (!filterPerson || t.root.recipients.includes(filterPerson.member_id)))
  const active = taskSections(unplanned.filter(t => t.group !== "history"))
  const recent = unplanned.filter(t => t.group === "history")
  const lastPost = room.posts.findLast(p => !p.topic_id && p.epoch === room.epoch && publicPost(p))
  const row = (item: Item) => <QuestionRow key={item.question.id} room={room} item={item} assign={assign}
    edit={() => open(item.question.id)} />
  const live = room.stage === "active"
  const editable = room.stage !== "archived"
  return <div className="page-scroll plan-scroll" tabIndex={0} aria-label="课题概览">
    <div className="plan-sheet">
      <div className="plan-columns">
        <div className="plan-main">
          {live && !people.length && <div className="plan-blank">
            <button className="secondary" onClick={edit}><Plus size={16} />邀请成员</button>
          </div>}
          {filterPerson && <div className="plan-filters">
            <button onClick={() => filterOwner(undefined)}>{filterPerson.name}<X size={14} aria-label="清除成员" /></button>
          </div>}
          <section className="plan-section">
            <div className="plan-heading">
              <h2>课题任务{todos.length > 0 && <span className="count">{todos.length}</span>}</h2>
              {editable && <button className="link" onClick={() => open("new")}><Plus size={16} />新建任务</button>}
            </div>
            {!!todos.length && todos.map(row)}
            {!todos.length && <div className="plan-blank">
              <ListChecks size={23} />
              {room.example_brief && !items.length && !tasks.length ? <h3 className="grow">已有委托草稿</h3> :
                <span className="grow">{!items.length ? "接下来要完成哪件事？可以先建任务，稍后再分工。" :
                  filterPerson ? "该成员暂无待办" : "当前任务均已完成"}</span>}
              {live && !!people.length && room.example_brief && !items.length &&
                <button className="secondary" onClick={() => assign({ kind: room.lead_id ? "brief" : "assign_task" })}>查看委托草稿</button>}
            </div>}
          </section>
          {active.map(({ title, items }, index) => <WorkList key={title} room={room} tasks={items} title={title}
            more={index === 0 || items.length > 3} />)}
          {!!known.length && <section className="plan-section">
            <div className="plan-heading"><h2>已完成 <span className="count">{known.length}</span></h2></div>
            {known.map(row)}
          </section>}
          {!!recent.length && <WorkList room={room} tasks={recent} title="最近委托" more={!active.length} />}
          {(lastPost || (live && !!people.length)) && <section className="plan-section project-talk">
            <div className="plan-heading"><h2>课题群聊</h2></div>
            {lastPost && <button className="last-discussion" onClick={() => goRoom(room.id, "discussion")}>
              <MessageCircle size={15} />最近讨论
              <span className="grow ellipsis">{excerpt(lastPost.body.slice(0, 140))}</span>
              <ChevronRight size={15} />
            </button>}
            {live && !!people.length && <div className="project-compose">
              <GroupComposer key={room.id + "/" + room.epoch} room={room} desk={desk} drafts={drafts} edit={edit}
                clear={() => undefined} study={room.lead_id ? assign : undefined}
                latest={() => { if (location.hash === "#room/" + room.id) goRoom(room.id, "discussion") }} />
            </div>}
          </section>}
        </div>
        <aside aria-label="课题分工与材料" className="plan-aside">
          <section className="plan-section">
            <div className="plan-heading">
              <h2>成员分工</h2>
              {editable && <button className="quiet" onClick={edit}><Settings2 size={15} />调整分工</button>}
            </div>
            {people.map(m => (
              <div key={m.member_id} className="plan-member">
              <button className="person-on-plan" disabled={!items.length}
                aria-label={"筛选 " + m.name + " 的任务"} aria-pressed={m.member_id === owner}
                onClick={() => filterOwner(m.member_id === owner ? undefined : m.member_id)}>
                <Avatar color={m.color} size={34} />
                <span className="grow"><strong>{m.name}</strong>
                  {room.lead_id === m.member_id && <span className="lead-tag">负责人</span>}
                  <span className="summary-line">{m.duty || m.role}</span>
                </span>
                {m.member_id === owner && <Check size={16} />}
              </button>
              {desk.data.runtimes[m.runtime].state === "login" && <Reconnect desk={desk} name={m.runtime} compact />}
              </div>
            ))}
            {!people.length && <p className="plan-blank">还没有参与成员</p>}
          </section>
          <section className="plan-section project-resources">
            <div className="plan-heading"><h2>资料与记忆</h2></div>
            {!!files && <button className="resource-jump" onClick={details}>
              <FileStack size={16} />单独分享的材料<span>{files} 份</span><ChevronRight size={15} />
            </button>}
            <MemoryButton label="研究记忆" room={room} desk={desk} />
          </section>
        </aside>
      </div>
      {editing && <QuestionEditor room={room} desk={desk} item={selected?.question} tasks={selected?.work.map(t => t.root) || []}
        owner={filterPerson?.member_id} close={() => open(undefined)} />}
    </div>
  </div>
}
