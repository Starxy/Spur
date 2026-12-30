import { useState } from "react"
import {
  ArrowRight, ArrowUpRight, Check, CheckCircle2, ChevronRight, Circle, CircleDashed, CircleHelp,
  FileStack, ListChecks, Plus, Settings2, X,
} from "lucide-react"
import { Avatar } from "./Avatar"
import { memoryChanged, MemoryButton } from "./Memory"
import { QuestionEditor } from "./QuestionEditor"
import { Status, TaskRow, type View } from "./RoomTimeline"
import { AssignmentForm, type Assignment } from "./RoomMessages"
import { finished, isReturn, isTask, openProgress, taskSections, type TaskProgress } from "./taskProgress"
import { goRoom, returnToHome, type ProjectQuestion, type Room } from "./api"
import "./project.css"

type Item = { question: ProjectQuestion; work: TaskProgress[] }

function byPhase(questions: ProjectQuestion[]) {
  const groups = new Map<string, ProjectQuestion[]>()
  for (const q of questions) {
    const name = q.phase || "未分阶段"
    const group = groups.get(name)
    if (group) group.push(q)
    else groups.set(name, [q])
  }
  return groups
}

function Progress({ room, phase, filter }: { room: Room; phase?: string; filter: (phase?: string) => void }) {
  const phases = byPhase(room.questions)
  const resolved = room.questions.filter(q => q.resolution).length
  return <section aria-label="研究进度" className="phase-section">
    <div className="plan-heading">
      <h2>研究进度</h2>
      <span className="progress-label"><b>{resolved}</b> / {room.questions.length} 个问题已解决</span>
    </div>
    <div className="phase-index">
      {[...phases].map(([name, qs]) => {
        const count = qs.filter(q => q.resolution).length
        const done = count === qs.length
        return <button key={name} className={done ? "phase-complete" : ""} aria-pressed={phase === name}
          title={name + " · 已解决 " + count + " / " + qs.length}
          onClick={() => filter(phase === name ? undefined : name)}>
          <span className="phase-track"><i style={{ width: (100 * count / qs.length) + "%" }} /></span>
          <span className="phase-name">
            {done ? <CheckCircle2 size={16} aria-label="已解决" /> : <CircleDashed size={16} />}
            <span>{name}</span>
            {qs.length > 1 && <small>{count} / {qs.length}</small>}
          </span>
        </button>
      })}
    </div>
  </section>
}

