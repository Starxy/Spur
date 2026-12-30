import { useEffect, useState } from "react"
import { useQuery } from "@tanstack/react-query"
import {
  Archive,
  ArrowUpRight,
  ChevronRight,
  FileClock,
  FolderUp,
  PanelRight,
  Pause,
  Pencil,
  Play,
  Plus,
  ShieldCheck,
  Users,
} from "lucide-react"
import { WorkSummary, scopeText } from "./WorkFields"
import { Avatar } from "./Avatar"
import { MaterialLink } from "./Files"
import { RoomEditor } from "./Rooms"
import { ProjectOverview, QuestionWork } from "./ProjectOverview"
import { Notebook } from "./ResearchLog"
import { AssignmentForm, isTask, type Assignment, type GroupDrafts } from "./RoomMessages"
import { finished, GroupFeed, needsDecision, TaskDetail, TaskList } from "./RoomTimeline"
import { Reports } from "./Reports"
import { active, api, goRoom, names, navigate, returnToHome, showTime, type Kind, type Room, type Route, type Stage } from "./api"
import { Back, Busy, Confirm, Dialog, ErrorNote, Icon, type Desk } from "./shared"

type PageProps = { id: string; route: Route; desk: Desk; drafts: GroupDrafts }
type DetailProps = { room: Room; desk: Desk; edit: (k: Kind) => void; stage: (s: Stage) => void }
function Details({ room, desk, edit, stage }: DetailProps) {
  const { members } = room
  const live = room.stage === "active"
  const archived = room.stage === "archived"
  const project = room.kind === "project"
  const files = desk.data.materials.filter((f) => members.some((p) => p.materials.includes(f.id) || p.library?.includes(f.id)))
  return (
    <div className="details room-details">
      <div className="line">
        <h3 className="grow">{project ? "课题目标" : "讨论主题"}</h3>
        {!archived && (
          <button className="link" onClick={() => edit(room.kind)}>
            <Pencil size={14} />
            管理{project ? "课题" : "群聊"}
          </button>
        )}
      </div>
      <p className="pre">{room.goal || "没有填写主题。"}</p>
      <section>
        <div className="line">
          <h3 className="grow">
            <Users size={15} />
            参与成员 <span>{members.filter((m) => !m.disabled).length}</span>
          </h3>
          {!archived && (
            <button className="link" onClick={() => edit(room.kind)}>
              调整分工
            </button>
          )}
        </div>
        {members.map((m) => (
          <button key={m.member_id} className="person-link" onClick={() => navigate("person", m.member_id)}>
            <Avatar color={m.color} size={32} />
            <span className="grow">
              <strong>{m.name}</strong>
              {m.member_id === room.lead_id && <span className="lead-tag">负责人</span>}
              <span className="hint">{m.disabled ? "已停用" : m.duty || m.role}</span>
              <span className="hint">
                {names[m.runtime]} · {m.materials.length} 份材料{m.library?.length ? " · 资料集 " + m.library.length + " 份" : ""}{m.can_ask ? " · 可咨询" : ""}
              </span>
              {project && (m.terminal !== "off" || m.tools.length > 0) && (
                <span className="hint">{scopeText(m)}</span>
              )}
            </span>
            <ChevronRight size={14} />
          </button>
        ))}
        {!members.length && <p className="hint">还没有成员。</p>}
        <p className="hint">群聊关闭终端。{project && "委托使用独立工作区。"}</p>
      </section>
      <section>
        <div className="line">
          <h3 className="grow">
            <ShieldCheck size={15} />
            授权材料 <span>{files.length}</span>
          </h3>
          {!archived && (
            <button className="link" onClick={() => edit(room.kind)}>
              按人授权
            </button>
          )}
        </div>
        {files.length ? (
          files.map((f) => (
            <div key={f.id}>
              <MaterialLink desk={desk} file={f} />
              <p className="hint file-origin">
                {members
                  .filter((m) => m.materials.includes(f.id) || m.library?.includes(f.id))
                  .map((m) => m.name + (m.library?.includes(f.id) ? "（委托资料集）" : ""))
                  .join("、")}
              </p>
            </div>
          ))
        ) : (
          <p className="hint">只在材料库上传不会授权。</p>
        )}
      </section>
      <section className="options">
        {!project && !archived && (
          <button onClick={() => edit("project")}>
            <FolderUp size={15} />
            转为课题
          </button>
        )}
        {!archived && (
          <button onClick={() => stage(live ? "paused" : "active")}>
            {live ? <Pause size={15} /> : <Play size={15} />}
            {live ? "暂停工作" : "恢复工作"}
          </button>
        )}
        <button onClick={() => stage(archived ? "active" : "archived")}>
          <Archive size={15} />
          {archived ? "从归档恢复" : "归档" + (project ? "课题" : "群聊")}
        </button>
      </section>
      <section>
        <h3>
          <FileClock size={15} />
          安排记录
        </h3>
        {[...room.versions].reverse().map((v) => (
          <details key={v.revision} className="access-log">
            <summary>
              <span className="grow">{v.reason}</span>
              <ChevronRight size={14} />
            </summary>
            <div>
              <time>
                {showTime(v.created_at, true)} · 版本 {v.revision}
              </time>
              <p className="pre">
                {v.settings.title}　{v.settings.goal}
              </p>
              {v.settings.members.map((m) => (
                <div key={m.member_id}>
                  <p>
                    {m.name}
                    {m.member_id === v.settings.lead_id ? "（负责人）" : ""} · {m.duty || m.role} ·{" "}
                    {names[m.runtime]} {m.model}
                    {m.can_ask ? " · 可咨询" : ""}
                  </p>
                  <WorkSummary work={m} data={desk.data} />
                  {desk.data.materials
                    .filter((f) => m.materials.includes(f.id) || m.library?.includes(f.id))
                    .map((f) => (
                      <button key={f.id} className="link" onClick={() => desk.preview(f.id)}>
                        {f.name} · {f.sha256.slice(0, 8)}{m.library?.includes(f.id) && " · 资料集"}
                      </button>
                    ))}
                </div>
              ))}
            </div>
          </details>
        ))}
      </section>
    </div>
  )
}

