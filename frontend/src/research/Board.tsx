import { useLayoutEffect, useRef, useState, type DragEvent } from "react"
import {
  Archive, ArrowLeft, ArrowUpRight, Calendar, Check, ChevronDown, ChevronRight, CircleCheck,
  CircleDashed, CircleDot, CirclePause, Columns3, FileChartColumn, Filter, List, ListTree,
  MessageCircle, Pencil, Plus, Search, UsersRound, X,
} from "lucide-react"
import { compact, when } from "../shared"
import { exampleStudy } from "../api.mts"
import { CoverageMeter } from "../Report"
import { Avatar } from "./Avatar"
import { makeCard, type Editor } from "./Editors"
import {
  agentFor, stages, stageNames, type Card, type Navigate, type Result, type Route, type Save,
  type Stage, type Study,
} from "./model.mts"

type Props = {
  study: Study; path: Route; navigate: Navigate; edit: (editor: Editor) => void
  save: Save; plan: () => void; ask: (card: Card) => void
}
const statusIcon = { todo: CircleDashed, doing: CircleDot, review: CirclePause, done: CircleCheck }

function ReportRow({ report: r, navigate, recent }: { report: Result; navigate: Navigate; recent?: boolean }) {
  return <button className="rs-result" id={"report-" + r.taskId} onClick={() => navigate({ report: r.taskId, card: undefined })}>
    <span className="rs-result-name">
      <strong title={r.question}>{r.question}</strong>
      {!recent && <small>
        <time dateTime={r.at}>{when(r.at)}</time>
        <span>{r.source === "program" ? "程序核查" : "程序核查与数据角色诊断"}</span>
        <span title={r.reportId}>报告号 <code>{compact(r.reportId)}</code></span>
      </small>}
    </span>
    {recent && <time dateTime={r.at}>{when(r.at)}</time>}
    <span className="rs-score">
      <CoverageMeter covered={r.covered} expected={r.expected} compact/>
      <b>{r.covered}/{r.expected}</b>
    </span>
    <span className={"rs-outcome" + (r.passed ? "" : " short")}>
      {r.passed ? <CircleCheck size={15}/> : <CirclePause size={15}/>}
      {r.passed ? "覆盖完整" : "暂缓比较"}
    </span>
    <ChevronRight size={15}/>
  </button>
}

function Face({ card, study, navigate, edit, list, save }: Pick<Props, "study" | "navigate" | "edit" | "save"> & {
  card: Card; list: boolean
}) {
  const owner = agentFor(study, card.owner)
  const count = study.messages.filter(m => m.cardId === card.id && m.channel === "team").length
  return <>
    <button className="rs-face" id={"task-" + card.id} onClick={() => navigate({ card: card.id, report: undefined })}>
      <strong>{card.title}</strong>
      {!list && card.detail && <span className="rs-abstract">{card.detail.trim().split(/\n\s*\n/, 1)[0]}</span>}
      <span className="rs-assignee"><Avatar color={owner?.avatar} size={23}/>
        <span title={owner?.name}>{owner?.name ?? "我"}</span></span>
      <span className="rs-kind" title={card.kind}>{card.kind}</span>
      {(card.due || card.taskId || !!count) && <span className="rs-card-meta">
        {card.due && <time dateTime={card.due} title={card.due}><Calendar size={13}/>{card.due.slice(5).replace("-", "/")}</time>}
        {card.taskId && <FileChartColumn size={14} role="img" aria-label="已关联报告"/>}
        {!!count && <span><MessageCircle size={13} role="img" aria-label="讨论轮数"/>{count}</span>}
      </span>}
    </button>
    {list && <select aria-label={card.title + "状态"} className="rs-status-select" disabled={card.archived}
      value={card.stage} onChange={e => save({ type: "move", id: card.id, stage: e.target.value as Stage })}>
      {stages.map(s => <option key={s} value={s}>{stageNames[s]}</option>)}
    </select>}
    <button className="rs-icon rs-card-edit" aria-label={"编辑" + card.title} title="编辑任务"
      onClick={() => edit({ type: "card", value: card })}><Pencil size={14}/></button>
  </>
}

