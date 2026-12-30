import { useEffect, useLayoutEffect, useRef, useState } from "react"
import { useQuery } from "@tanstack/react-query"
import {
  ArrowUpRight, ChevronDown, ChevronRight, Circle, CircleAlert, CircleHelp, FileCheck2,
  Folder, ListChecks, Plus, SlidersHorizontal,
} from "lucide-react"
import { Avatar } from "./Avatar"
import { roomState } from "./Navigation"
import { RoomEditor } from "./Rooms"
import { api, canRestoreFocus, client, navigate, showTime, type Color, type RoomSummary } from "./api"
import { Busy, ErrorNote, type Desk } from "./shared"
import "./home.css"

type Entry = { id: string; room_id: string; epoch: number; created_at: string }
type Submission = Entry & {
  kind: "submit_report" | "submit_result" | "request_decision"
  root_id: string; text: string; author: string; color: Color; incomplete?: boolean
}
type Inbox = {
  decisions: Submission[]
  review: Submission[]
  issues: (Entry & { kind: string; text: string | null; reason: keyof typeof problemText })[]
  questions: (Entry & { text: string; phase: string; owner: string | null; report_id: string | null })[]
  reports: Submission[]
  more: boolean
}

const problemText = {
  unknown: "尚未确认消息是否送达",
  blocked: "消息未能发出，请检查连接",
  failed: "成员执行失败，查看工作记录",
  missing: "成员已停止工作，尚未正式交回",
}

function excerpt(text: string) {
  // Keep raw tables, code and long record identifiers in the source document.
  const prose = text.split(/^\s*(?:\||```|~~~)/m, 1)[0]
  return prose.replace(/^\s*(?:#{1,6}|>|[-*]) +/gm, "").replace(/\*\*|__|`/g, "")
    .replace(/\[([^\]]+)\]\([^)]*(?:\)|$)/g, "$1")
    .replace(/\b[a-f0-9]{32}\b(?:\s*[、,，]\s*[a-f0-9]{32}\b)*/gi, "〔编号略〕")
    .replace(/见\s*〔编号略〕/g, "见原文").replace(/\s+/g, " ").trim() || "查看原文"
}

function reportLink(p: Submission) {
  return "#room/" + p.room_id + "/reports/" + p.id
}

function ProjectLink({ project }: { project: RoomSummary }) {
  const { title, stage, active, resolved_count, question_count, member_ids } = project
  const info = roomState(project)
  const attention = stage === "active" && (project.decisions || project.issues)
  return <a className="home-project" href={"#room/" + project.id}>
    <Folder size={18} />
    <span className="grow">
      <strong>{title}</strong>
      <span className="home-meta">
        {question_count ? <span>已解决 {resolved_count} / {question_count} 个问题</span> :
          <span>{member_ids.length ? member_ids.length + " 位成员" : "待安排成员"}</span>}
        {info && <span className={attention ? "warn-text" : active && stage === "active" ? "in-progress" : ""}>{info}</span>}
      </span>
    </span>
    <ChevronRight size={16} />
  </a>
}