function questionPlan(room: Room, question: ProjectQuestion): Assignment {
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
      <h2>{question?.title || "未找到这项问题"}</h2>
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
  const latest = work.findLast(t => t.root.epoch === room.epoch)
  const task = latest && !latest.closed ? latest : undefined
  const report = latest?.result
  const owner = room.members.find(m => !m.disabled && m.member_id === (task?.root.recipients[0] || q.owner_id))
  const needsAnswer = task?.request
  const ready = room.stage === "active" && (owner || (!q.owner_id && room.members.some(m => !m.disabled)))
  const open = !q.resolution && latest && (task || report) ? () => openProgress(room, latest) : edit
  return <div id={"question-" + q.id} className={"plan-item" + (q.resolution ? " concluded" : "")}>
    <button className="question-name" onClick={open} title={q.title}>
      {q.resolution ? <CheckCircle2 size={18} /> : needsAnswer ? <CircleHelp size={18} /> : <Circle size={17} />}
      <span className="grow">
        <strong>{q.title}</strong>
        {memoryChanged(latest?.root) && <span className="warn-text small">　所用记忆有变化</span>}
        {q.resolution
          ? <span className="summary-line">{q.resolution}</span>
          : <span className="line question-meta">
            {q.phase && <span>{q.phase}</span>}
            {task ? <Status room={room} task={task} /> : report ? (
              <span className="warn-text">{report.delivery_check?.incomplete ? "提交待核对" : "待判断"}</span>
            ) : latest ? <span>上次委托已停止</span> : !q.phase && <span>尚未委托</span>}
          </span>}
      </span>
    </button>
    {q.resolution ? <button className="conclusion-open" onClick={edit} aria-label={"查看结论 · " + q.title}>
      <ChevronRight size={17} />
    </button> : <>
      <button className="person-on-task" onClick={edit} aria-label={"查看分工 · " + q.title}>
        {owner ? <><Avatar color={owner.color} size={25} /><span className="ellipsis">{owner.name}</span></> : <span>待分派</span>}
      </button>
      {task ? <button className="plan-next" onClick={() => openProgress(room, task)}>
        {needsAnswer ? "答复" : "进展"}<ChevronRight size={15} />
      </button> : report ? <button className="plan-next" onClick={() => goRoom(room.id, "reports", report.id)}>
        {report.kind === "submit_report" ? "报告" : "结果"}<ChevronRight size={15} />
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

export function ProjectOverview({ room, desk, assign, tasks, details, edit }: View & {
  tasks: TaskProgress[]; details: () => void; edit: () => void
}) {
  const [phase, filterPhase] = useState<string>()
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
    return (!phase || (q.phase || "未分阶段") === phase) && (!filterPerson || assigned === owner)
  })
  const todos = filtered.filter(i => !i.question.resolution)
  const known = filtered.filter(i => i.question.resolution)
  const running = todos.some(i => i.work.some(w => !w.closed))
  const unplanned = tasks.filter(t => !t.root.project_question && t.root.epoch === room.epoch)
  const active = taskSections(unplanned.filter(t => t.group !== "history"))
  const recent = unplanned.filter(t => t.group === "history")
  const showPlan = !!items.length || !unplanned.length
  const row = (item: Item) => <QuestionRow key={item.question.id} room={room} item={item} assign={assign}
    edit={() => open(item.question.id)} />
  const live = room.stage === "active"
  const editable = room.stage !== "archived"
  return <div className="page-scroll plan-scroll" tabIndex={0} aria-label="课题概览">
    <div className="plan-sheet">
      {!!items.length && <Progress room={room} phase={phase} filter={filterPhase} />}
      <div className="plan-columns">
        <div className="plan-main">
          {(phase || filterPerson) && <div className="plan-filters">
            {phase && <button onClick={() => filterPhase(undefined)}>{phase}<X size={14} aria-label="清除阶段" /></button>}
            {filterPerson && <button onClick={() => filterOwner(undefined)}>{filterPerson.name}<X size={14} aria-label="清除成员" /></button>}
          </div>}
          {active.map(({ title, items }, index) => <WorkList key={title} room={room} tasks={items} title={title}
            more={index === 0 || items.length > 3} />)}
          {showPlan && <section className="plan-section">
            <div className="plan-heading">
              <h2>{running ? "待办与进行中" : "研究问题"} {!!todos.length && <span className="count">{todos.length}</span>}</h2>
              {editable && <button className="quiet" onClick={() => open("new")}><Plus size={16} />添加问题</button>}
            </div>
            {!!todos.length && todos.map(row)}
            {!todos.length && <div className="plan-blank">
              <ListChecks size={23} />
              {room.example_brief && !items.length && !tasks.length ? <h3 className="grow">组会委托待确认</h3> :
                <span className="grow">{!items.length ? "还没有研究问题" :
                  phase || filterPerson ? "这个范围没有待办" : "计划中的问题已有结论"}</span>}
              {live && !!people.length && room.example_brief && !items.length &&
                <button className="secondary" onClick={() => assign({ kind: room.lead_id ? "brief" : "assign_task" })}>查看示例委托</button>}
            </div>}
          </section>}
          {!!known.length && <section className="plan-section">
            <div className="plan-heading"><h2>已有结论 <span className="count">{known.length}</span></h2></div>
            {known.map(row)}
          </section>}
          {!!recent.length && <WorkList room={room} tasks={recent} title="最近委托" more={!active.length} />}
          {!showPlan && editable && <button className="quiet add-plan" onClick={() => open("new")}>
            <Plus size={16} />添加问题
          </button>}
        </div>
        <aside aria-label="课题分工与材料" className="plan-aside">
          <section className="plan-section">
            <div className="plan-heading">
              <h2>成员分工</h2>
              {editable && <button className="quiet" onClick={edit}><Settings2 size={15} />调整分工</button>}
            </div>
            {people.map(m => (
              <button key={m.member_id} className="person-on-plan" disabled={!items.length}
                aria-label={"筛选 " + m.name + " 的问题"} aria-pressed={m.member_id === owner}
                onClick={() => filterOwner(m.member_id === owner ? undefined : m.member_id)}>
                <Avatar color={m.color} size={34} />
                <span className="grow"><strong>{m.name}</strong>
                  {room.lead_id === m.member_id && <span className="lead-tag">负责人</span>}
                  <span className="summary-line">{m.duty || m.role}</span>
                </span>
                {m.member_id === owner && <Check size={16} />}
              </button>
            ))}
            {!people.length && <p className="plan-blank">还没有参与成员</p>}
          </section>
          <section className="plan-section project-resources">
            <div className="plan-heading"><h2>资料与记忆</h2></div>
            <button className="resource-jump" onClick={details}>
              <FileStack size={16} />授权材料<span>{files} 份</span><ChevronRight size={15} />
            </button>
            <MemoryButton label="研究记忆" room={room} desk={desk} />
          </section>
        </aside>
      </div>
      {editing && <QuestionEditor room={room} desk={desk} item={selected?.question} tasks={selected?.work.map(t => t.root) || []}
        phase={phase === "未分阶段" ? "" : phase} owner={filterPerson?.member_id} close={() => open(undefined)} />}
    </div>
  </div>
}
