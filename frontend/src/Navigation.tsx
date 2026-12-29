import { useEffect, useRef, useState } from "react"
import {
  Activity,
  Blocks,
  Cable,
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
import { SearchBox } from "./Members"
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
import { Busy, Icon, type Desk } from "./shared"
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

function roomState(r: RoomSummary) {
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
    : item.room.question_count
      ? "已解决 " + item.room.resolved_count + " / " + item.room.question_count + " 个问题"
      : filters[item.kind] + " · " + item.room.member_ids.length + " 位成员"
  const preview = (direct ? item.chat.preview : item.room.preview)?.replaceAll("**", "").replace(/\s+/g, " ").trim()
  return (
    <button type="button" className="conversation-row" title={title + " · " + description}
      aria-current={selected ? "page" : undefined}
      onClick={() => { close(); location.hash = destination(item) }}>
      {direct
        ? <Avatar color={item.member.color} size={41} working={working} />
        : <span className={"channel-avatar " + item.kind}>{item.kind === "project" ? <Folders /> : <MessagesSquare />}</span>}
      <span className="conversation-copy">
        <span className="conversation-line">
          <strong className="ellipsis">{title}</strong>
          {!direct && preview && <span className="channel-kind">{filters[item.kind]}</span>}
          {status ? (
            <span className={item.attention ? "warn-text" : working ? "success" : ""}>{status}</span>
          ) : <time dateTime={item.time} title={showTime(item.time, true)}>{when(item.time)}</time>}
        </span>
        {direct && item.chat.title && preview && preview !== item.chat.title && <span className="ellipsis conversation-topic">{item.chat.title}</span>}
        <span className="ellipsis conversation-preview">{preview || description}</span>
      </span>
    </button>
  )
}

export const pages = [
  ["members", "我的成员", "成员", UsersRound],
  ["rooms", "课题与群聊", "课题", Folders],
  ["materials", "材料库", "材料库", FileStack],
  ["resources", "技能与工具", "技能", Blocks],
  ["work", "后台工作", "工作", Activity],
] as const

export function Navigation({ desk, route, collapsed = false, toggle, close = () => {} }: {
  desk: Desk
  route: Route
  collapsed?: boolean
  toggle?: () => void
  close?: () => void
}) {
  const { members, runtimes } = desk.data
  const [search, setSearch] = useState("")
  const [filter, setFilter] = useState<Filter>("all")
  const list = useRef<HTMLDivElement>(null)
  const field = useRef<HTMLDivElement>(null)
  const available = Object.values(runtimes).filter((r) => r.models.length).length
  const loading = Object.values(runtimes).some((r) => r.checking)
  const rows = conversations(desk.data)
  const working = rows.filter((r) => r.attention ||
    (r.kind === "chat" ? active(r.chat.status) : r.room.active || r.room.pending)).length
  const attention = rows.filter((r) => r.attention).length
  const query = search.trim().toLowerCase()
  const results = rows.filter((item) =>
    (filter === "all" || filter === item.kind || filter === "attention" && hasTodo(item))
    && find(item, query, members)
  )
  const contacts = members.filter((m) => !m.disabled && (m.name + " " + m.role).toLowerCase().includes(query))
  const showContacts = filter === "all" && !!contacts.length
  const onMessages = route.page === "chat" || route.page === "room"
  useEffect(() => {
    if (list.current) list.current.scrollTop = 0
  }, [search, filter])
  useEffect(() => {
    if (!collapsed) list.current?.querySelector("[aria-current]")?.scrollIntoView({ block: "nearest" })
  }, [route.page, route.id, collapsed])
  function choose(fn: () => void) {
    close()
    fn()
  }
  function messages() {
    if (collapsed) toggle?.()
    setSearch("")
    setFilter("all")
    const last = rows[0]
    if (!onMessages && last) location.hash = destination(last)
    else if (!last) navigate("members")
    else requestAnimationFrame(() => field.current?.querySelector("input")?.focus())
  }
  return (
    <nav className={collapsed ? "navigation" : "navigation expanded"} aria-label="工作台导航">
      {!collapsed && (
        <div className="inbox-heading">
          {desktop || !toggle
            ? <strong className="workspace-name grow">研究工作台</strong>
            : <div className="brand grow"><Mark />Spur</div>}
          <Icon label="新建单聊" onClick={() => choose(desk.start)}><SquarePen size={17} /></Icon>
          {toggle && <Icon label="收起侧栏" onClick={toggle}><PanelLeftClose size={17} /></Icon>}
        </div>
      )}
      <div className="rail">
        {collapsed && <div className="rail-mark" title="Spur V2"><Mark /></div>}
        <button title="消息" aria-label="消息" aria-current={onMessages ? "page" : undefined} onClick={messages}>
          <MessageCircle /><span>消息</span>
        </button>
        {pages.map(([page, label, short, Glyph]) => (
          <button key={page} title={label} aria-label={label}
            aria-current={route.page === page || (page === "members" && route.page === "person") ? "page" : undefined}
            onClick={() => choose(() => navigate(page))}>
            <Glyph />
            <span>{collapsed ? short : label}</span>
            {page === "work" && !!working && <b className="rail-number" aria-hidden>{working > 99 ? "99+" : working}</b>}
          </button>
        ))}
        {collapsed && <div className="spacer" />}
        {collapsed && <Icon label="展开侧栏" onClick={toggle}><PanelLeftOpen /></Icon>}
        {collapsed && <button title={"运行连接 · " + available + "/2 可用"} aria-label="运行连接" onClick={() => choose(desk.connections)}>
          {loading ? <Busy /> : <Cable />}
          <span>连接</span>
          {!loading && <i className={available === 2 ? "ok" : ""} />}
        </button>}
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
          <div className="inbox-filters" role="group" aria-label="会话类型">
            {(Object.keys(filters) as Filter[]).map((key) => (
              <button key={key} type="button" aria-pressed={filter === key} onClick={() => setFilter(key)}>
                {filters[key]}{key === "attention" && !!attention && <i aria-label={attention + " 个会话需要处理"} />}
              </button>
            ))}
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
          <button className="inbox-footer" aria-label="运行连接" onClick={() => choose(desk.connections)}>
            {loading ? <Busy /> : <Cable size={16} />}
            运行连接
            <span className={available === 2 ? "success" : ""}>{loading ? "检查中" : available + " / 2 可用"}</span>
          </button>
        </div>
      )}
    </nav>
  )
}