const firstCount = 3
const recentCount = 5
const nextCount = 10
export function Home({ desk }: { desk: Desk }) {
  const projects = desk.data.rooms.filter(r => r.kind === "project" && r.stage !== "archived")
  const rooms = new Map(projects.map(r => [r.id, r]))
  const [saved] = useState<{ roomId: string; expanded: boolean; limit: number; scroll: number; link: string } | undefined>(
    () => history.state?.inbox
  )
  const [roomId, filter] = useState<string>(saved?.roomId ?? "")
  const [expanded, expand] = useState<boolean>(saved?.expanded ?? false)
  const [limit, setLimit] = useState<number>(saved?.limit ?? recentCount)
  const [creating, create] = useState(false)
  const scroller = useRef<HTMLDivElement>(null)
  const restored = useRef(false)
  const selection = rooms.has(roomId) ? roomId : ""
  const project = rooms.get(selection) || (projects.length === 1 ? projects[0] : undefined)
  useEffect(() => {
    if (roomId && !selection) {
      filter("")
      expand(false)
      setLimit(recentCount)
    }
  }, [roomId, selection])
  const busy = projects.some(r => r.stage === "active" && r.active && (!selection || selection === r.id))
  const inbox = useQuery({
    queryKey: ["inbox", selection, limit],
    queryFn: () => api<Inbox>("/inbox?limit=" + limit + (selection ? "&room=" + selection : "")),
    // Keep the shorter list available if loading older reports fails.
    initialData: () => client.getQueryData<Inbox>(["inbox", selection, limit - nextCount]),
    initialDataUpdatedAt: 0,
    refetchInterval: busy ? 1800 : 6000,
    enabled: !!projects.length,
  })
  const data = inbox.data
  const waitingForMore = data?.more && data.reports.length < limit
  useLayoutEffect(() => {
    if (!saved || restored.current || !data) return
    const frame = requestAnimationFrame(() => {
      restored.current = true
      const page = scroller.current
      if (!page || !canRestoreFocus()) return
      const target = Array.from(page.querySelectorAll("a")).find(a => a.className + a.hash === saved.link)
      page.scrollTop = saved.scroll
      if (target) {
        target.focus({ preventScroll: true })
        target.scrollIntoView({ block: "nearest" })
      } else page.focus({ preventScroll: true })
    })
    return () => cancelAnimationFrame(frame)
  }, [data, saved])

  function current(item: Entry) {
    const r = rooms.get(item.room_id)
    return r && r.epoch === item.epoch && (!selection || selection === r.id)
  }
  const label = (item: Entry) => rooms.get(item.room_id)?.title
  const actionable = (item: Entry) => current(item) && rooms.get(item.room_id)?.stage === "active"
  const todos = data ? [
    ...data.decisions.filter(actionable).map(p => ({
      item: p, icon: CircleHelp, status: "待决定", text: excerpt(p.text), who: p.author, href: reportLink(p),
    })),
    ...data.review.filter(actionable).map(p => ({
      item: p, icon: FileCheck2, status: "待核对", text: excerpt(p.text), who: p.author, href: reportLink(p),
    })),
    ...data.issues.filter(actionable).map(p => {
      const task = p.kind === "brief" || p.kind === "assign_task"
      return {
        item: p, icon: CircleAlert, status: "待处理", who: p.text ? problemText[p.reason] : "",
        text: p.text || problemText[p.reason],
        href: "#room/" + p.room_id + (task ? "/tasks/" : "/post/") + p.id,
      }
    }),
    ...data.questions.filter(actionable).map(q => ({
      item: q, icon: Circle, status: q.report_id ? "待判断" : q.owner ? "待委托" : "待分派",
      text: q.text, who: [project && q.phase, q.owner].filter(Boolean).join(" · "),
      href: "#room/" + q.room_id + "/question/" + q.id,
    })),
  ] : []
  const reports = data?.reports.filter(current) ?? []
  return <div className="page-scroll home-page" tabIndex={-1} ref={scroller}
    onClick={e => {
      const link = e.target instanceof Element && e.target.closest("a")
      if (link) history.replaceState({ ...history.state, inbox: {
        roomId: selection, expanded, limit, link: link.className + link.hash, scroll: e.currentTarget.scrollTop,
      } }, "")
    }}>
    <div className="home-sheet">
      <header className="home-heading">
        <h1>工作台</h1>
        {project && <a className="enter-project" href={"#room/" + project.id} aria-label={"进入课题 · " + project.title}>
          <span>{project.title}</span><ArrowUpRight size={16} />
        </a>}
        {projects.length > 1 && <label className={"project-picker" + (selection ? " filtered" : "")} title="筛选课题">
          <SlidersHorizontal size={15} />
          <select aria-label="筛选课题" value={selection} onChange={e => {
            restored.current = true
            filter(e.target.value)
            expand(false)
            setLimit(recentCount)
          }}>
            <option value="">全部课题</option>
            {projects.map(r => <option key={r.id} value={r.id}>{r.title}</option>)}
          </select>
          <ChevronDown size={15} />
        </label>}
        <button type="button" className="primary" aria-label="新建课题" onClick={() => create(true)}>
          <Plus size={17} /><span>新建课题</span>
        </button>
      </header>
      {!projects.length ? (
        <div className="empty-view home-empty">
          <Folder size={32} />
          <h2>从一个研究问题开始</h2>
          <p>建好课题后，就能在这里查看各组的待办和报告。</p>
          <button className="link" onClick={() => navigate("rooms")}>查看课题与示例<ArrowUpRight size={15} /></button>
        </div>
      ) : <div className="home-body">
        <div className="home-feed">
          {inbox.isError && !waitingForMore && <ErrorNote message={data ? "暂时无法更新，以下是上次的记录。" : "暂时无法读取待办和报告。"}>
            <button type="button" className="link" onClick={() => void inbox.refetch()}>重试</button>
          </ErrorNote>}
          {!data && !inbox.isError && <div className="home-loading"><Busy>正在读取课题进展…</Busy></div>}
          {data && <>
            <section aria-labelledby="todo-title">
              <div className="home-section-head">
                <h2 id="todo-title">我的待办 <span className="count">{todos.length}</span></h2>
                {todos.length > firstCount &&
                  <button type="button" className="link" aria-expanded={expanded} aria-controls="my-todos"
                    onClick={() => expand(!expanded)}>{expanded ? "收起" : "查看全部"}<ChevronDown size={15} /></button>}
              </div>
              <div id="my-todos">
                {(expanded ? todos : todos.slice(0, firstCount)).map(({ item, text, who, href, status, icon: Glyph }) => (
                  <a key={item.id} href={href} className="todo-row">
                    <Glyph size={19} className={Glyph === Circle ? "scheduled" : "priority"} />
                    <span className="grow">
                      <strong>{text}</strong>
                      {(!project || who) && <span className="home-meta">
                        {!project && <span>{label(item)}</span>}{who && <span>{who}</span>}
                      </span>}
                    </span>
                    <span className={Glyph === Circle ? "todo-status" : "todo-status warn-text"}>{status}</span>
                    <ChevronRight size={16} />
                  </a>
                ))}
                {!todos.length && <p className="home-clear"><ListChecks size={19} />
                  {project?.stage === "paused" ? "这个课题已暂停。" :
                    busy ? "团队正在工作，暂时没有需要你处理的事。" : "暂时没有需要你处理的事。"}</p>}
              </div>
            </section>
            <section aria-labelledby="report-title">
              <div className="home-section-head">
                <h2 id="report-title">最近报告</h2>
                {project && <a className="reports-link" href={"#room/" + project.id + "/reports"}>
                  报告与决定<ChevronRight size={15} /></a>}
              </div>
              {reports.map(p => (
                <a className="home-report" key={p.id} href={reportLink(p)}>
                  <Avatar color={p.color} size={36} />
                  <span className="grow">
                    <span className="report-byline">
                      <strong>{p.author}</strong>
                      <span>{p.kind === "submit_report" ? "正式报告" : "直接交回"}</span>
                      {p.incomplete && <span className="warn-text">待核对</span>}
                      <time dateTime={p.created_at}>{showTime(p.created_at)}</time>
                    </span>
                    <span className="report-snippet">{excerpt(p.text)}</span>
                    {!project && <span className="home-meta">{label(p)}</span>}
                  </span>
                </a>
              ))}
              {!reports.length && <p className="home-clear">收到正式报告或直接交回的结果后，会在这里显示。</p>}
              {waitingForMore && inbox.isError ? (
                <ErrorNote message="暂时无法读取更早的报告。">
                  <button className="link" onClick={() => void inbox.refetch()}>重试</button>
                </ErrorNote>
              ) : data.more && <button className="link earlier" disabled={waitingForMore} onClick={() => setLimit(limit + nextCount)}>
                {waitingForMore ? <Busy>正在加载…</Busy> : <>查看更早的报告<ChevronDown size={15} /></>}
              </button>}
            </section>
          </>}
        </div>
        {!project && <aside className="home-projects" aria-labelledby="projects-title">
          <div className="home-section-head">
            <h2 id="projects-title">我的课题</h2>
            <button className="quiet" onClick={() => navigate("rooms")}>管理<ChevronRight size={14} /></button>
          </div>
          {projects.map(r => <ProjectLink key={r.id} project={r} />)}
        </aside>}
      </div>}
    </div>
    {creating && <RoomEditor kind="project" desk={desk} close={() => create(false)} />}
  </div>
}
