import { useState } from "react"
import { useQuery } from "@tanstack/react-query"
import { CheckCircle2, CircleAlert, LockKeyhole, RefreshCw, Settings2 } from "lucide-react"
import {
  api, emptyPlan, modelLabel, modes, names, showTime, useAction, workHref,
  type Member, type Mode, type Room, type Runtime, type Stage, type TurnEngine, type Workbench, type WorkPlan,
} from "./api"
import { skillLabels, toolLabels } from "./WorkFields"
import { Reconnect } from "./Connections"
import { useMemberReturn } from "./MemberActivity"
import { Busy, ErrorNote, type Desk } from "./shared"
import "./capabilities.css"

type Context = {
  mode: "chat" | "assign_task" | "brief" | "message" | "review"
  room_id?: string
  chat_id?: string
  revision?: number
  prior_turn?: string
  requested_skills?: string[]
  engine?: TurnEngine | null
  autonomous?: boolean
  supervise?: boolean
}
type Access = "write" | "read" | null
type Grant = TurnEngine & WorkPlan & { materials: string[]; library: string[]; can_ask: boolean }
type Actual = TurnEngine & {
  id: string
  room_id?: string
  root_id?: string
  chat_id: string
  sent_at: string
  actual_model?: string
  skills: string[]
  tools: string[]
  servers: string[]
  native_tools: boolean
  directory: Access
  materials: number
  library: number
  terminal: Mode
}
type Report = {
  revision: number
  kind?: "group" | "project"
  stage?: Stage
  grant: Grant
  lead?: boolean
  peers?: number
  desktop_only?: boolean
  directory_grant?: Access
  isolated?: boolean
  review_issue?: string
  effective: Grant & {
    checking: boolean
    native_tools: boolean
    python: boolean
    manual: string[]
    directory: Access
    servers: string[]
    issues: Record<string, string>
  }
  last: Actual | null
}

function useCheck(member: Member, context: Context) {
  return useQuery({
    queryKey: ["capabilities", member.id, member.revision, context],
    queryFn: () => api<Report>("/members/" + member.id + "/capabilities?context=" +
      encodeURIComponent(JSON.stringify(context))),
    refetchInterval: q => q.state.data?.effective.checking ? 1400 : 6000,
    retry: false,
  })
}

const access = (level?: Access) => level === "write" ? "可修改" : level === "read" ? "只读" : "无目录权限"
const engine = (value: TurnEngine, data: Workbench) => names[value.runtime] + " · " + modelLabel(value, data)
const assigned = (set: WorkPlan, key: string) => set.tools.includes(key) ? "已配置" : "未配置"
const authorized = (set: WorkPlan, key: string) => set.tools.includes(key) ? "已授权" : "未授权"
const toolNames: Record<string, string> = {
  list_members: "查看团队", list_tasks: "查看任务", submit_result: "提交结果", submit_report: "提交报告",
  request_decision: "请示", assign_task: "分派任务", send_message: "咨询成员", reply_message: "答复成员",
  read_skill: "读取技能", read_material: "读取材料", search_library: "跨材料检索", recall_findings: "回看研究记录",
  list_room_files: "列出目录", read_room_file: "读取目录文件", search_room_files: "搜索目录",
  write_room_file: "写入目录文件", edit_room_file: "编辑目录文件", close_task: "结束等待", remind_task: "提醒跟进",
  discuss_plan: "复核方案",
}
function tools(ids: string[], data: Workbench) {
  return ids.map(id => data.tools.find(t => t.id === id)?.label || toolNames[id] || id).join("、")
}
function skills(work: WorkPlan, data: Workbench) {
  return skillLabels(work, data).join("、") || "无"
}
function python(work: WorkPlan) {
  if (work.tools.includes("replay_python")) return "复跑送审脚本"
  if (work.tools.includes("run_python")) return "运行实验脚本"
  return work.environment === "python" ? "复核终端" : ""
}
function review(work: WorkPlan) {
  if (work.tools.includes("request_review")) return "安排复核"
  if (work.tools.includes("read_artifact")) return "读取送审文件"
  return ""
}

