import { useEffect, useRef, useState } from "react"
import {
  Activity,
  Blocks,
  Cable,
  ChevronDown,
  Home,
  Settings,
  FileStack,
  Folders,
  MessageCircle,
  MessagesSquare,
  PanelLeftClose,
  PanelLeftOpen,
  Plus,
  SquarePen,
  UsersRound,
} from "lucide-react"
import { Avatar } from "./Avatar"
import { desktop } from "./desktop"
import {
  active,
  memberWorking,
  navigate,
  problem,
  showTime,
  type Member,
  type RoomSummary,
  type Route,
  type Summary,
  type Workbench,
} from "./api"
import { Busy, Icon, SearchBox, type Desk } from "./shared"
import "./navigation.css"

const filters = { all: "全部", chat: "单聊", group: "群聊", project: "课题", attention: "待办" }
type Filter = keyof typeof filters
type Item =
  | { kind: "chat"; chat: Summary; member: Member; attention: boolean; time: string }
  | { kind: "group" | "project"; room: RoomSummary; attention: boolean; time: string }

function conversations(data: Workbench) {
  const people = new Map(data.members.map((m) => [m.id, m]))
  const list: Item[] = []
  for (const room of data.rooms) {
    if (room.stage === "archived") continue
    list.push({
      kind: room.kind, room, time: room.latest,
      attention: !!(room.decisions || room.issues),
    })
  }
  for (const chat of data.chats) {
    const member = people.get(chat.member_id)
    if (member) list.push({ kind: "chat", member, chat, time: chat.updated_at, attention: problem(chat.status) })
  }
  return list.sort((a, b) => b.time.localeCompare(a.time))
}

export function destination(item: Item) {
  if (item.kind === "chat") return "chat/" + item.chat.id
  return "room/" + item.room.id
}

export function latestConversation(data: Workbench) {
  const item = conversations(data)[0]
  return item && destination(item)
}

export function Mark() {
  return (
    <svg width="23" height="25" viewBox="0 0 25 29" aria-hidden>
      <path d="M4 25V16M12.5 25V10M21 25V4" stroke="currentColor" strokeWidth="5.5" strokeLinecap="round" />
    </svg>
  )
}

function find(item: Item, query: string, members: Member[]) {
  if (!query) return true
  const fields = item.kind === "chat"
    ? [item.member.name, item.member.role, item.chat.title, item.chat.preview]
    : [item.room.title, item.room.goal, item.room.preview,
        ...members.filter((m) => item.room.member_ids.includes(m.id)).map((m) => m.name)]
  return fields.join(" ").toLowerCase().includes(query)
}

function hasTodo(item: Item) {
  return item.attention || (item.kind === "project" && item.room.stage === "active" &&
    item.room.resolved_count < item.room.question_count)
}

export function matchingConversations(data: Workbench, query: string) {
  return conversations(data).filter(item => find(item, query, data.members))
}

function when(value: string) {
  const date = new Date(value)
  if (date.toDateString() === new Date().toDateString()) return showTime(value)
  return date.getMonth() + 1 + "/" + date.getDate()
}

export function roomState(r: RoomSummary) {
  if (r.stage === "paused") return "已暂停"
  if (r.decisions) return "等你决定"
  if (r.issues > r.review_needed) return "待处理"
  if (r.review_needed) return "待核对"
  if (r.active) return "进行中"
  return r.pending ? "待交回" : ""
}

function ConversationRow({ item, route, close }: { item: Item; route: Route; close: () => void }) {
  const direct = item.kind === "chat"
  const selected = direct
    ? route.page === "chat" && route.id === item.chat.id
    : route.page === "room" && route.id === item.room.id
  const title = direct ? item.member.name : item.room.title
  const working = direct ? active(item.chat.status) : !!item.room.active
  const status = direct
    ? item.attention ? "待处理" : working ? "进行中" : item.member.disabled ? "已停用" : ""
    : roomState(item.room)
  const description = direct
    ? item.chat.title || "新单聊"
    : filters[item.kind] + " · " + item.room.member_ids.length + " 位成员"
  const preview = (direct ? item.chat.preview : item.room.preview)?.replaceAll("**", "").replace(/\s+/g, " ").trim()
  return (
    <button type="button" className="conversation-row" title={title + " · " + description}
      aria-current={selected ? "page" : undefined}
      onClick={() => { close(); location.hash = destination(item) }}>
      {direct
        ? <Avatar color={item.member.color} size={32} working={working} />
        : <span className={"channel-avatar " + item.kind}>{item.kind === "project" ? <Folders /> : <MessagesSquare />}</span>}
      <span className="conversation-copy">
        <span className="conversation-line">
          <strong className="ellipsis">{title}</strong>
          {status ? (
            <span className={item.attention ? "warn-text" : working ? "success" : ""}>{status}</span>
          ) : direct || preview ? <time dateTime={item.time} title={showTime(item.time, true)}>{when(item.time)}</time> : null}
        </span>
        {direct && item.chat.title && preview && preview !== item.chat.title && <span className="ellipsis conversation-topic">{item.chat.title}</span>}
        {(direct || preview) && <span className="ellipsis conversation-preview">{preview || description}</span>}
      </span>
    </button>
  )
}

