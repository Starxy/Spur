import { useQuery } from "@tanstack/react-query"
import { useLayoutEffect, useRef, useState } from "react"
import { ChevronRight, FileText, NotebookText, Paperclip } from "lucide-react"
import { api, canRestoreFocus, labels, showTime, type Stage, type Status } from "./api"
import { Busy, ErrorNote } from "./shared"
import { excerpt } from "./excerpt"

type Source = {
  id: string
  title: string
  place: string
  at: string
  chat_id?: string | null
  room_id?: string | null
  root_id?: string | null
  stage?: Stage | null
  previous?: boolean
  author?: string
}
const states = {
  ...labels, decision: "等你决定", waiting: "等待协作", missing: "尚未提交", obstacle: "受阻",
  planned: "待委托", review: "待你确认",
}
type Work = Source & {
  kind: "message" | "chat" | "brief" | "assign_task" | "task"
  status: keyof typeof states
  blocker?: string
}
type Result = Source & { kind: "submit_result" | "submit_report" | "files"; files: string[] }
type Note = Source & {
  turn_id: string
  scope: "team" | "project" | "question"
  version: number
  retired: boolean
  changed: boolean
  status: Status
}
type RecordItem = Work | Result | Note
type Page<T> = { items: T[]; more: boolean }
type Overview = Page<Result> & { current: Work[]; help: Work[] }
export type RecordTab = "history" | "results" | "memory"
const scopes = { team: "团队约定", project: "课题记忆", question: "任务记忆" }
const kinds = {
  chat: "单聊", message: "讨论", brief: "团队委托", assign_task: "直接指派", task: "课题任务",
  submit_report: "正式报告", submit_result: "任务结果", files: "单聊文件",
}
const empty = {
  history: "还没有工作记录。",
  results: "还没有提交的报告、任务结果或单聊文件。",
  memory: "还没有随委托发给这位成员的记忆。",
}

export function useMemberOverview(id: string, busy: boolean) {
  return useQuery({
    queryKey: ["member", id, "overview"],
    queryFn: () => api<Overview>("/members/" + id + "/activity"),
    refetchInterval: busy ? 1600 : 6000,
  })
}

export function useMemberReturn(ready: boolean) {
  useLayoutEffect(() => {
    const entry = history.state?.member?.entry
    if (!entry || !ready) return
    const frame = requestAnimationFrame(() => {
      history.replaceState({ ...history.state, member: { ...history.state?.member, entry: undefined } }, "")
      if (!canRestoreFocus()) return
      const link = document.querySelector<HTMLElement>(".member-home [data-entry='" + CSS.escape(entry) + "']")
      link?.focus({ preventScroll: true })
      link?.scrollIntoView({ block: "nearest" })
    })
    return () => cancelAnimationFrame(frame)
  }, [ready])
}

function source(item: RecordItem) {
  if (item.chat_id) return "#chat/" + item.chat_id + "/turn/" + item.id
  const room = "#room/" + item.room_id
  if ("scope" in item) return room + "/tasks/" + item.root_id + "/" + item.root_id
  if (item.kind === "task") return room + "/plan/" + item.id
  if (item.kind === "message") return room + "/post/" + item.id
  return room + "/tasks/" + item.root_id + "/" + item.id
}

function RecordLink({ item, name }: { item: RecordItem; name: string }) {
  const note = "scope" in item && item
  const files = "files" in item && item.files
  const kind = "scope" in item ? scopes[item.scope] + " · 第 " + item.version + " 版" : kinds[item.kind]
  const state = "scope" in item
    ? item.retired ? "已停用" : item.changed ? "后续已修订" : item.status === "unknown" ? labels.unknown : ""
    : "status" in item ? item.status === "done" && ["brief", "assign_task"].includes(item.kind)
      ? "本轮结束" : states[item.status] : ""
  const title = "blocker" in item && item.blocker ? item.blocker : item.title
  const place = item.place || "新单聊"
  const meta = [
    kind, item.previous && "原分工", item.stage === "archived" ? "已归档" : item.stage === "paused" && "已暂停",
    item.author && name !== item.author && "署名 " + item.author,
    "blocker" in item && item.blocker && item.title, place,
  ].filter(Boolean)
  return <a href={source(item)} className="person-record" data-entry={note ? note.turn_id + note.id : item.id}>
    {(note || files) && (note ? <NotebookText size={17} /> : <FileText size={17} />)}
    <span className="grow">
      <span className="record-title">{excerpt(title)}</span>
      {files && files.length > 0 && <span className="record-files"><Paperclip size={13} />{files.join("、")}</span>}
      <span className="record-meta">{meta.join(" · ")}<time dateTime={item.at}>{showTime(item.at)}</time></span>
    </span>
    {state && <span className="record-state">{state}</span>}
    <ChevronRight size={15} />
  </a>
}

