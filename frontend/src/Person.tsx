import { useRef, useState } from "react"
import { ChevronRight, CheckCircle2, ClipboardList, Copy, MessageSquare, Pencil, Settings2, UserRoundCheck, UserRoundMinus } from "lucide-react"
import { Avatar } from "./Avatar"
import { applyChange, ChangeImpact, previewChange, type Change } from "./ChangeImpact"
import { Reconnect } from "./Connections"
import { MemberRecords, RecentResults, useMemberOverview, useMemberReturn, WorkSection, type RecordTab } from "./MemberActivity"
import { MemberProject, ProjectPicker, type MemberAction } from "./MemberProject"
import { Chats } from "./Members"
import { environmentTitle, skillLabels, toolLabels } from "./WorkFields"
import {
  active, emptyPlan, goChat, memberWorking, modes, modelLabel, names, navigate, settings, unavailable, useAction,
  type Member, type RoomSummary,
} from "./api"
import { Back, Busy, Confirm, ErrorNote, Start, type Desk } from "./shared"
import "./person.css"

const tabs = {
  overview: "概览", history: "工作记录", results: "研究成果", permissions: "能力与权限", memory: "记忆",
}
type Section = "overview" | "permissions" | RecordTab
type Location = { tab: Section; page: number }

function Memberships({ rooms, member }: { rooms: RoomSummary[]; member: Member }) {
  return <section>
    <h3>参与的课题与群聊</h3>
    {rooms.length ? rooms.map(r => <a key={r.id} className="member-room" href={"#room/" + r.id} data-entry={r.id}>
      <span className="grow">{r.title}<span className="hint">
        {r.kind === "group" ? "群聊" : r.lead_id === member.id ? "课题负责人" : "课题成员"}
        {r.stage !== "active" && (r.stage === "paused" ? " · 已暂停" : " · 已归档")}
      </span></span>
      <ChevronRight size={14} />
    </a>) : <p className="member-empty">暂未参与课题或群聊。</p>}
  </section>
}

