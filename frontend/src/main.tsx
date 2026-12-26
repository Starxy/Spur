import { useEffect, useMemo, useState } from "react"
import { createRoot } from "react-dom/client"
import { QueryClient, QueryClientProvider, useQuery, useQueryClient } from "@tanstack/react-query"
import {
  ChevronRight, CircleHelp, FileText, FlaskConical, History, LogOut, Menu,
  Plus, RefreshCw, Search, X,
} from "lucide-react"
import { id } from "../task-reader.mts"
import { clientFor, projectId, type Api } from "./api.mts"
import { Busy, CopyButton, Dialog, states, when } from "./shared"
import { NewTask } from "./NewTask"
import { TaskPage } from "./TaskPage"
import "./style.css"
import { Research } from "./research/Research"
import { checkURL, route, toURL } from "./research/model.mts"

function selectedTask() {
  return new URLSearchParams(location.search).get("task") ?? ""
}

function Brand() {
  return <div className="brand"><img src="/spur.svg" alt="" width="33" height="33" />Spur</div>
}

function OpenTask({ open, close }: { open: (task: string) => void; close: () => void }) {
  const [value, set] = useState("")
  const [invalid, setInvalid] = useState(false)
  return <Dialog title="按任务号打开" close={close}>
    <form onSubmit={event => {
      event.preventDefault()
      if (!id.test(value.trim())) return setInvalid(true)
      open(value.trim())
    }}>
      <label className="field">任务号<input autoFocus required value={value}
        autoComplete="off" placeholder="粘贴受理时的任务号" onChange={event => set(event.target.value)} /></label>
      {invalid && <p className="error" role="alert">任务号格式有误，请复制完整的任务号。</p>}
      <div className="actions"><button className="primary">打开任务</button></div>
    </form>
  </Dialog>
}

function RecentTasks({ api, current, open }: { api: Api; current: string; open: (id: string) => void }) {
  const { data, isError, isPending, refetch } = useQuery({
    queryKey: ["recent", api.study], queryFn: ({ signal }) => api.recent(signal),
  })
  return <section className="recents">
    <div className="recent-title"><History size={15} />最近任务</div>
    {isPending ? <Busy>正在读取</Busy> : isError ?
      <button className="quiet" onClick={() => refetch()}><RefreshCw size={14} />重新读取</button>
      : data.length === 0 ? <p>提交后可在这里重开任务</p>
      : data.map(item => <button key={item.taskId} className="recent" onClick={() => open(item.taskId)}
        aria-current={item.taskId === current ? "page" : undefined} title={item.question + "  " + item.taskId}>
        <FileText size={16} />
        <span className="recent-name">{item.question}</span>
        <span className="recent-info"><i data-state={item.state} />{states[item.state]}
          <code>#{item.taskId.slice(-4)}</code>
          <time>{when(item.createdAt)}</time></span>
      </button>)}
  </section>
}

