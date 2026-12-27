import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties } from "react"
import { useQuery, useQueryClient } from "@tanstack/react-query"
import {
  ArrowLeft, ArrowUpRight, BookOpenCheck, Boxes, Check, ChevronDown, CircleCheck, ClipboardCheck,
  Columns3, FileCheck2, FlaskConical, LogOut, Menu, MessagesSquare, PanelLeftClose, PanelLeftOpen,
  Plus, RefreshCw, Settings2, UsersRound, X,
} from "lucide-react"
import { Busy, Dialog, errorText } from "../shared"
import { clientFor, exampleStudy, HttpError } from "../api.mts"
import { TaskPage } from "../TaskPage"
import { Avatar } from "./Avatar"
import { Board } from "./Board"
import { Trial } from "./Trial.tsx"
import { InquiryPage } from "./Inquiry.tsx"
import { Chat, type Draft } from "./Chat"
import { EditorDialog, makeCard, type Editor } from "./Editors"
import {
  agentFor, busy, checkURL, isWorking, researchClient, route, toURL,
  type Answer, type Card, type Message, type Navigate, type Post, type Save, type Study,
} from "./model.mts"
import "./research.css"

function errorMessage(error: unknown) {
  if (error instanceof HttpError) {
    if (error.status === 409) return "内容已有变化，请核对最新版本后再操作。"
    if (error.status === 422) return "请检查名称、成员和输入内容。"
    if (error.status === 413) return "内容超出当前课题容量。"
  }
  return errorText(error)
}

type Props = { bearer: string; leave: () => void }

function EmbeddedReport({ study, report, bearer, back, onAccess }: {
  study: Study; report: string; bearer: string; back: () => void
  onAccess: (taskId: string, visible: boolean) => void
}) {
  const api = useMemo(() => clientFor(bearer, fetch, study.id), [bearer, study.id])
  const client = useQueryClient()
  const [revision, setRevision] = useState(0)
  function refresh() {
    setRevision(v => v + 1)
    void client.invalidateQueries({ queryKey: ["research", study.id] })
  }
  return <section className="rs-embedded">
    <div className="rs-report-top">
      <button className="rs-plain" onClick={back}><ArrowLeft size={15}/>返回</button>
      <span className="spacer"/>
      <button className="rs-plain" onClick={refresh}><RefreshCw size={14}/>刷新</button>
      <a className="rs-plain" href={checkURL(study.id, report)}>展开原件<ArrowUpRight size={15}/></a>
    </div>
    <TaskPage key={report + revision} taskId={report} api={api} bearer={bearer} refresh={refresh} onAccess={onAccess}/>
  </section>
}

