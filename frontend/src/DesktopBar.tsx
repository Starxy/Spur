import { useEffect, useId, useLayoutEffect, useRef, useState } from "react"
import {
  ArrowLeft, ArrowRight, BookOpenText, Cable, CornerDownLeft, Ellipsis, FileText, Folders,
  MessageCircle, MessagesSquare, Search, SquarePen, UserRound, UserRoundPlus, type LucideIcon,
} from "lucide-react"
import { navigate, skillTitle, type Skill } from "./api"
import { desktop } from "./desktop"
import { destination, Mark, matchingConversations, pages } from "./Navigation"
import { SkillView } from "./Resources"
import { Dialog, Icon, type Desk } from "./shared"
import "./desktop.css"

type Match = {
  glyph: LucideIcon
  title: string
  detail: string
  group: string
  open: () => void
}

function results(desk: Desk, query: string, preview: (s: Skill) => void) {
  const data = desk.data
  const matches: Match[] = []
  const contains = (text: string) => text.toLowerCase().includes(query)
  const conversations = matchingConversations(data, query)
  for (const item of query ? conversations : conversations.slice(0, 5)) {
    const open = () => { location.hash = destination(item) }
    if (item.kind === "chat") {
      matches.push({ glyph: MessageCircle, group: "单聊", title: item.member.name, detail: item.chat.title, open })
    } else {
      const group = item.kind === "group"
      matches.push({
        glyph: group ? MessagesSquare : Folders, group: group ? "群聊" : "课题",
        title: item.room.title, detail: item.room.goal, open,
      })
    }
  }
  const actions: Match[] = [
    { glyph: SquarePen, title: "新建单聊", detail: "Ctrl N", group: "操作", open: desk.start },
    { glyph: UserRoundPlus, title: "创建成员", detail: "", group: "操作", open: () => desk.edit({}) },
    ...pages.map(([page, title, , glyph]) => ({
      glyph, title, detail: "", group: "前往", open: () => navigate(page),
    })),
    { glyph: Cable, title: "运行连接", detail: "Ctrl ,", group: "前往", open: desk.connections },
  ]
  matches.push(...actions.filter(a => contains(a.title)))
  if (query) {
    for (const m of data.members) {
      if (contains(m.name + " " + m.role)) matches.push({
        glyph: UserRound, group: m.disabled ? "已停用" : "成员", title: m.name, detail: m.role,
        open: () => navigate("person", m.id),
      })
    }
    for (const f of data.materials) {
      if (contains(f.name)) matches.push({
        glyph: FileText, group: "材料", title: f.name, detail: f.sha256.slice(0, 10),
        open: () => desk.preview(f.id),
      })
    }
    for (const s of data.skills) {
      const label = skillTitle(s)
      const detail = "v" + s.version + (s.slug ? " · $" + s.slug : "")
      if (contains([label, detail, s.short_description].join(" "))) matches.push({
        glyph: BookOpenText, group: "技能", title: label, detail, open: () => preview(s),
      })
    }
  }
  return matches
}