export function Person({ m, desk }: { m: Member; desk: Desk }) {
  const [{ tab, page }, setLocation] = useState<Location>(() => history.state?.member || { tab: "overview", page: 1 })
  const strip = useRef<HTMLDivElement>(null)
  const [picking, pick] = useState(false)
  const [confirm, setConfirm] = useState<{ member: Member; change: Change }>()
  const [target, setTarget] = useState<MemberAction>()
  const action = useAction()
  const toggle = () => action.run(
    () => previewChange("/members/" + m.id, { ...settings(m), revision: m.revision, disabled: !m.disabled }),
    change => setConfirm({ member: m, change }),
  )
  const { data } = desk
  const chats = data.chats.filter(c => c.member_id === m.id)
  const rooms = data.rooms.filter(r => r.member_ids.includes(m.id))
  const working = memberWorking(data, m.id)
  const busy = working || rooms.some(r => r.active) || chats.some(c => active(c.status))
  const query = useMemberOverview(m.id, busy)
  const overview = query.data
  const skills = skillLabels(m, data)
  const tools = toolLabels(m, data)
  const [fullBio, expandBio] = useState(false)
  const longBio = m.bio && (m.bio.length > 100 || m.bio.split("\n").length > 3)
  const warning = unavailable(m, data.runtimes[m.runtime], data.runtimes.codex)
  const pending = overview?.current.some(w => w.status === "queued" && w.stage !== "paused")
  const help = !!overview?.help.length
  const status = m.disabled ? "已停用" : working ? "工作中" : help ? "需要协助" : pending ? "排队中" :
    warning ? "检查连接" : overview?.current.length ? "有待办" : "空闲"
  function changeTab(tab: Section, page = 1) {
    const next = { tab, page }
    history.replaceState({ ...history.state, member: next }, "")
    setLocation(next)
  }
  useMemberReturn(tab === "overview" && !!overview)
  return <div className="page-scroll" onClickCapture={event => {
    const link = event.target instanceof Element && event.target.closest<HTMLAnchorElement>("a[data-entry]")
    if (link) history.replaceState({ ...history.state, member: { tab, page, entry: link.dataset.entry } }, "")
  }}>
    <div className="page member-home">
      <div className="member-toolbar">
        <div className="line grow">
          <Back label="返回成员列表" onClick={() => navigate("members")} />
          <span>我的成员</span>
        </div>
        <button className="quiet" onClick={() => desk.edit({ member: m, section: "profile" })}>
          <Pencil size={15} /> 编辑资料
        </button>
        <button className="quiet" onClick={() => desk.edit({ member: m, section: "capabilities" })}>
          <Settings2 size={16} /> 能力配置
        </button>
      </div>
      <div className="heading person-heading">
        <Avatar size={64} color={m.color} />
        <div className="grow">
          <div className="line">
            <h1>{m.name}</h1>
            <span className={"status " + (working ? "active" : !m.disabled && (help || warning) ? "attention" : "")}>
              <i />{status}
            </span>
          </div>
          <p>{m.role}</p>
          <span className="member-model">{names[m.runtime]} · {modelLabel(m, data)}</span>
        </div>
        {!m.disabled && <div className="member-cta">
          {chats.length ? <button className="primary" onClick={() => goChat(chats[0].id)}>
            <MessageSquare size={16} /> 发消息
          </button> : <Start label="发消息" member={m} />}
          <button className="secondary" onClick={() => pick(true)}><ClipboardList size={16} /> 分派任务</button>
        </div>}
        {m.bio && <div className="member-bio">
          <p className={"pre" + (longBio && !fullBio ? " brief" : "")}>{m.bio}</p>
          {longBio && <button className="link small" aria-expanded={fullBio} onClick={() => expandBio(!fullBio)}>
            {fullBio ? "收起简介" : "展开简介"}
          </button>}
        </div>}
      </div>
      <div className="person-tabs" ref={strip} role="tablist" aria-label="成员主页" onKeyDown={e => {
        const keys = Object.keys(tabs) as Section[]
        const at = keys.indexOf(tab)
        const index = e.key === "ArrowRight" ? (at + 1) % keys.length : e.key === "ArrowLeft" ?
          (at + keys.length - 1) % keys.length : e.key === "Home" ? 0 : e.key === "End" ? keys.length - 1 : -1
        if (index < 0) return
        e.preventDefault()
        changeTab(keys[index])
        strip.current?.querySelectorAll("button")[index]?.focus()
      }}>
        {(Object.keys(tabs) as Section[]).map(id => <button key={id} id={"member-tab-" + id}
          role="tab" aria-selected={id === tab} tabIndex={id === tab ? 0 : -1} aria-controls="member-panel"
          onClick={() => changeTab(id)}>{tabs[id]}</button>)}
      </div>
      <div className="member-content" role="tabpanel" id="member-panel" aria-labelledby={"member-tab-" + tab}>
        {tab === "overview" ? <>
          {query.isError && <ErrorNote message={query.error.message}>
            <button className="link" onClick={() => query.refetch()}>重新加载</button>
          </ErrorNote>}
          <div className="member-overview">
            <div className="member-main">
              {query.isPending && <Busy>读取成员工作…</Busy>}
              {overview && <>
                {help && <WorkSection name={m.name} items={overview.help} help />}
                {!m.disabled && <WorkSection name={m.name} items={overview.current} />}
                <RecentResults name={m.name} overview={overview} more={() => changeTab("results")} />
              </>}
              <section>
                <div className="line">
                  <h3 className="grow">最近单聊</h3>
                  {!!chats.length && !m.disabled && <Start label="新建单聊" className="link" member={m} />}
                </div>
                {chats.length ? <>
                  <Chats chats={chats.slice(0, 3)} desk={desk} />
                  {chats.length > 3 && <button className="link" onClick={() => changeTab("history")}>全部单聊</button>}
                </> : <p className="member-empty">还没有单聊。</p>}
              </section>
            </div>
            <div className="member-side">
              <section>
                <h3>技能与工具</h3>
                {skills.length ? <ul>{skills.slice(0, 4).map(s => <li key={s}>{s}</li>)}
                  {skills.length > 4 && <li>另有 {skills.length - 4} 项技能</li>}
                </ul> : <p className="hint">暂未分配技能</p>}
                {!!tools.length && <p className="member-tools">{tools.slice(0, 4).join("、")}
                  {tools.length > 4 && "等 " + tools.length + " 项工具"}
                </p>}
                <button className="link" onClick={() => changeTab("permissions")}>
                  检查能力与权限 <ChevronRight size={14} />
                </button>
              </section>
              <Memberships rooms={rooms} member={m} />
            </div>
          </div>
        </> : tab === "permissions" ? (
          <section className="profile">
          <dl className="facts">
            <dt>模型服务</dt>
            <dd>
              {names[m.runtime]}　{modelLabel(m, data)}
            </dd>
            <dt>工作环境</dt>
            <dd>联网搜索、工作目录读写与终端执行</dd>
            {(m.environment === "python" || m.terminal !== "off") && <>
              <dt>复核沙箱</dt>
              <dd>{environmentTitle(m)}　{modes[m.terminal]}</dd>
            </>}
            <dt>技能</dt>
            <dd>{skillLabels(m, data).join("、") || "未分配"}</dd>
            <dt>MCP 服务</dt>
            <dd>{toolLabels({...m,tools:m.tools.filter(t=>t.startsWith("srv_"))},data).join("、") || "未分配"}</dd>
            <dt>其他授权</dt>
            <dd>{toolLabels({...m,tools:m.tools.filter(t=>!t.startsWith("srv_"))},data).join("、") || "无"}</dd>
            <dt>角色指令</dt>
            <dd className="pre">{m.instructions || "未填写"}</dd>
          </dl>
          {warning ? (
            <p className="warning note">
              {warning}
              <Reconnect desk={desk} name={m.runtime} />
            </p>
          ) : (
            <p className="line success">
              <CheckCircle2 size={15} />
              连接自检通过<span className="hint">每次发送前都会核对实际配置</span>
            </p>
          )}
          </section>
        ) : <>
          <MemberRecords id={m.id} name={m.name} tab={tab} page={page}
            turnPage={n => changeTab(tab, n)} busy={busy} />
          {tab === "history" && <section className="member-chats">
            <div className="line">
              <h3 className="grow">全部单聊</h3>
              {!m.disabled && <Start label="新建单聊" className="link" member={m} />}
            </div>
            {chats.length ? <Chats chats={chats} desk={desk} /> : <p className="member-empty">还没有单聊。</p>}
          </section>}
        </>}
      </div>
      <div className="profile-actions">
        <button
          className="quiet"
          onClick={() => desk.edit({ template: { ...settings(m), name: "", ...emptyPlan } })}
        >
          <Copy size={15} />
          复制成员
        </button>
        <button className="quiet" disabled={action.busy} onClick={toggle}>
          {m.disabled ? <UserRoundCheck size={16} /> : <UserRoundMinus size={16} />}
          {m.disabled ? "恢复成员" : "停用成员"}
        </button>
      </div>
      <ErrorNote message={action.error} />
      {picking && <ProjectPicker member={m} desk={desk} close={() => pick(false)}
        select={next => { pick(false); setTarget(next) }} />}
      {target && <MemberProject desk={desk} target={target} close={() => setTarget(undefined)} />}
      {confirm && (
        <Confirm
          close={() => setConfirm(undefined)}
          danger={!confirm.member.disabled}
          title={confirm.member.disabled ? "恢复这位成员？" : "停用这位成员？"}
          label={confirm.member.disabled ? "确认恢复" : "确认停用"}
          onConfirm={async () => { await applyChange(confirm.change) }}
        >
          {confirm.member.disabled
            ? "恢复后需要重新邀请加入群聊和课题，并重新授权材料。"
            : <>
              <p>停用后，{confirm.member.name} 会退出所有群聊和课题，单聊授权会收回。已有记录和署名会保留。</p>
              <ChangeImpact desk={desk} change={confirm.change} transfer={next => {
                setConfirm(undefined)
                setTarget(next)
              }} />
            </>}
        </Confirm>
      )}
    </div>
  </div>
}