export function Research({ bearer, leave }: Props) {
  const [path, setPath] = useState(route)
  const [trialReport, setTrialReport] = useState<string>()
  const [compact, collapse] = useState(false)
  const [chatWidth, setChatWidth] = useState<number>()
  const [drawer, setDrawer] = useState(false)
  const openNav = useRef<HTMLButtonElement>(null)
  const closeNav = useRef<HTMLButtonElement>(null)
  const [chatting, chattingNow] = useState(false)
  const [chooser, setChooser] = useState(false)
  const [help, setHelp] = useState(false)
  const [draft, setDraft] = useState<Draft>()
  const drafts = useRef(new Map<string, Draft>())
  const [blocked, setBlocked] = useState<string>()
  const checkReport = useCallback((id: string, visible: boolean) => {
    setBlocked(current => visible ? current === id ? undefined : current : id)
    if (!visible) {
      for (const key of drafts.current.keys()) {
        if (key.endsWith("/" + id)) drafts.current.delete(key)
      }
    }
  }, [])
  const [editor, setEditor] = useState<{ editor: Editor; revision: number }>()
  const [problem, setProblem] = useState("")
  const [pending, setPending] = useState(false)
  const [saving, setSaving] = useState(false)
  const [notice, setNotice] = useState("")
  const count = useRef(0)
  const api = useMemo(() => researchClient(bearer), [bearer])
  const client = useQueryClient()
  const query = useQuery({
    queryKey: ["research", path.study], queryFn: ({ signal }) => api.read(path.study, signal),
    refetchOnWindowFocus: "always",
    refetchInterval: q => q.state.data?.messages.some(m => m.answers.some(busy)) ||
      (!path.inquiry && q.state.data?.latestInquiry?.state === "running") ? 1800 : false,
  })
  const study = query.data
  const closeMenus = () => { setChooser(false); setDrawer(false) }
  const closeEditor = () => { setEditor(undefined); setProblem("") }
  useEffect(() => {
    if (!study || new URLSearchParams(location.search).get("new") !== "study") return
    // Opening the link only presents the editor. Reload and Back must not
    // reopen it once the researcher has dismissed it or created the study.
    history.replaceState(history.state, "", toURL(path))
    setEditor({ editor: { type: "create" }, revision: study.revision })
  }, [study, path])
  useEffect(() => {
    const pop = () => {
      setPath(route()); setDraft(undefined); closeMenus(); closeEditor(); chattingNow(false)
    }
    const escape = (e: KeyboardEvent) => {
      if (e.key === "Escape") closeMenus()
    }
    addEventListener("popstate", pop)
    addEventListener("keydown", escape)
    return () => { removeEventListener("popstate", pop); removeEventListener("keydown", escape) }
  }, [])
  useEffect(() => {
    if (!drawer) return
    const opener = openNav.current
    closeNav.current?.focus()
    const resize = () => { if (!opener?.offsetWidth) setDrawer(false) }
    addEventListener("resize", resize)
    return () => { removeEventListener("resize", resize); opener?.focus({ preventScroll: true }) }
  }, [drawer])
  useEffect(() => {
    if (!notice) return
    const handle = window.setTimeout(() => setNotice(""), 2600)
    return () => clearTimeout(handle)
  }, [notice])
  const navigate: Navigate = patch => {
    const next = patch.study ? { study: patch.study, view: "board" as const } : { ...path, ...patch }
    if (!("trial" in patch) && ("view" in patch || "direct" in patch || "card" in patch)) delete next.trial
    if (!("inquiry" in patch)) delete next.inquiry
    if (toURL(next) !== toURL(path)) history.pushState({}, "", toURL(next))
    setPath(next)
    setDraft(undefined)
    setProblem("")
    closeMenus()
    if (!next.trial || next.report) setTrialReport(next.trial ? next.report : undefined)
    chattingNow("direct" in patch && !next.trial)
  }
  function talk(id: string) {
    closeEditor()
    navigate({ direct: id })
  }
  function edit(item: Editor) {
    if (!study) return
    setProblem("")
    closeMenus()
    setEditor({ editor: item, revision: study.revision })
  }
  const save: Save = async change => {
    if (!study || saving) return false
    setSaving(true)
    setProblem("")
    const id = change.type === "create" ? crypto.randomUUID() : study.id
    try {
      await api.edit(id, change, editor?.revision ?? study.revision)
      closeEditor()
      if (change.type === "create") navigate({ study: id })
      else {
        await query.refetch()
        if (change.type === "archive" || change.type === "restore") {
          navigate({ card: undefined, report: undefined, view: "board" })
          setNotice(change.type === "archive" ? "已归档任务" : "已恢复到看板")
        }
        if (change.type === "adopt") setNotice("已添加 " + change.indices.length + " 项任务")
        if (change.type === "card") setNotice("已保存到看板")
        if (change.type === "agent") setNotice("已保存" + change.agent.name + "的资料与工具范围")
      }
      return true
    } catch (error) {
      setProblem(errorMessage(error))
      if (error instanceof HttpError && [401, 403, 404, 409].includes(error.status)) await query.refetch()
      return false
    } finally { setSaving(false) }
  }
  async function posted(message: Post): Promise<boolean> {
    if (pending) return false
    const n = ++count.current
    setPending(true)
    setProblem("")
    try {
      await api.post(path.study, { ...message, modelBinding: message.agents.length ? study?.modelBinding : undefined })
      await client.invalidateQueries({ queryKey: ["research", path.study] })
      return true
    } catch (error) {
      if (count.current === n) setProblem(errorMessage(error))
      void query.refetch()
      return false
    } finally { setPending(false) }
  }

  if (query.isError) return <div className="connect"><h1>无法读取科研看板</h1>
    <p>{errorMessage(query.error)}</p>
    <button className="primary" onClick={() => location.reload()}>重新连接</button>
    <a className="rs-plain" href="/">返回首页</a></div>
  if (!study) return <div className="rs-loading"><Busy>正在打开科研看板</Busy></div>
  const { view, direct, report } = path
  const trial = path.trial && !report
  const inSession = !!(trial || path.inquiry)
  // Opening a group report retains the originating task for navigation only.
  const chatPath = path.trial && report ? { ...path, card: undefined } : path
  const focus = study.cards.find(c => c.id === chatPath.card)
  const tasksView = view === "board" || view === "list"
  const conversation = [study.id, direct, chatPath.card, report ?? focus?.taskId].join("/")
  const review = study.cards.filter(c => !c.archived && c.stage === "review").length
  function plan() {
    navigate({ direct: undefined })
    setDraft({ mode: "plan", text: "围绕本课题的研究问题，结合已有任务，建议下一步的分工和验收条件。" })
    chattingNow(true)
  }
  function ask(item: Card) {
    const owner = agentFor(study!, item.owner)
    navigate({ direct: undefined })
    setDraft({ mode: "chat", text: (owner ? "@" + owner.name + " " : "") + "请推进这项任务，给出可核实的下一步和还缺的依据。" })
    chattingNow(true)
  }
  function follow(message: Message, author?: Answer) {
    const name = agentFor(study!, author?.agentId ?? "lead")!.name
    const direct = message.channel === "team" ? undefined : message.channel
    navigate({ direct, card: message.cardId ?? undefined,
      report: !message.cardId && message.taskId ? message.taskId : undefined })
    setDraft({
      mode: "chat", quote: { replyTo: message.id, replyAgent: author?.agentId },
      text: (direct ? "" : "@" + name + " ") + (author ? "" : "请归纳各位的共识与分歧，区分证据和推测，给出一个能区分不同解释的下一步。"),
    })
    chattingNow(true)
  }
  function show(view: "board" | "reports" | "review") {
    navigate({ view, card: undefined, report: undefined })
  }
  return <div style={{ "--rs-width": chatWidth ? chatWidth + "px" : undefined } as CSSProperties}
    className={"rs-shell" + (compact ? " compact" : "") + (drawer ? " drawer" : "") + (inSession ? " in-session" : chatting ? " chatting" : "")}>
    {drawer && <button className="rs-overlay" aria-label="收起侧栏" tabIndex={-1} onClick={closeMenus}/>}
    <aside id="study-nav" className="rs-side" aria-label="课题导航">
      <header className="rs-brand">
        <a href="/" title="Spur"><img src="/spur.svg" width="29" height="29" alt=""/>Spur</a>
        <button className="rs-icon rs-collapse" aria-label={compact ? "展开侧栏" : "折叠侧栏"} onClick={() => collapse(!compact)}>
          {compact ? <PanelLeftOpen size={17}/> : <PanelLeftClose size={17}/>}</button>
        <button ref={closeNav} className="rs-icon rs-narrow" aria-label="关闭导航" onClick={closeMenus}><X size={17}/></button>
      </header>
      <div className="rs-side-body">
        <nav className="rs-nav">
          <button aria-current={!inSession && !report && ["board", "list", "archive"].includes(view) ? "page" : undefined}
            aria-label="科研看板" title="科研看板" onClick={() => show("board")}><Columns3 size={17}/><span>科研看板</span></button>
          <button aria-current={path.inquiry ? "page" : undefined} title="团队研究" aria-label="团队研究" id="inquiry-nav"
            onClick={() => navigate({ inquiry: "latest", view: "board", trial: undefined, card: undefined, report: undefined, direct: undefined })}>
            <UsersRound size={17}/><span>团队研究</span>{study.latestInquiry?.state === "running" && <b>进行中</b>}</button>
          <button title="工具仓库" aria-label="工具仓库" onClick={() => edit({ type: "tools" })}>
            <Boxes size={17}/><span>工具仓库</span></button>
          {study.id === exampleStudy && <button aria-current={trial ? "page" : undefined}
            title="短答试跑" aria-label="短答试跑" onClick={() => navigate({ trial: "latest", card: undefined, report: undefined, direct: undefined })}>
            <FlaskConical size={17}/><span>短答试跑</span></button>}
          <button aria-current={!inSession && !report && view === "review" ? "page" : undefined} aria-label="待我确认" title="待我确认"
            onClick={() => show("review")}><ClipboardCheck size={17}/><span>待我确认</span>{!!review && <b>{review}</b>}</button>
          <button aria-current={report || view === "reports" ? "page" : undefined} aria-label="报告与原件" title="报告与原件"
            onClick={() => show("reports")}><BookOpenCheck size={17}/><span>报告与原件</span></button>
          <a href={checkURL(study.id)} aria-label="新建核查" title="新建核查"><FileCheck2 size={17}/><span>新建核查</span><ArrowUpRight size={14}/></a>
        </nav>
        <div className="rs-people-title"><span>课题智能体</span>
          <button className="rs-icon" title="添加智能体" aria-label="添加智能体" onClick={() => edit({ type: "agent" })}><Plus size={16}/></button></div>
        <div className="rs-people">
          {study.agents.map(a => <div key={a.id} data-current={direct === a.id}>
            <button aria-label={"和" + a.name + "单独讨论"} title={a.name + " · " + a.role} onClick={() => talk(a.id)}>
              <Avatar color={a.avatar} working={isWorking(study, a)}/>
              <span><b>{a.name}</b><small>{isWorking(study, a) ? "正在回答" : a.role}</small></span>
            </button>
            <button className="rs-icon" title="成员资料与职责" aria-label={a.name + "的资料"}
              onClick={() => edit({ type: "agent", value: a })}><Settings2 size={14}/></button>
          </div>)}
        </div>
      </div>
      <footer className="rs-my">
        <button onClick={() => setHelp(true)} title="本机工作区说明" aria-label="本机工作区说明"><Avatar size={32}/>
          <span>研究者<small>本机合成课题</small></span></button>
        <button className="rs-icon" title="退出当前身份" aria-label="退出当前身份" onClick={leave}><LogOut size={15}/></button>
      </footer>
    </aside>
    <main className="rs-main" inert={drawer}>
      <header className="rs-top">
        <button ref={openNav} className="rs-icon rs-narrow" aria-label="打开导航" aria-controls="study-nav"
          aria-expanded={drawer} onClick={() => setDrawer(true)}><Menu size={19}/></button>
        <button className="rs-breadcrumb" aria-label="切换课题" title={study.title} onClick={() => setChooser(true)}>
          <FlaskConical size={17}/><span>{study.title}</span><ChevronDown size={15}/></button>
        <span className="spacer"/>
        {!inSession && (!tasksView || focus || report) &&
          <button className="rs-icon" aria-label="课题设置" title="课题设置" onClick={() => edit({ type: "goal" })}><Settings2 size={16}/></button>}
        <button className="rs-icon" aria-label="刷新看板" title="刷新看板" onClick={() => {
          void query.refetch()
          if (trial) void client.invalidateQueries({ queryKey: ["trial", study.id] })
          if (path.inquiry) void client.invalidateQueries({ queryKey: ["inquiry", study.id] })
        }}>
          <RefreshCw size={15} className={query.isFetching ? "rs-spin" : ""}/></button>
        {inSession ? <button className="rs-plain" onClick={() => navigate({ trial: undefined, inquiry: undefined })}>
          <ArrowLeft size={15}/>{focus ? "返回任务" : "返回看板"}</button> :
          view === "reports" && !report ? <a className="primary rs-create" href={checkURL(study.id)}><Plus size={16}/>新建核查</a> :
          <button className={(focus || report ? "secondary" : "primary") + " rs-create"} onClick={() => edit({ type: "card", value: makeCard({
          taskId: report ?? null, stage: view === "review" ? "review" : "todo",
        }) })}><Plus size={16}/>新建任务</button>}
      </header>
      <div className="rs-work" key={study.id + "/" + (tasksView ? "tasks" : view)}>
        <Board study={study} navigate={navigate} path={path} edit={edit} save={save} plan={plan} ask={ask}/>
        {path.inquiry && <InquiryPage key={path.inquiry} desk={api} study={study} selected={path.inquiry}
          navigate={navigate} openTools={() => edit({ type: "tools" })}/>}
        {trial && <Trial key={path.trial} bearer={bearer} study={study} path={path} navigate={navigate}
          returnTo={trialReport}/>}
        {report && <EmbeddedReport key={report} study={study} bearer={bearer} report={report} onAccess={checkReport}
          back={() => navigate({ report: undefined })}/>}
      </div>
    </main>
    {!inSession && <><Chat key={conversation} inert={drawer} conversation={conversation} drafts={drafts.current} study={study} path={chatPath} navigate={navigate}
      blocked={!!blocked && blocked === (report ?? focus?.taskId)} resize={setChatWidth}
      save={save} edit={edit} draft={draft} follow={follow} posted={posted} pending={pending}/>
    <nav className="rs-bottom" inert={drawer}>
      <button aria-pressed={!chatting} onClick={() => chattingNow(false)}><Columns3 size={17}/>{focus ? "当前任务" : report ? "报告" : "科研看板"}</button>
      <button aria-pressed={chatting} onClick={() => chattingNow(true)}><MessagesSquare size={17}/>{direct ? "单独对话" : "团队讨论"}</button>
    </nav></>}
    {chooser && <Dialog title="课题空间" close={closeMenus} className="rs-form">
      <div className="rs-study-list">
        {study.studies.map(s => <button key={s.id} onClick={() => navigate({ study: s.id })}>
          <FlaskConical size={16}/><span>{s.title}</span>{s.id === study.id && <Check size={15}/>}</button>)}
        <button onClick={() => edit({ type: "create" })}><Plus size={16}/>新建课题</button>
      </div></Dialog>}
    {editor && <EditorDialog editor={editor.editor} study={study} save={save} talk={talk} saving={saving} edit={edit}
      open={target => { closeEditor(); navigate(target) }} error={problem} close={closeEditor}/>}
    {help && <Dialog title="本机科研工作区" close={() => setHelp(false)}>
      <div className="help"><p>仅供本机合成课题使用。每个课题都有自己的看板、讨论和核查记录。同一个本机身份可以切换课题，请勿录入真实敏感数据。</p>
        <p>任务可拖动或在列表中调整状态。点智能体头像单聊，点旁边的设置修改职责。团队讨论可以同时邀请四位成员。</p>
        <p>角色通过同一模型回答，看板分工由你确认。覆盖核查可独立运行，正式报告由后台验收，和手动任务状态分开。</p>
        <a href={checkURL(study.id)} className="rs-plain"><CircleCheck size={16}/>打开结果核查</a></div></Dialog>}
    {!editor && problem && <div className="rs-toast error" role="alert">{problem}
      <button onClick={() => setProblem("")} aria-label="关闭提示"><X size={14}/></button></div>}
    {notice && <div className="rs-toast" role="status"><Check size={15}/>{notice}</div>}
  </div>
}