type Row = [string, string, string, string, "ready" | "locked" | "warn"]
function comparison(member: Member, report: Report, data: Workbench): Row[] {
  const { grant, effective: active, stage, isolated, desktop_only, directory_grant, peers } = report
  const { issues, native_tools: native } = active
  const source = active.materials.length + active.library.length
  const search = (key: string) => active.tools.includes(key)
  const personal = (key: string) => assigned(member, key)
  const scope = (key: string) => authorized(grant, key)
  const pdfCount = (ids: string[]) => data.materials.filter(f => ids.includes(f.id) && /\.pdf$/i.test(f.name)).length
  const pdfs = (plan: Grant) => {
    const files = pdfCount(plan.materials)
    const library = pdfCount(plan.library)
    return [files && files + " 份附件", library && "资料集 " + library + " 份"].filter(Boolean).join("、")
  }
  const pdf = pdfs(active)
  const prepare = (key: string) => search(key) ? "已启用" : !grant.tools.includes(key) ? "未授权" :
    !source ? "未提供材料" : "本轮不启用"
  const permission = (key: string) => search(key) ? "ready" : "locked"
  const rows: Row[] = [
    ["模型连接", engine(member, data), engine(grant, data),
      issues.model || engine(active, data), issues.model ? "warn" : "ready"],
    ["联网搜索", "常规工作", "随工作方式", native ? "模型原生搜索" : "本轮不启用", native ? "ready" : "locked"],
    ["文献检索", personal("search_literature"), scope("search_literature"),
      search("search_literature") ? "检索授权题录" : prepare("search_literature"), permission("search_literature")],
    ["阅读 PDF", "可提取文字的 PDF", pdfs(grant) || "无 PDF", pdf || "未提供 PDF", pdf ? "ready" : "locked"],
    ["检索材料", personal("search_material"), scope("search_material"),
      search("search_library") ? "跨版本检索" : prepare("search_material"), permission("search_material")],
    ["Python 复算", python(member) || "未配置", python(grant) || "未授权",
      issues.python || (active.python ? python(active) || "复核环境" : "未启用受控复算"),
      issues.python ? "warn" : active.python ? "ready" : "locked"],
    ["终端", "复核" + modes[member.terminal], "复核" + modes[grant.terminal],
      issues.terminal || (native ? "常规终端" : modes[active.terminal]),
      issues.terminal ? "warn" : native || active.terminal !== "off" ? "ready" : "locked"],
  ]
  if (stage) rows.push(
    [report.kind === "group" ? "修改群聊目录" : "修改课题目录", "按所在空间设置", desktop_only ? "需桌面版" : access(directory_grant),
      isolated ? "隔离工作区" : desktop_only ? "需桌面版" : access(active.directory),
      active.directory === "write" ? "ready" : "locked"],
    ["咨询其他成员", "按课题设置", grant.can_ask ? "已授权" : "未授权",
      active.can_ask && peers ? "可咨询 " + peers + " 位成员" : !peers ? "没有其他成员" :
        !grant.can_ask ? "未授权" : "本轮不开放", active.can_ask && peers ? "ready" : "locked"],
    ["独立文件复核", review(member) || "未配置", review(grant) || "未授权",
      !review(active) ? review(grant) ? "本轮不开放" : "未授权" : report.review_issue || review(active),
      !review(active) ? "locked" : report.review_issue ? "warn" : "ready"],
  )
  rows.push(
    ["技能版本", skills(member, data), skills(grant, data), skills(active, data), active.skills.length ? "ready" : "locked"],
  )
  const servers = member.tools.filter(t => t.startsWith("srv_"))
  if (servers.length) {
    const labels = (ids: string[]) => toolLabels({ ...emptyPlan, tools: ids.filter(t => t.startsWith("srv_")) }, data).join("、")
    const requested = grant.tools.filter(t => t.startsWith("srv_")).length
    rows.push(["MCP 服务", labels(servers), labels(grant.tools) || "未授权", labels(active.servers) || "未启用",
      requested > active.servers.length ? "warn" : active.servers.length ? "ready" : "locked"])
  }
  return rows
}

