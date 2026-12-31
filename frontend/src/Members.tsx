import { useState } from "react"
import { ArrowRight, ChevronRight, MessageSquare, Plus, UserPlus } from "lucide-react"
import { Avatar } from "./Avatar"
import { Reconnect } from "./Connections"
import { MemoryButton } from "./Memory"
import { Research } from "./Research"
import { RoomList } from "./RoomList"
import {
  active,
  goChat,
  memberWorking,
  names,
  modelLabel,
  navigate,
  showTime,
  unavailable,
  type Summary,
} from "./api"
import { Icon, SearchBox, Start, StatusLabel, type Desk } from "./shared"

function Welcome({ desk }: { desk: Desk }) {
  const { edit } = desk
  const templates = desk.data.role_templates
  const setup = desk.data.setup_required
  return (
    <div className="welcome">
      <div className="welcome-lead">
        <div>
          <h1>组建你的科研团队</h1>
          {setup ? <p>连接 Codex 或 Antigravity，<br />自动为团队成员配好模型。</p> : <p>
            为第一位 AI 成员设定职责和模型，
            <br className="desktop-break" />
            就能直接单聊、一起核对材料。
          </p>}
          {setup ? <button className="primary" onClick={desk.connections}>连接 AI 服务</button>
          : <button className="primary" onClick={() => edit({})}>
            <UserPlus size={17} />
            创建成员
          </button>}
        </div>
        <Research />
      </div>
      <h3>从角色模板开始</h3>
      <div className="templates">
        {templates.map((t) => (
          <button key={t.name} onClick={() => edit({ template: t })}>
            <Avatar color={t.color} size={44} />
            <span className="grow">
              <span className="human">
                <strong>{t.name}</strong>
                <span>{t.role}</span>
              </span>
              <span className="hint">
                {t.instructions.split("。")[0]}
              </span>
            </span>
            <ArrowRight size={17} />
          </button>
        ))}
      </div>
    </div>
  )
}

export function Chats({ chats, desk }: { chats: Summary[]; desk: Desk }) {
  return (
    <div className="list">
      {chats.map((c) => {
        const person = desk.data.members.find((m) => m.id === c.member_id)!
        return (
          <button key={c.id} className="list-row" onClick={() => goChat(c.id)}>
            <Avatar color={person.color} working={active(c.status)} size={36} />
            <span className="grow">
              <strong className="ellipsis">{c.title || "新单聊"}</strong>
              <span className="hint line">
                {person.name}
                <span>{showTime(c.updated_at)}</span>
              </span>
            </span>
            <StatusLabel value={c.status} />
            <ChevronRight size={16} />
          </button>
        )
      })}
    </div>
  )
}

export function Work({ desk }: { desk: Desk }) {
  const [keyword, setKeyword] = useState("")
  const { data } = desk
  const all = data.chats.filter((c) => {
    const name = data.members.find((m) => m.id === c.member_id)?.name
    return (c.title + " " + name).toLowerCase().includes(keyword.trim().toLowerCase())
  })
  const teams = data.rooms
    .filter(
      (r) =>
        r.stage !== "archived" &&
        (
          r.title +
          " " +
          r.goal +
          " " +
          data.members
            .filter((m) => r.member_ids.includes(m.id))
            .map((m) => m.name)
            .join(" ")
        )
          .toLowerCase()
          .includes(keyword.trim().toLowerCase())
    )
    .sort((a, b) => urgency(b) - urgency(a))
  function urgency(r: (typeof data.rooms)[number]) {
    if (r.stage !== "active") return 0
    if (r.decisions || r.issues) return 3
    return r.active ? 2 : r.pending ? 1 : 0
  }
  const needs = all.filter((c) => c.status === "unknown" || c.status === "blocked" || c.status === "failed")
  const ongoing = all.filter((c) => active(c.status))
  const history = all.filter((c) => !needs.includes(c) && !ongoing.includes(c))
  return (
    <div className="page-scroll">
      <div className="page">
        <div className="heading work-heading">
          <h1>后台工作</h1>
          {(data.chats.length > 0 || data.rooms.length > 0) && (
            <SearchBox value={keyword} set={setKeyword} hint="查找记录或成员" />
          )}
          <button className="primary" onClick={desk.start}>
            <Plus size={17} />
            新建单聊
          </button>
        </div>
        {!!teams.length && (
          <section>
            <h3>课题与群聊</h3>
            <RoomList desk={desk} rooms={teams} work />
          </section>
        )}
        {!all.length && !teams.length && (
          <p className="empty">{keyword ? "没有匹配的记录。" : "还没有工作记录。选择一位成员开始对话。"}</p>
        )}
        {needs.length > 0 && (
          <section>
            <h3>需要处理</h3>
            <Chats chats={needs} desk={desk} />
          </section>
        )}
        {ongoing.length > 0 && (
          <section>
            <h3>后台工作</h3>
            <Chats chats={ongoing} desk={desk} />
          </section>
        )}
        {history.length > 0 && (
          <section>
            <h3>其他单聊</h3>
            <Chats chats={history} desk={desk} />
          </section>
        )}
      </div>
    </div>
  )
}