function CardDetails({ card, path, study, navigate, edit, save, ask }: Props & { card: Card }) {
  const owner = agentFor(study, card.owner)
  const source = study.messages.find(m => m.id === card.source)
  const author = source?.answers.find(a => a.agentId === card.sourceAgent)
  const trial = study.id === exampleStudy && (card.runId || ["answers", "decision"].includes(card.id))
  const previous = { board: "看板", list: "列表", review: "待我确认", archive: "已归档任务", reports: "报告与原件" }
  return <section className="rs-details">
    <button className="rs-plain" onClick={() => navigate({ card: undefined })}><ArrowLeft size={16}/>返回{previous[path.view]}</button>
    <div className="rs-details-top">
      <span className="rs-kind">{card.kind}</span>
      <button className="rs-plain" onClick={() => edit({ type: "card", value: card })}><Pencil size={14}/>编辑任务</button>
    </div>
    <h1>{card.title}</h1>
    <div className="rs-owner"><Avatar color={owner?.avatar} size={30}/>{owner ? owner.name + " · " + owner.role : "我 · 研究者"}
      {card.due && <time><Calendar size={14}/>{card.due}</time>}</div>
    {trial && <div className="rs-trial-open"><button className="primary" id="trial-launch"
      onClick={() => navigate({ trial: card.runId ?? "latest", direct: undefined })}>
      <FileChartColumn size={16}/>{card.runId ? "查看本轮试跑" : study.openRun ? "继续核对三组短答" : "核对三组短答"}</button>
      {!card.runId && <span>在同一份清单上逐组核对，缺题时可换新版。</span>}</div>}
    <p>{card.detail || "尚未填写任务说明。"}</p>
    {card.archived ? <button className="secondary" onClick={() => save({ type: "restore", id: card.id })}>恢复任务</button> :
      <>
        <div className="rs-steps" role="group" aria-label="修改任务状态">{stages.map(s => {
          const Icon = statusIcon[s]
          return <button key={s} data-stage={s} aria-pressed={card.stage === s}
            onClick={() => { if (s !== card.stage) void save({ type: "move", id: card.id, stage: s }) }}>
            <Icon size={16}/>{stageNames[s]}</button>
        })}</div>
        <div className="rs-actions">
          <button className={trial ? "secondary" : "primary"} onClick={() => ask(card)}><MessageCircle size={16}/>{owner ? "请" + owner.name + "协助" : "和团队讨论"}</button>
          {card.stage === "review" && <button className="secondary" onClick={() => save({ type: "move", id: card.id, stage: "done" })}>
            <Check size={16}/>{trial ? "标记任务完成" : "确认完成"}</button>}
        </div>
      </>}
    {card.taskId && <button className="rs-source-link" onClick={() => navigate({ report: card.taskId ?? undefined })}>
      <FileChartColumn size={17}/>查看关联报告与原件<ArrowUpRight size={16}/></button>}
    {source && <div className="rs-origin"><b>来自{source.channel === "team" ? "团队讨论" : "单独对话"}</b>
      <p>{source.text}</p>
      {author && <><b>{author.name} · {author.role}</b><p>{author.text}</p></>}
      <small>{when(source.at)}</small></div>}
  </section>
}