function Matrix({ member, report, desk }: { member: Member; report: Report; desk: Desk }) {
  const { effective: active, grant } = report
  const { data } = desk
  const scope = report.kind === "group" ? "群聊授权" : report.stage ? "课题授权" : "单聊配置"
  const columns = ["成员配置", scope, "预计本轮"]
  const inactive = active.issues.member || active.issues.room
  const explicit = data.skills.filter(s => active.manual.includes(s.id) && !active.skills.includes(s.id))
  const files = data.materials.filter(f => active.materials.includes(f.id) || active.library.includes(f.id))
  return <>
    {!!inactive && <p className="note warning">{inactive}以下仅供核对设置。</p>}
    {active.issues.export && <p className="note warning">{active.issues.export}</p>}
    <table className="capability-table" aria-label={member.name + "的能力检查"}>
      <thead><tr><th scope="col">能力</th>{columns.map(c => <th scope="col" key={c}>{c}</th>)}</tr></thead>
      <tbody>
        {comparison(member, report, data).map(([name, owner, allowed, effective, state]) => <tr key={name}>
          <th scope="row">{name}</th>
          <td data-label={columns[0]}>{owner}</td>
          <td data-label={columns[1]}>{allowed}</td>
          <td data-label={columns[2]}><span className={"check-result " + (inactive ? "locked" : state)}>
            {inactive || state === "locked" ? <LockKeyhole size={14} /> :
              state === "warn" ? <CircleAlert size={15} /> : <CheckCircle2 size={15} />}
            {inactive ? "不可发送" : effective}
          </span></td>
        </tr>)}
      </tbody>
    </table>
    {!!explicit.length && <p className="hint">需在消息中点名的技能　{explicit.map(s => "$" + s.slug).join("、")}</p>}
    <details className="check-tools">
      <summary>逐项核对工具和材料</summary>
      <dl>
        <dt>已配置工具</dt><dd>{toolLabels(member, data).join("、") || "无"}</dd>
        <dt>{scope}</dt><dd>{toolLabels(grant, data).join("、") || "无"}</dd>
        <dt>本轮工具</dt><dd>{tools(active.tools, data) || "无额外工具"}</dd>
        <dt>工作环境</dt><dd>{active.native_tools ? "可读写文件和使用终端。受控 Python 复算另查专用沙箱。" :
          modes[active.terminal]}</dd>
        <dt>获准材料</dt><dd>{files.length ? files.map(f => <button type="button" key={f.id}
          className="link small" onClick={() => desk.preview(f.id)}>
          {active.library.includes(f.id) ? "资料集" : "附件"} · {f.name} · {f.sha256.slice(0, 8)}
        </button>) : "无"}</dd>
      </dl>
    </details>
  </>
}

function LastReceipt({ last, data, mode }: { last: Actual; data: Workbench; mode: Context["mode"] }) {
  const href = workHref({ ...last, kind: mode })
  return <details className="check-tools">
    <summary>最近一次发送回执 · {showTime(last.sent_at, true)}</summary>
    <dl>
      <dt>实际模型</dt><dd>{names[last.runtime]} · {last.actual_model || "未确认"} {last.effort}</dd>
      <dt>工作环境</dt><dd>{last.native_tools ? "常规终端与工作区" : modes[last.terminal]} · {access(last.directory)}</dd>
      <dt>技能版本</dt><dd>{skills({ ...emptyPlan, skills: last.skills }, data)}</dd>
      <dt>启用的工具</dt><dd>{tools(last.tools, data) || "无额外工具"}</dd>
      {!!last.servers.length && <><dt>MCP 服务</dt><dd>{toolLabels({ ...emptyPlan, tools: last.servers }, data).join("、")}</dd></>}
      <dt>材料</dt><dd>附件 {last.materials} 份 · 资料集 {last.library} 份</dd>
    </dl>
    <a href={href} data-entry={last.id}>打开这轮工作</a>
  </details>
}

function CheckActions({ member, desk, report, manage, locked = false }: {
  member: Member
  desk: Desk
  report: Report
  manage?: () => void
  locked?: boolean
}) {
  const action = useAction()
  const { effective } = report
  const check = desk.data.runtimes[effective.runtime]
  const runtime = effective.issues.python ? "codex" : effective.runtime
  return <>
    <div className="line check-actions">
      <button className="link" type="button" disabled={locked}
        onClick={() => desk.edit({ member, section: "capabilities" })}>
        <Settings2 size={15} /> 调整成员能力
      </button>
      {manage && <button type="button" className="link" disabled={locked} onClick={manage}>{report.kind === "group" ? "调整群聊授权" : "调整课题授权"}</button>}
      {(effective.issues.model || effective.issues.terminal || effective.issues.python) && !effective.checking ? <Reconnect desk={desk} name={runtime} /> : null}
      <button type="button" className="quiet" disabled={action.busy || effective.checking || locked}
        onClick={() => action.run(async () => {
          const targets: Runtime[] = [effective.runtime]
          if (effective.runtime !== "codex" && effective.python) targets.push("codex")
          for (const target of targets) await api("/runtimes/" + target + "/check", "POST")
        })}>
        {action.busy || effective.checking ? <Busy /> : <RefreshCw size={14} />}
        重新自检
      </button>
      {check.checked_at && <span className="hint">{names[effective.runtime]} · {showTime(check.checked_at)}</span>}
    </div>
    <ErrorNote message={action.error} />
  </>
}

function CheckError({ retry, message }: { retry: () => void; message: string }) {
  return <ErrorNote message={message}>
    <button type="button" className="link" onClick={retry}>重新核对</button>
  </ErrorNote>
}