export function Members({ desk }: { desk: Desk }) {
  const { data, edit } = desk
  const templates = data.role_templates
  const [disabled, setDisabled] = useState(false)
  const [keyword, setKeyword] = useState("")
  const members = data.members.filter(
    (m) => !!m.disabled === disabled && [m.name, m.role, m.bio].join(" ").toLowerCase().includes(keyword.trim().toLowerCase())
  )
  if (!data.members.length)
    return (
      <div className="page-scroll welcome-page">
        <Welcome desk={desk} />
      </div>
    )
  return (
    <div className="page-scroll">
      <div className="page">
        <div className="heading">
          <div>
            <h1>我的成员</h1>
            <MemoryButton label="团队约定" />
          </div>
          <button className="primary" onClick={() => edit({})}>
            <UserPlus size={17} />
            创建成员
          </button>
        </div>
        <div className="filter-bar">
          <div className="segments">
            <button aria-pressed={!disabled} onClick={() => setDisabled(false)}>
              已启用
            </button>
            <button aria-pressed={disabled} onClick={() => setDisabled(true)}>
              已停用
            </button>
          </div>
          <SearchBox hint="查找成员、职责或简介" value={keyword} set={setKeyword} />
        </div>
        {!members.length && (
          <p className="empty">
            {keyword ? "没有匹配的成员。" : disabled ? "没有已停用的成员。" : "可以在已停用列表中恢复成员。"}
          </p>
        )}
        <div className="list">
          {members.map((m) => {
            const chats = data.chats.filter((c) => c.member_id === m.id)
            const ready = !unavailable(m, data.runtimes[m.runtime], data.runtimes.codex)
            const login = !disabled && data.runtimes[m.runtime].state === "login"
            return (
              <div className="member-row" key={m.id}>
                <button className="list-row" onClick={() => navigate("person", m.id)}>
                  <Avatar color={m.color} size={42} working={memberWorking(data, m.id)} />
                  <span className="grow">
                    <strong className="ellipsis">{m.name}</strong>
                    <span className="ellipsis hint">{m.role}</span>
                  </span>
                  <span className="runtime-column">
                    <span>{names[m.runtime]}</span>
                    <span className="ellipsis hint">{ready || m.disabled ? modelLabel(m, data) : login ? "需要登录" : "检查连接"}</span>
                  </span>
                </button>
                {disabled ? (
                  <button className="secondary" onClick={() => navigate("person", m.id)}>
                    查看成员
                  </button>
                ) : chats.length ? (
                  <button className="secondary" onClick={() => goChat(chats[0].id)}>
                    <MessageSquare size={15} />
                    继续单聊
                  </button>
                ) : (
                  <Start member={m} className="secondary" />
                )}
                {login ? <Reconnect desk={desk} name={m.runtime} compact /> :
                <Icon label={"查看" + m.name + "的资料"} onClick={() => navigate("person", m.id)}>
                  <ChevronRight size={17} />
                </Icon>}
              </div>
            )
          })}
        </div>
        <div className="template-shortcuts">
          <span>从模板创建</span>
          {templates.map((t) => (
            <button key={t.name} onClick={() => edit({ template: t })}>
              <Avatar size={24} color={t.color} />
              {t.role}
            </button>
          ))}
        </div>
      </div>
    </div>
  )
}