const mainPages = [
  ["home", "工作台", "工作台", Home],
  ["rooms", "课题与群聊", "课题", Folders],
  ["members", "我的成员", "成员", UsersRound],
  ["materials", "材料库", "材料库", FileStack],
] as const
const tools = [
  ["resources", "技能与工具", "技能", Blocks],
  ["work", "后台工作", "工作", Activity],
] as const

export const pages = [...mainPages, ...tools]

export function Navigation({ desk, route, collapsed = false, toggle, close = () => {} }: {
  desk: Desk
  route: Route
  collapsed?: boolean
  toggle?: () => void
  close?: () => void
}) {
  const { members, runtimes } = desk.data
  const [options, showOptions] = useState(false)
  const settings = useRef<HTMLDivElement>(null)
  const trigger = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    if (!options) return
    const dismiss = (e: PointerEvent) => {
      if (!settings.current?.contains(e.target as Node)) showOptions(false)
    }
    window.addEventListener("pointerdown", dismiss)
    return () => window.removeEventListener("pointerdown", dismiss)
  }, [options])
  const [search, setSearch] = useState("")
  const [filter, setFilter] = useState<Filter>("all")
  const list = useRef<HTMLDivElement>(null)
  const field = useRef<HTMLDivElement>(null)
  const available = Object.values(runtimes).filter((r) => r.models.length).length
  const loading = Object.values(runtimes).some((r) => r.checking)
  const needsLogin = members.some(m => !m.disabled && runtimes[m.runtime].state === "login")
  const rows = conversations(desk.data)
  const working = rows.filter((r) => r.attention ||
    (r.kind === "chat" ? active(r.chat.status) : r.room.active || r.room.pending)).length
  const attention = desk.data.rooms.filter(r => r.kind === "project" && r.stage === "active")
    .reduce((total, r) => total + r.decisions + r.issues, 0)
  const query = search.trim().toLowerCase()
  const results = rows.filter((item) =>
    (filter === "all" || filter === item.kind || filter === "attention" && hasTodo(item))
    && find(item, query, members)
  )
  const contacts = members.filter((m) => !m.disabled && (m.name + " " + m.role).toLowerCase().includes(query))
  const showContacts = filter === "all" && !!contacts.length && (!!query || !rows.length)
  const onMessages = route.page === "chat" || route.page === "room"
  useEffect(() => {
    if (list.current) list.current.scrollTop = 0
  }, [search, filter])
  useEffect(() => {
    if (!collapsed) list.current?.querySelector("[aria-current]")?.scrollIntoView({ block: "nearest" })
  }, [route.page, route.id, collapsed])
  function choose(fn: () => void) {
    // Restore focus to the persistent control before unmounting the menu item.
    if (options) trigger.current?.focus({ preventScroll: true })
    showOptions(false)
    close()
    fn()
  }
  function messages() {
    if (collapsed) toggle?.()
    setSearch("")
    setFilter("all")
    const last = rows[0]
    if (!onMessages && last) choose(() => { location.hash = destination(last) })
    else if (!last) navigate("members")
    else requestAnimationFrame(() => field.current?.querySelector("input")?.focus())
  }
  const pageButton = ([page, label, short, Glyph]: typeof pages[number]) => (
    <button key={page} title={label} aria-label={label}
      aria-current={route.page === page || (page === "members" && route.page === "person") ? "page" : undefined}
      onClick={() => choose(() => navigate(page))}>
      <Glyph />
      <span>{collapsed ? short : label}</span>
      {page === "home" && !!attention && <b className="rail-alert" title={attention + " 项需要处理"} aria-hidden />}
      {page === "work" && !!working && <span className="hint">{working} 个会话</span>}
    </button>
  )
  const connections = (
    <button title="运行连接" aria-label="运行连接" onClick={() => choose(desk.connections)}>
      {loading ? <Busy /> : <Cable />}
      <span>运行连接</span>
      <span className="hint">{loading ? "检查中" : available + " / 2 可用"}</span>
    </button>
  )
  return (
    <nav className={collapsed ? "navigation" : "navigation expanded"} aria-label="工作台导航">
      {!collapsed && (
        <div className="inbox-heading">
          {desktop || !toggle
            ? <strong className="workspace-name grow">导航</strong>
            : <div className="brand grow"><Mark />Spur</div>}
          {toggle && <Icon label="收起侧栏" onClick={toggle}><PanelLeftClose size={17} /></Icon>}
        </div>
      )}
      <div className="rail">
        {collapsed && <div className="rail-mark" title="Spur V2"><Mark /></div>}
        {mainPages.map(pageButton)}
        {collapsed && <>
          <button title="消息" aria-label="消息" aria-current={onMessages ? "page" : undefined} onClick={messages}>
            <MessageCircle />
          </button>
          <div className="spacer" />
          {tools.map(pageButton)}
          {connections}
          <Icon label="展开侧栏" onClick={toggle}><PanelLeftOpen /></Icon>
        </>}
      </div>
      {!collapsed && (
        <div className="inbox">
          <div className="inbox-search" ref={field}
            onKeyDown={(e) => {
              if (e.nativeEvent.isComposing) return
              if (e.key === "Escape" && search) {
                e.preventDefault()
                setSearch("")
              }
              if (e.key === "ArrowDown") {
                e.preventDefault()
                list.current?.querySelector("button")?.focus()
              }
            }}>
            <SearchBox value={search} set={setSearch} hint="搜索会话或成员" />
          </div>
          <div className="inbox-filters">
            <button className="open-recent" aria-label="消息" onClick={messages}>最近会话</button>
            <label className="conversation-filter">
              <select aria-label="会话类型" value={filter} onChange={e => setFilter(e.target.value as Filter)}>
                {(Object.keys(filters) as Filter[]).map(key => (
                  <option key={key} value={key}>{filters[key]}</option>
                ))}
              </select>
              <ChevronDown size={13} />
            </label>
            <Icon label="新建单聊" onClick={() => choose(desk.start)}><SquarePen size={16} /></Icon>
          </div>
          <div className="inbox-list" ref={list}
            onKeyDown={(e) => {
              if (!(e.target instanceof HTMLButtonElement) || !["ArrowDown", "ArrowUp"].includes(e.key)) return
              e.preventDefault()
              const buttons = Array.from(e.currentTarget.querySelectorAll("button"))
              const next = buttons.indexOf(e.target) + (e.key === "ArrowDown" ? 1 : -1)
              if (next < 0) field.current?.querySelector("input")?.focus()
              else buttons[next]?.focus()
            }}>
            {results.map((item) => (
              <ConversationRow item={item} key={item.kind === "chat" ? item.chat.id : item.room.id} route={route} close={close} />
            ))}
            {!results.length && (
              <div className="inbox-empty" role="status">
                <p>{query ? "没有匹配的会话" : filter === "attention" ? "暂时没有待办" : "还没有" + (filter === "all" ? "会话" : filters[filter])}</p>
                {query || filter !== "all" ? (
                  <button className="link" onClick={() => { setSearch(""); setFilter("all") }}>查看全部消息</button>
                ) : <button className="link" onClick={() => choose(desk.start)}>{contacts.length ? "选择一位成员" : "创建首位成员"}</button>}
              </div>
            )}
            {showContacts && (
              <>
                <div className="contact-label">
                  <span className="grow">成员</span>
                  <Icon label="创建成员" onClick={() => choose(() => desk.edit({}))}><Plus size={16} /></Icon>
                </div>
                {contacts.map((m) => (
                  <button key={m.id} className="contact" aria-current={route.page === "person" && route.id === m.id ? "page" : undefined}
                    onClick={() => choose(() => navigate("person", m.id))}>
                    <Avatar color={m.color} size={28} working={memberWorking(desk.data, m.id)} />
                    <span className="ellipsis">{m.name}</span>
                    <span className="ellipsis">{m.role}</span>
                  </button>
                ))}
              </>
            )}
          </div>
          <div className="nav-tools" ref={settings}
            onBlur={e => { if (!e.currentTarget.contains(e.relatedTarget)) showOptions(false) }}
            onKeyDown={e => {
              if (options && e.key === "Escape") {
                e.preventDefault()
                e.stopPropagation()
                showOptions(false)
                trigger.current?.focus()
              }
            }}>
            <button className="inbox-footer" aria-label="工具与设置" ref={trigger} aria-expanded={options}
              onClick={() => showOptions(!options)}>
              <Settings size={18} />工具与设置
              {needsLogin ? <span className="warn-text">需登录</span>
                : !loading && available === 0 && <span className="warn-text">未连接</span>}
              <ChevronDown size={15} />
            </button>
            {options && <div className="tool-list">
              {tools.map(pageButton)}
              {connections}
            </div>}
          </div>
        </div>
      )}
    </nav>
  )
}