export function MemberCapabilities({ member, desk, manage }: {
  member: Member
  desk: Desk
  manage: (id: string) => void
}) {
  const [{ location, kind }, setScope] = useState<{ location: string; kind: Context["mode"] }>(
    () => history.state?.member?.check || { location: "", kind: "assign_task" }
  )
  function select(location: string, kind: Context["mode"]) {
    const check = { location, kind }
    setScope(check)
    history.replaceState({ ...history.state, member: { ...history.state?.member, check } }, "")
  }
  const rooms = desk.data.rooms.filter(r => r.member_ids.includes(member.id))
  const chats = desk.data.chats.filter(c => c.member_id === member.id)
  const room = rooms.find(r => r.id === location)
  const chat = chats.find(c => c.id === location)
  const team = room?.kind === "project" && !!room.lead_id
  const peer = team && room?.lead_id !== member.id
  const mode = !room ? "chat" : room.kind === "group" ? "message" :
    (kind === "brief" && !team || kind === "review" && !peer) ? "assign_task" : kind
  const context = { room_id: room?.id, chat_id: chat?.id, mode, revision: room?.revision || chat?.revision } as const
  const result = useCheck(member, context)
  const report = result.data
  useMemberReturn(!!report)
  return <section className="capability-check">
    <div className="check-picker">
      <label>检查范围
        <select value={room?.id || chat?.id || ""} onChange={e => select(e.target.value, "assign_task")}>
          <option value="">新单聊</option>
          {rooms.length > 0 && <optgroup label="课题与群聊">
            {rooms.map(r => <option key={r.id} value={r.id}>{r.title}
              {r.stage !== "active" ? r.stage === "archived" ? "（已归档）" : "（已暂停）" : ""}
            </option>)}
          </optgroup>}
          {chats.length > 0 && <optgroup label="已有单聊">
            {chats.map(c => <option key={c.id} value={c.id}>{c.title || "新单聊"} · {showTime(c.updated_at)}</option>)}
          </optgroup>}
        </select>
      </label>
      {room?.kind === "project" && <label>工作方式
        <select value={mode} onChange={e => select(location, e.target.value as Context["mode"])}>
          <option value="assign_task">直接指派</option>
          {team && <option value="brief">{peer ? "参与负责人委托" : "负责人自主协作"}</option>}
          {peer && <option value="review">独立文件复核</option>}
          <option value="message">公开讨论</option>
        </select>
      </label>}
    </div>
    {result.isError ? <CheckError message={result.error.message} retry={result.refetch} /> :
      !report ? <Busy>正在核对权限…</Busy> : <>
        <CheckActions member={member} desk={desk} report={report}
          manage={room && room.stage !== "archived" ? () => manage(room.id) : undefined} />
        {chat && <a href={"#chat/" + chat.id}>在这段单聊中管理材料</a>}
        {mode === "review" && <p className="hint">按负责人送审时的条件核对。复核人只能读取交给自己的版本，不能复核本人提交的文件。</p>}
        {mode === "brief" && peer && <p className="hint">按接到负责人分工后的条件核对。只有实际受邀才会收到任务。</p>}
        <Matrix member={member} report={report} desk={desk} />
        {report.last && <LastReceipt last={report.last} data={desk.data} mode={mode} />}
        <details className="check-tools">
          <summary>角色指令</summary>
          <p className="pre">{member.instructions || "未填写"}</p>
        </details>
      </>}
  </section>
}

export function AssignmentCheck({ desk, room, member, context, manage, locked }: {
  desk: Desk
  room: Room
  member: Member
  context: Context
  manage: () => void
  locked: boolean
}) {
  const [peer, choose] = useState("")
  const others = context.mode === "brief" && !context.prior_turn ?
    room.members.filter(m => !m.disabled && m.member_id !== member.id) : []
  const candidate = others.find(p => p.member_id === peer)
  const selected = desk.data.members.find(m => m.id === candidate?.member_id) || member
  const target = selected.id === member.id ? context : { ...context, engine: undefined, requested_skills: undefined }
  const result = useCheck(selected, target)
  const current = result.data
  const effective = current?.effective
  const issue = result.error?.message || (effective && Object.values(effective.issues)[0])
  return <details className="capability-check preflight">
    <summary>
      能力检查
      <span className={issue ? "warn-text" : "hint"}>
        {selected.name} · {issue || (!effective ? "正在核对…" : "模型可用" +
          (effective.python ? " · Python 已就绪" : "") +
          (effective.directory === "read" ? " · 目录只读" : ""))}
      </span>
    </summary>
    {!!others.length && <label>检查成员
      <select value={selected.id} onChange={e => choose(e.target.value)}>
        <option value={member.id}>{member.name} · 负责人</option>
        {others.map(p => <option value={p.member_id} key={p.member_id}>{p.name} · 潜在协作者</option>)}
      </select>
    </label>}
    {result.error ? <CheckError message={result.error.message} retry={result.refetch} /> :
      current && <>
        <CheckActions member={selected} desk={desk} report={current} manage={manage} locked={locked} />
        <Matrix member={selected} report={current} desk={desk} />
      </>}
  </details>
}