function Workspace({ bearer, leave }: { bearer: string; leave: () => void }) {
  const { study } = route()
  const api = useMemo(() => clientFor(bearer, fetch, study), [bearer, study])
  const queries = useQueryClient()
  const [task, setTask] = useState(selectedTask)
  const [drawer, setDrawer] = useState(false)
  const [dialog, setDialog] = useState<"open" | "help" | null>(null)
  const [refresh, setRefresh] = useState(0)
  const [busy, setBusy] = useState(false)
  const update = () => {
    void queries.invalidateQueries({ queryKey: ["recent"] })
    setRefresh(n => n + 1)
  }
  useEffect(() => {
    const pop = () => {
      setTask(selectedTask())
      setDialog(null)
      setDrawer(false)
    }
    addEventListener("popstate", pop)
    return () => removeEventListener("popstate", pop)
  }, [])
  useEffect(() => {
    if (!drawer) return
    const esc = (event: KeyboardEvent) => { if (event.key === "Escape") setDrawer(false) }
    addEventListener("keydown", esc)
    return () => removeEventListener("keydown", esc)
  }, [drawer])
  function open(value: string) {
    setDrawer(false)
    setDialog(null)
    if (value === task) {
      if (task) update()
      return
    }
    history.pushState({}, "", checkURL(study, value))
    setTask(value)
    void queries.invalidateQueries({ queryKey: ["recent"] })
    window.scrollTo(0, 0)
  }

  return <div className="shell">
    {drawer && <button className="scrim" aria-label="收起侧栏" onClick={() => setDrawer(false)} />}
    <aside className={"sidebar" + (drawer ? " expanded" : "")}>
      <div className="brand-row"><Brand /><button className="icon mobile" aria-label="收起导航"
        onClick={() => setDrawer(false)}><X size={18} /></button></div>
      <nav aria-label="任务导航">
        <button className="primary" disabled={busy} onClick={() => open("")}><Plus size={18} />新建核查</button>
        <button className="side-open" disabled={busy} onClick={() => {
          setDrawer(false); setDialog("open")
        }}><Search size={16} />按任务号打开</button>
      </nav>
      <div className="recent-scroll" inert={busy}>
        <RecentTasks api={api} current={task} open={open} />
      </div>
      <div className="profile"><span className="avatar">学</span><span>主责学生<small>本机演示</small></span>
        <button className="icon" onClick={leave} aria-label="退出当前身份" title="退出当前身份"><LogOut size={16} /></button>
      </div>
    </aside>
    <main>
      <div className="topbar">
        <button className="icon mobile" aria-label="打开导航" onClick={() => setDrawer(true)}><Menu size={20} /></button>
        <a className="project rs-board-link" href={toURL({ study, view: "board" })}><FlaskConical size={17} />科研看板</a>
        <ChevronRight size={14} className="chev" />
        <span>{task ? "核查详情" : "新建核查"}</span>
        <span className="spacer" />
        {task && <button className="quiet" onClick={update} title="重新读取任务和原件">
          <RefreshCw size={15} />刷新</button>}
        <button className="icon" onClick={() => setDialog("help")} aria-label="使用说明" title="使用说明"><CircleHelp size={19} /></button>
      </div>
      <div className="page">
        {task ? <>
          <div className="task-number">任务号 <span>{task}</span><CopyButton name="任务号" value={task} /></div>
          <TaskPage key={task + ":" + refresh} taskId={task} api={api} bearer={bearer} refresh={update}
            discussURL={import.meta.env.DEV ? undefined : toURL({ study, report: task, view: "board" })}/>
        </> : <NewTask api={api} onSubmitted={open} setBusy={setBusy} />}
      </div>
    </main>
    {dialog === "open" && <OpenTask open={open} close={() => setDialog(null)} />}
    {dialog === "help" && <Dialog title="如何核查一份导出" close={() => setDialog(null)}>
      <div className="help">
        <p>准备三份 UTF-8 文件。预期清单的表头为 <code>id</code>，预测导出为 <code>id,score</code>，日志按原始行号引用。每份不超过 1 MiB。</p>
        <p>只检查 ID 的覆盖、缺项、重复和额外项。遇到异常，可以选定日志行，授权一次本机诊断。提交核查本身不会调用模型。</p>
        <p>按任务号重开时会重新核对读取权限。报告已交付表示核查有了答复，能否比较还取决于其他研究条件。</p>
        <p>此工作台仅供本机 R17 合成课题使用。请勿上传真实课题或敏感材料。</p>
      </div>
    </Dialog>}
  </div>
}

function App() {
  const [apiKey, setKey] = useState("")
  const [loading, setLoading] = useState(!import.meta.env.DEV)
  const [failed, setFailed] = useState(false)
  const cache = useMemo(() => new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0, refetchOnWindowFocus: false } },
  }), [apiKey])
  async function connect() {
    setLoading(true)
    setFailed(false)
    try {
      const response = await fetch("/_local/session", {
        method: "POST", headers: { "X-Spur-Workbench": projectId },
        cache: "no-store", credentials: "omit", redirect: "error",
      })
      if (!response.ok) throw new Error()
      const data = await response.json()
      if (!data.bearer) throw new Error()
      setKey(data.bearer)
    } catch { setFailed(true) }
    finally { setLoading(false) }
  }
  useEffect(() => { if (!import.meta.env.DEV) void connect() }, [])
  if (!apiKey) return <div className="connect"><Brand /><h1>R17 合成课题</h1>
    {import.meta.env.DEV ? <form onSubmit={event => {
      event.preventDefault()
      setKey(String(new FormData(event.currentTarget).get("key")).trim())
    }}>
      <label className="field">开发凭据<input type="password" name="key" autoComplete="off" required /></label>
      <button className="primary">连接本机服务</button>
    </form> : loading ? <Busy>正在连接本机服务</Busy> : <>
      {failed && <p className="error">本机服务不可用，请检查是否已启动。</p>}
      <button className="primary" onClick={connect}>连接本机演示</button>
    </>}
  </div>
  const Route = selectedTask() || new URLSearchParams(location.search).get("view") === "check"
    || import.meta.env.DEV ? Workspace : Research
  return <QueryClientProvider client={cache}><Route bearer={apiKey}
    leave={() => { cache.clear(); setKey("") }} /></QueryClientProvider>
}

createRoot(document.getElementById("root")!).render(<App />)