type ViewProps = Omit<PageProps, "id"> & {
  room: Room
  plan?: Assignment
  assign: (plan?: Assignment) => void
}
function RoomView({ room, route, desk, drafts, plan, assign }: ViewProps) {
  const overview = room.kind === "project" && !route.tab && !route.question
  const [wide, setWide] = useState(() => window.matchMedia("(min-width: 1180px)").matches)
  const [panel, show] = useState(false)
  const [editing, edit] = useState<Kind>()
  const [transition, setTransition] = useState<{ stage: Stage; revision: number; from: Stage }>()
  const stage = transition?.stage
  const change = (stage: Stage) => setTransition({ stage, revision: room.revision, from: room.stage })
  const project = room.kind === "project"
  const live = room.stage === "active"
  const people = room.members.filter((m) => !m.disabled)
  const lead = people.find((p) => p.member_id === room.lead_id)
  const tasks = room.posts.filter(isTask)
  const pending = tasks.filter((p) => !finished(room, p))
  const requests = room.posts.filter((p) => needsDecision(room, p))
  const decisions = requests.length
  const reports = room.posts.filter(
    (p) => p.kind === "submit_report" || (p.kind === "submit_result" && p.reply_to === p.root_id)
  )
  const incomplete = reports.filter((p) => p.delivery_check?.incomplete)
  const alerts = decisions + incomplete.length
  const task = tasks.find((p) => p.id === route.task)
  const tab = project ? route.tab : undefined
  const view = { room, desk, assign }
  const editRoom = () => edit(room.kind)
  const details = <Details room={room} desk={desk} edit={edit} stage={change} />
  useEffect(() => {
    const query = matchMedia("(min-width: 1180px)")
    const sync = () => {
      setWide(query.matches)
      if (!query.matches) show(false)
    }
    sync()
    query.addEventListener("change", sync)
    return () => query.removeEventListener("change", sync)
  }, [])
  useEffect(() => {
    if (!wide || overview) show(false)
    assign(undefined)
  }, [route.tab, route.task, route.post, route.question])
  const running = pending.filter((t) =>
    room.posts.some((p) => p.root_id === t.id && p.deliveries.some((d) => active(d.status)))
  )
  const attention = pending.filter((task) => {
    const thread = room.posts.filter((p) => p.root_id === task.id)
    return !running.includes(task) || thread.some((p) =>
      p.deliveries.some((t) => t.current && ["blocked", "unknown"].includes(t.status))
    )
  })
  const recent = requests.at(-1) || attention.at(-1) || incomplete.at(-1) || running.at(-1) || reports.at(-1) || tasks.at(-1)
  const showReport = !attention.length && (!!incomplete.length || (!pending.length && !!reports.length))
  return (
    <div className={"thread room" + (overview ? " overview" : "")}>
      <div className="chat-head">
        {history.state?.homeSteps
          ? <Back label="返回工作台" onClick={returnToHome} />
          : <Back label="返回课题与群聊" onClick={() => navigate("rooms")} />}
        <div className="grow room-name">
          <h1 className={overview ? "" : "ellipsis"} title={room.title}>
            {room.title}
          </h1>
          {!overview && <button className="room-summary" onClick={() => show(!panel)}>
            <span className="ellipsis">
              {project ? "课题" : "临时群聊"} · {people.length} 位成员
              {project ? " · " + (lead ? "负责人 " + lead.name : "研究者带队") : ""}
            </span>
          </button>}
        </div>
        {!project && <Notebook room={room} desk={desk} />}
        {overview && live && lead ? (
          <button className="primary start-task study-start" onClick={() => assign({ kind: "brief", autonomous: true })}>
            自主研究
          </button>
        ) : project && !route.question && live && !!people.length && (
          <button className={(tab === "reports" || task ? "secondary" : "primary") + " start-task"}
            onClick={() => assign({ kind: lead ? "brief" : "assign_task" })}>
            {overview && <Plus size={17} />}发起委托
          </button>
        )}
        {!project && live && (
          <button className="secondary head-new" onClick={() => edit("project")}>
            转为课题
          </button>
        )}
        <Icon label={project ? "课题资料" : "群聊资料"} aria-pressed={panel} onClick={() => show(!panel)}>
          <PanelRight size={19} />
        </Icon>
        {overview && !!room.goal && <div className="project-aim">
          <p className="pre">{room.goal}</p>
          {live && lead && <button type="button" className="link detailed-start"
            onClick={() => assign({ kind: "brief" })}>
            发起委托<ArrowUpRight size={15} />
          </button>}
        </div>}
      </div>
      <div className="thread-body">
        <div className="chat">
          {project && (
            <div className="room-tabs">
              <button aria-current={!tab ? "page" : undefined} onClick={() => goRoom(room.id)}>
                概览
              </button>
              <button aria-current={tab === "discussion" ? "page" : undefined} onClick={() => goRoom(room.id, "discussion")}>
                群聊
              </button>
              <button aria-current={tab === "tasks" ? "page" : undefined} onClick={() => goRoom(room.id, "tasks")}>
                委托与任务
                {!!pending.length && <span>{pending.length}</span>}
              </button>
              <button
                aria-current={tab === "reports" ? "page" : undefined}
                onClick={() => goRoom(room.id, "reports")}
              >
                报告与决定
                {alerts ? (
                  <span className="attention" title={decisions + " 项等你决定，" + incomplete.length + " 份待核对"}>{alerts}</span>
                ) : (
                  !!reports.length && <span>{reports.length}</span>
                )}
              </button>
              <Notebook room={room} desk={desk} />
            </div>
          )}
          {!live && (
            <div className="state-line">
              <span className="grow">
                {room.stage === "paused" ? "工作已暂停，未发出的队列已保留。" : "已归档，仅供回看。"}
              </span>
              <button className="link" onClick={() => change("active")}>
                {room.stage === "paused" ? "恢复工作" : "从归档恢复"}
              </button>
            </div>
          )}
          {tab === "discussion" && recent && live && (
            <button
              className="activity-strip"
              onClick={() =>
                decisions || showReport ? goRoom(room.id, "reports") : goRoom(room.id, "tasks", recent.id)
              }
            >
              <span>
                {decisions
                  ? decisions + " 项等你决定"
                  : attention.length
                    ? attention.length + " 项待处理"
                    : incomplete.length
                      ? incomplete.length + " 份待核对"
                    : running.length
                      ? running.length + " 项进行中"
                      : showReport
                        ? "最新提交"
                        : "最近委托"}
              </span>
              <span className="ellipsis grow">{recent.body.replaceAll("**", "")}</span>
              <ChevronRight size={14} />
            </button>
          )}
          {project && route.question ? (
            <QuestionWork key={route.question} {...view} questionId={route.question} edit={editRoom} />
          ) : overview ? (
            <ProjectOverview {...view} edit={editRoom} details={() => show(true)} />
          ) : tab === "tasks" ? (
            task ? (
              <TaskDetail key={task.id} root={task} anchor={route.post} {...view} />
            ) : (
              <TaskList {...view} />
            )
          ) : tab === "reports" ? (
            <Reports {...view} anchor={route.post} />
          ) : (
            <GroupFeed {...view} edit={editRoom} drafts={drafts} anchor={route.post} />
          )}
        </div>
        {panel &&
          (wide && !overview ? (
            <aside className="context" aria-label={project ? "课题资料" : "群聊资料"}>
              {details}
            </aside>
          ) : (
            <Dialog className="drawer" title={project ? "课题资料" : "群聊资料"} close={() => show(false)}>
              {details}
            </Dialog>
          ))}
      </div>
      {editing && <RoomEditor desk={desk} kind={editing} room={room} close={() => edit(undefined)} />}
      {plan && <AssignmentForm plan={plan} room={room} desk={desk} close={() => assign(undefined)} />}
      {transition && (
        <Confirm
          title={stage === "paused" ? "暂停这里的工作？" : stage === "archived" ? "归档并停止工作？" : "恢复工作？"}
          label={stage === "paused" ? "确认暂停" : stage === "archived" ? "确认归档" : "确认恢复"}
          danger={stage === "archived"}
          close={() => setTransition(undefined)}
          onConfirm={async () => {
            await api("/rooms/" + room.id + "/stage", "POST", { revision: transition.revision, stage })
          }}
        >
          {stage === "paused"
            ? "暂缓新投递和自动唤醒，请求中断在途工作。尚未投递的队列会保留，已发出的操作不会重发。"
            : stage === "archived"
              ? "将取消未发出的工作并请求中断当前执行。记录保留，恢复后成员会使用新会话。"
              : transition.from === "paused"
                ? "恢复未投递的队列和后续协作。已中断的工作请从原委托检查并跟进。"
                : "保留原分工和材料范围，旧记录不会自动带入新会话。"}
        </Confirm>
      )}
    </div>
  )
}