export function WorkSection({ name, items, help = false }: { name: string; items: Work[]; help?: boolean }) {
  const [all, showAll] = useState(false)
  const first = 4
  return <section className={help ? "member-help" : ""}>
    <h3>{help ? "需要协助" : "当前工作"}{!!items.length && <span>{items.length}</span>}</h3>
    {items.length ? (all ? items : items.slice(0, first)).map(w => <RecordLink key={w.id} item={w} name={name} />)
      : <p className="member-empty">{help ? "暂无需要处理的事项。" : "暂无进行中的工作。"}</p>}
    {items.length > first && <button className="link" aria-expanded={all}
      onClick={() => showAll(!all)}>{all ? "收起" : "再看 " + (items.length - first) + " 项"}</button>}
  </section>
}

export function RecentResults({ overview, name, more }: { overview: Overview; name: string; more: () => void }) {
  return <section>
    <div className="line">
      <h3 className="grow">最近成果</h3>
      {overview.more && <button className="link" onClick={more}>全部成果 <ChevronRight size={14} /></button>}
    </div>
    {overview.items.length ? overview.items.map(item => <RecordLink key={item.id} item={item} name={name} />)
      : <p className="member-empty">{empty.results}</p>}
  </section>
}

export function MemberRecords({ id, name, tab, page, turnPage, busy }: {
  id: string
  name: string
  tab: RecordTab
  page: number
  turnPage: (page: number) => void
  busy: boolean
}) {
  const list = useQuery({
    queryKey: ["member", id, tab, page],
    queryFn: () => api<Page<RecordItem>>("/members/" + id + "/activity?view=" + tab + "&page=" + page),
    refetchInterval: page === 1 ? (busy ? 1800 : 6000) : false,
  })
  useMemberReturn(!!list.data)
  const start = useRef<HTMLElement>(null)
  const paging = useRef(false)
  useLayoutEffect(() => {
    if (!paging.current || !list.data) return
    paging.current = false
    if (canRestoreFocus()) {
      start.current?.focus({ preventScroll: true })
      start.current?.scrollIntoView({ block: "start" })
    }
  }, [page, list.data])
  function move(delta: number) {
    paging.current = true
    turnPage(page + delta)
  }
  return <section ref={start} tabIndex={-1} aria-label={tab === "history" ? "消息与委托" : tab === "results" ? "提交记录" : "使用过的记忆"}>
    {tab === "memory" && <p className="member-empty">按发送记录展示当时选用的版本。查看原委托可以核对出处和后续修订。</p>}
    {list.isPending && <Busy>读取记录…</Busy>}
    {list.isError && <ErrorNote message={list.error.message}>
      <button className="link" onClick={() => list.refetch()}>重新加载</button>
    </ErrorNote>}
    {list.data?.items.map(item => <RecordLink key={"scope" in item ? item.turn_id + item.id : item.id} item={item} name={name} />)}
    {!list.data?.items.length && list.data && <p className="member-empty">{empty[tab]}</p>}
    {(page > 1 || list.data?.more) && <div className="line record-pages">
      <button className="secondary small" disabled={page <= 1 || list.isPending} onClick={() => move(-1)}>上一页</button>
      <span className="hint">第 {page} 页</span>
      <button className="secondary small" disabled={!list.data?.more} onClick={() => move(1)}>下一页</button>
    </div>}
  </section>
}