export function Board(props: Props) {
  const { study, path, navigate, save, edit, plan } = props
  const [search, setSearch] = useState("")
  const [searching, setSearching] = useState(false)
  const [filter, setFilter] = useState("all")
  const [drag, setDrag] = useState<string>()
  const [target, setTarget] = useState<string>()
  const [lane, setLane] = useState<Stage>()
  const searchButton = useRef<HTMLButtonElement>(null)
  const dragId = useRef("")
  const opened = useRef("")
  useLayoutEffect(() => {
    const previous = opened.current
    opened.current = path.inquiry ? "inquiry-launch" : path.trial ? "trial-launch" :
      path.report ? "report-" + path.report : path.card ? "task-" + path.card : ""
    if (opened.current) document.querySelector(".rs-work")?.scrollTo(0, 0)
    if (previous && (!opened.current || (previous === "trial-launch" && !path.trial))) {
      const target = document.getElementById(previous) ?? document.getElementById("inquiry-nav")
      if (target?.offsetWidth) target.focus()
      else document.querySelector<HTMLButtonElement>(".rs-top .rs-narrow")?.focus()
    }
  }, [path.card, path.report, path.trial, path.inquiry])
  const { view } = path
  const archive = view === "archive"
  const list = view !== "board"
  const active = study.cards.find(c => c.id === path.card)
  const reportPage = view === "reports"
  const query = search.trim().toLowerCase()
  const matches = (value: string) => value.toLowerCase().includes(query)
  const narrowed = !!query || filter !== "all"
  const cards = study.cards.filter(c => !!c.archived === archive && (view !== "review" || c.stage === "review")
    && (filter === "all" || filter === c.owner) && matches([c.title, c.detail, c.kind, agentFor(study, c.owner)?.name ?? "我"].join(" ")))
  const currentLane = lane ?? (cards.some(c => c.stage === "doing") ? "doing"
    : stages.find(s => cards.some(c => c.stage === s)) ?? "todo")
  const results = study.reports.filter(r => matches(r.question + " " + r.reportId))
  const shown = !list && filter === "all" ? (query ? results : results.slice(0, 2)) : []
  const showEmpty = reportPage ? !results.length : !cards.length && !(query && shown.length)
  const firstTask = (view === "board" || view === "list") && !cards.length && !narrowed
  const noMatch = reportPage ? "没有匹配的报告" : !list && filter === "all" ? "没有匹配的任务或报告" : "没有匹配的任务"
  const planButton = <button className="rs-plain rs-plan" onClick={plan}><ListTree size={16}/>拆解任务</button>
  const latest = study.latestInquiry
  const inquiryButton = <button id="inquiry-launch" className={firstTask ? "primary" : "rs-plain rs-trial-shortcut"}
    onClick={() => navigate({ inquiry: "latest", direct: undefined })}>
    <UsersRound size={16}/>{latest?.state === "running" ? "查看研究进度" : latest ? "查看团队研究" : "交给团队研究"}</button>
  function updateSearch(value: string) {
    setSearch(value)
    setLane(undefined)
  }
  function closeSearch() {
    updateSearch("")
    setSearching(false)
    searchButton.current?.focus()
  }
  function clearDrag() {
    dragId.current = ""
    setDrag(undefined)
    setTarget(undefined)
  }
  function drop(event: DragEvent, stage: Stage, before?: string) {
    if (!dragId.current) return
    event.preventDefault()
    event.stopPropagation()
    if (dragId.current !== before) void save({ type: "move", id: dragId.current, stage, before })
    clearDrag()
  }
  function add(stage: Stage) {
    edit({ type: "card", value: makeCard({ stage, owner: filter === "all" ? "human" : filter }) })
  }
  // Keep view state while the report replaces the board. Do not keep evidence in a hidden DOM tree.
  if (path.report || path.trial || path.inquiry) return null
  if (active) return <CardDetails card={active} {...props}/>
  if (path.card) return <div className="rs-empty">无法读取这张任务卡。
    <button className="link" onClick={() => navigate({ card: undefined })}>返回看板</button></div>
  return <>
    <div className="rs-mast">
      <div className="rs-goal">
        <h1 title={view === "board" || view === "list" ? study.goal : undefined}>
          {reportPage ? "报告与原件" : archive ? "已归档任务" : view === "review" ? "待我确认" : study.goal}
        </h1>
        {!reportPage && !archive && view !== "review" &&
          <button className="rs-icon" title="编辑课题名称和研究问题" aria-label="编辑研究问题" onClick={() => edit({ type: "goal" })}><Pencil size={15}/></button>}
      </div>
      <div className="rs-controls">
        {view === "board" || view === "list" ? <div className="rs-switch">
          <button aria-pressed={!list} onClick={() => navigate({ view: "board" })}><Columns3 size={15}/>看板</button>
          <button aria-pressed={list} onClick={() => navigate({ view: "list" })}><List size={15}/>列表</button>
        </div> : <button className="rs-plain" onClick={() => navigate({ view: "board" })}><ArrowLeft size={15}/>返回看板</button>}
        {!archive && !reportPage && !firstTask && planButton}
        {!archive && !reportPage && !firstTask && inquiryButton}
        {study.id === exampleStudy && !archive && !reportPage &&
          <button className="rs-plain rs-trial-shortcut" id="trial-launch"
            onClick={() => navigate({ trial: "latest", direct: undefined })}><FileChartColumn size={16}/>
            {study.openRun ? "继续试跑" : "三组试跑"}</button>}
        <span className="spacer"/>
        <button className="rs-plain rs-find" ref={searchButton} aria-label="搜索当前视图" title="搜索" aria-expanded={searching}
          onClick={() => searching ? closeSearch() : setSearching(true)}><Search size={16}/><span>搜索</span></button>
        {!reportPage && <label className={"rs-filter" + (filter === "all" ? "" : " active")}>
          <Filter size={15}/><span>{filter === "all" ? "负责人" : agentFor(study, filter)?.name ?? "我"}</span><ChevronDown size={12}/>
          <select aria-label="筛选负责人" value={filter} onChange={e => { setFilter(e.target.value); setLane(undefined) }}>
            <option value="all">全部负责人</option><option value="human">只看我的</option>
            {study.agents.map(a => <option value={a.id} key={a.id}>{a.name} · {a.role}</option>)}
          </select></label>}
        {!reportPage && !archive && <button className="rs-icon rs-archive-button" title="已归档任务" aria-label="已归档任务"
          onClick={() => navigate({ view: "archive" })}><Archive size={16}/></button>}
      </div>
      {searching && <div className="rs-search"><input aria-label="关键词" autoFocus
        placeholder={reportPage ? "搜索核查问题或报告号" : list || filter !== "all" ? "搜索任务、类别或负责人" : "搜索任务或核查报告"}
        value={search} onChange={e => updateSearch(e.target.value)} onKeyDown={e => {
          if (e.key === "Escape" && !e.nativeEvent.isComposing) closeSearch()
        }}/><button className="rs-icon" aria-label="清除搜索" onClick={closeSearch}><X size={16}/></button></div>}
    </div>
    {showEmpty && <div className="rs-empty" role="status">
      {narrowed ? <>
        <h2>{noMatch}</h2>
        <button className="link" onClick={() => { setFilter("all"); closeSearch() }}>
          {reportPage ? "清除关键词" : "清除搜索和筛选"}</button>
      </> : firstTask ? <>
        <h2>{!latest ? "还没有研究任务" : latest.state === "running" ? "团队正在查阅材料" :
          latest.state === "answered" || latest.state === "completed" ? "团队已交回研究结果" :
          latest.state === "needs_input" ? "还需要补充材料" : latest.state === "partial" ? "团队已交回部分结果" :
          latest.state === "stalled" ? "团队没能继续推进" : latest.state === "budget_limited" ? "剩余请求不足以完成研究" :
          "查看上次的研究进度"}</h2>
        <p>{latest ? "可以查看分工、工具结果和原始材料。" :
          "给" + agentFor(study, "lead")?.name + "一些材料，让团队分工查证，按结果继续研究。"}</p>
        <div className="rs-start-options">{inquiryButton}{planButton}</div>
        <small>只想先看分工建议，可以选“拆解任务”。</small>
      </> : <p>{reportPage ? "提交核查后，可在这里查阅正式报告和原件。" :
        archive ? "暂无归档任务" : "暂时没有需要确认的任务"}</p>}
    </div>}
    {reportPage && !!results.length && <div className="rs-library">
      <p>最近交付及任务、讨论引用的报告</p>
      <div className="rs-report-list">{results.map(r => <ReportRow report={r} navigate={navigate} key={r.taskId}/>)}</div>
    </div>}
    {!reportPage && list && !!cards.length && <div className="rs-list">
      <div className="rs-list-head" aria-hidden="true"><span>任务</span><span>负责人</span><span>类别</span><span>状态</span></div>
      {cards.map(card => <div className="rs-tile" key={card.id}><Face {...props} card={card} list/></div>)}
    </div>}
    {!list && !!cards.length && <>
        <div className="rs-mobile-stages" role="group" aria-label="按任务状态查看">
          {stages.map(s => <button key={s} aria-pressed={s === currentLane}
            onClick={() => setLane(s)}>{stageNames[s]} {cards.filter(c => c.stage === s).length}</button>)}</div>
        <div className="rs-lanes">{stages.map(s => {
          const items = cards.filter(c => c.stage === s)
          const Icon = statusIcon[s]
          return <section key={s} className={"rs-lane" + (target === s ? " over" : "")} data-stage={s}
            data-mobile={s === currentLane} aria-label={stageNames[s]} onDragOver={e => {
              if (dragId.current) { e.preventDefault(); setTarget(s) }
            }} onDrop={e => drop(e, s)}>
            <div className="rs-lane-title"><Icon size={17}/><h2>{stageNames[s]}</h2><span>{items.length}</span>
              <button className="rs-icon" aria-label={"添加" + stageNames[s] + "任务"} title={"添加" + stageNames[s] + "任务"}
                onClick={() => add(s)}><Plus size={16}/></button>
            </div>
            <div className="rs-stack">
              {items.map(card => <article key={card.id} className={"rs-tile" + (drag === card.id ? " lifted" : "") + (target === card.id ? " across" : "")}
                draggable onDragStart={e => {
                  dragId.current = card.id
                  e.dataTransfer.setData("text/plain", card.id)
                  e.dataTransfer.effectAllowed = "move"
                  setDrag(card.id)
                }} onDragEnd={clearDrag} onDragOver={e => {
                  if (dragId.current) { e.preventDefault(); e.stopPropagation(); setTarget(card.id) }
                }} onDrop={e => drop(e, s, card.id)}>
                <Face {...props} card={card} list={false}/>
              </article>)}
              <button className="rs-add-lane" onClick={() => add(s)}><Plus size={15}/>添加{stageNames[s]}任务</button>
            </div>
          </section>
        })}</div>
    </>}
    {!!shown.length && <section className="rs-recent" aria-label="核查报告">
      <div className="rs-recent-title"><h2>{query ? "匹配的核查报告" : "近期核查"}</h2>
        <button className="rs-plain" onClick={() => navigate({ view: "reports" })}>查看报告列表<ChevronRight size={14}/></button>
      </div>
      <div className="rs-report-list">
        {shown.map(r => <ReportRow report={r} navigate={navigate} recent key={r.taskId}/>)}
      </div>
    </section>}
  </>
}