export function RoomPage({ id, route, desk, drafts }: PageProps) {
  const [plan, assign] = useState<Assignment>()
  const info = useQuery({
    queryKey: ["room", id],
    queryFn: () => api<Room>("/rooms/" + id),
    refetchInterval: (q) => {
      const room = q.state.data
      if (!room || room.posts.some((p) => p.deliveries.some((t) => active(t.status)))) return 1100
      // Another window may answer while the researcher is still typing.
      const deciding = room.stage === "active" && plan?.kind === "decision" && plan.ref && needsDecision(room, plan.ref)
      return deciding ? 1100 : 5000
    },
  })
  if (!info.data)
    return (
      <div className="center">
        {info.isError ? (
          <ErrorNote message={info.error.message}>
            <button className="link" onClick={() => info.refetch()}>
              重试
            </button>
            {history.state?.homeSteps
              ? <button className="link" onClick={returnToHome}>返回工作台</button>
              : <button className="link" onClick={() => navigate("rooms")}>返回课题与群聊</button>}
          </ErrorNote>
        ) : (
          <Busy>正在读取记录…</Busy>
        )}
      </div>
    )
  return (
    <>
      {info.isError && (
        <ErrorNote message="未取得最新进展。">
          <button className="link" onClick={() => info.refetch()}>
            重新连接
          </button>
        </ErrorNote>
      )}
      <RoomView room={info.data} route={route} desk={desk} drafts={drafts} plan={plan} assign={assign} />
    </>
  )
}