function QuickFind({ desk, close, preview }: { desk: Desk; close: () => void; preview: (s: Skill) => void }) {
  const [text, edit] = useState("")
  const [index, select] = useState(0)
  const list = useId()
  const ref = useRef<HTMLDivElement>(null)
  const items = results(desk, text.trim().toLowerCase(), preview)
  const selected = Math.min(index, items.length - 1)
  useLayoutEffect(() => {
    ref.current?.querySelector("[aria-selected=true]")?.scrollIntoView({ block: "nearest" })
  }, [selected, text])
  function choose(item?: Match) {
    if (!item) return
    close()
    item.open()
  }
  return (
    <Dialog title="快速查找" close={close} className="quick-find">
      <div className="quick-entry">
        <Search size={19} />
        <input
          role="combobox" data-focus="" aria-label="查找会话、成员、材料或技能"
          placeholder="搜索会话、成员、材料或技能" value={text}
          aria-controls={list} aria-expanded="true" aria-autocomplete="list"
          aria-activedescendant={selected >= 0 ? list + selected : undefined}
          onChange={event => { edit(event.target.value); select(0) }}
          onKeyDown={event => {
            if (event.nativeEvent.isComposing || !items.length) return
            if (event.key === "Enter") {
              event.preventDefault()
              choose(items[selected])
            } else if (event.key === "ArrowUp" || event.key === "ArrowDown") {
              event.preventDefault()
              select((selected + (event.key === "ArrowUp" ? -1 : 1) + items.length) % items.length)
            }
          }}
        />
      </div>
      <div ref={ref} className="quick-results" role="listbox" aria-label="查找结果" id={list}>
        {items.map(({ glyph: Glyph, title, detail, group }, i) => (
          <button
            key={i} id={list + i} role="option" tabIndex={-1} aria-selected={selected === i}
            onPointerMove={() => select(i)}
            onMouseDown={e => e.preventDefault()} onClick={() => choose(items[i])}
          >
            <Glyph size={17} />
            <span className="quick-title ellipsis">{title}</span>
            {detail && <span className="quick-detail ellipsis">{detail}</span>}
            <span className="quick-type">{group}</span>
          </button>
        ))}
      </div>
      {!items.length && <p className="quick-empty" role="status">没有匹配的记录或操作</p>}
      <div className="quick-keys"><span>↑ ↓ 选择</span><span><CornerDownLeft size={13} /> 打开</span><span>Esc 返回</span></div>
    </Dialog>
  )
}

// The desktop Chromium engine exposes the standard same-origin Navigation API.
const entries = (window as Window & { navigation?: EventTarget & {
  canGoBack: boolean; canGoForward: boolean
} }).navigation

export function DesktopBar({ desk }: { desk?: Desk }) {
  const [find, setFind] = useState(false)
  const [skill, preview] = useState<Skill>()
  const [nav, setNav] = useState({ back: false, forward: false })
  useEffect(() => {
    function sync() {
      setNav({ back: !!entries?.canGoBack, forward: !!entries?.canGoForward })
    }
    sync()
    entries?.addEventListener("currententrychange", sync)
    return () => entries?.removeEventListener("currententrychange", sync)
  }, [])
  useEffect(() => {
    function keydown(e: KeyboardEvent) {
      if (e.isComposing || e.repeat || e.defaultPrevented || document.querySelector("dialog[open]")) return
      if (!desk || e.shiftKey) return
      if (e.altKey && !e.ctrlKey) {
        if (e.key === "ArrowLeft") { e.preventDefault(); history.back() }
        if (e.key === "ArrowRight") { e.preventDefault(); history.forward() }
      } else if (e.ctrlKey && !e.altKey) {
        const key = e.key.toLowerCase()
        if (key === "k") { e.preventDefault(); setFind(true) }
        if (key === "n") { e.preventDefault(); desk.start() }
        if (key === ",") { e.preventDefault(); desk.connections() }
      }
    }
    window.addEventListener("keydown", keydown)
    return () => window.removeEventListener("keydown", keydown)
  }, [desk])
  return (
    <>
      <div className="window-bar">
        <div className="window-brand"><Mark /><strong>Spur</strong></div>
        {desk && <>
        <Icon label="后退" title="后退 · Alt + ←" disabled={!nav.back} onClick={() => history.back()}>
          <ArrowLeft size={17} />
        </Icon>
        <Icon label="前进" title="前进 · Alt + →" disabled={!nav.forward} onClick={() => history.forward()}>
          <ArrowRight size={17} />
        </Icon>
        <button className="quick-open" aria-label="快速查找" aria-keyshortcuts="Control+k"
          title="快速查找 · Ctrl + K" disabled={!desk} onClick={() => setFind(true)}>
          <Search size={15} /><span>快速查找</span><kbd>Ctrl K</kbd>
        </button>
        </>}
        <Icon label="桌面菜单" className="window-menu" onClick={() => void desktop?.menu()}><Ellipsis size={18} /></Icon>
      </div>
      {desk && find && <QuickFind desk={desk} close={() => setFind(false)} preview={preview} />}
      {desk && skill && <SkillView desk={desk} skill={skill} close={() => preview(undefined)} />}
    </>
  )
}
