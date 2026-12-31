import { useRef, useState } from "react"
import { CheckCircle2, CircleAlert, CircleDashed, ExternalLink, RefreshCw } from "lucide-react"
import { Research } from "./Research"
import {
  api, client, modelLabel, names, providers, showTime, suggestedModel, useAction,
  type Check, type Runtime, type Workbench,
} from "./api"
import { desktop, local } from "./desktop"
import { Busy, Dialog, ErrorNote, type Desk } from "./shared"
import "./connections.css"

const guides = {
  codex: "https://developers.openai.com/codex/cli/",
  agy: "https://antigravity.google/docs/getting-started/?tab=cli",
}

// Keep the login in progress when a dialog closes or the reader changes conversations.
export function useSignIn() {
  const [pending, setPending] = useState<Runtime>()
  const [failure, setFailure] = useState<{ name: Runtime; message: string }>()
  const running = useRef(false)
  async function login(name: Runtime) {
    if (running.current) return
    running.current = true
    setFailure(undefined)
    setPending(name)
    try {
      if (desktop) await local(name === "codex" ? desktop.loginCodex() : desktop.loginAgy())
      else await api("/runtimes/" + name + "/login", "POST")
    } catch (e) {
      setFailure({ name, message: e instanceof Error ? e.message : "登录未完成，请重试。" })
    } finally {
      await client.invalidateQueries({ queryKey: ["state"] })
      setPending(undefined)
      running.current = false
    }
  }
  async function cancel() {
    if (!pending) return
    try {
      if (desktop) await local(desktop.cancelLogin())
      else await api("/runtimes/" + pending + "/cancel-login", "POST")
    } catch {
      setFailure({ name: pending, message: "未能取消登录，请稍后重试。" })
    }
  }
  return { pending, failure, login, cancel, clear: () => setFailure(undefined) }
}

export type SignIn = ReturnType<typeof useSignIn>
type Services = { data: Workbench; signIn: SignIn }

export function Reconnect({ desk, name, compact }: { desk: Desk; name: Runtime; compact?: boolean }) {
  const { signIn } = desk
  if (desk.data.runtimes[name].state !== "login")
    return <button type="button" className="link" onClick={desk.connections}>检查连接</button>
  if (signIn.pending === name)
    return <button type="button" className="link" onClick={signIn.cancel} title="请在浏览器中完成登录">
      <Busy />取消登录
    </button>
  return <span className="reconnect">
    <button type="button" className="link" disabled={!!signIn.pending} onClick={() => signIn.login(name)}
      aria-label={"登录 " + names[name]}>
      {compact ? "登录" : "登录 " + names[name]}
    </button>
    {signIn.failure?.name === name && (compact
      ? <button type="button" className="link" onClick={desk.connections}>查看原因</button>
      : <span role="alert">{signIn.failure.message}</span>)}
  </span>
}

export function LoginNotice({ desk, name, members }: { desk: Desk; name: Runtime; members: string[] }) {
  const who = members.length <= 2 ? members.join("、") : members[0] + " 等 " + members.length + " 位成员"
  return <div className="note warning login-notice">
    {desk.signIn.pending === name ? "请在浏览器中完成登录。" : who + " 需要登录后才能回复。"}
    <Reconnect desk={desk} name={name} />
  </div>
}

function Details({ data, name }: { data: Workbench; name: Runtime }) {
  const check = data.runtimes[name]
  const model = suggestedModel(check)
  return (
    <details className="connection-details">
      <summary>连接详情</summary>
      {model && <p>新建成员默认使用 {modelLabel({ runtime: name, model }, data)}</p>}
      {name === "codex" ? <>
        <p>Spur 单独保存 Codex 的登录和会话。原生模式可联网、读写工作区和运行终端命令。</p>
        {check.checking_tools && <Busy>正在检查终端和 Python，已有模型可以使用</Busy>}
        {!!check.terminal.length && <p>受限模式的终端已通过只读{check.terminal.includes("write") && "、仅 outputs 可写"}和目录隔离检查。</p>}
        {check.python && <p>Python 3.12 已通过运行、目录隔离和本机连接限制检查。</p>}
        {check.terminal_error && <p className="warn-text">{check.terminal_error}</p>}
        {check.python_error && <p className="warn-text">{check.python_error}</p>}
      </> : <p>使用本机 Antigravity 账号，会话单独保存。原生模式使用 agy 的终端沙箱和自动审批，可联网与读写工作目录。受限模式关闭原生终端。</p>}
      <p className="hint">{check.version} {check.checked_at && "检查于 " + showTime(check.checked_at, true)}</p>
    </details>
  )
}

function connectionStatus(name: Runtime, check: Check) {
  if (check.checking) return "正在检测安装和登录状态…"
  if (check.state === "ready") return "已连接，" + check.models.length + " 个模型可用"
  if (check.state === "missing") return "未检测到命令行工具"
  if (check.state === "login") {
    if (name === "agy") return "已安装，尚未登录"
    return check.personal_signed_in ? "本机已登录，需为 Spur 单独授权" : "已安装，需为 Spur 登录一次"
  }
  if (check.state === "no_models") return "已登录，当前账号没有可用模型"
  return check.error?.replace(/^[\w/]+ 失败。/, "") || "连接未完成，请重新检查"
}

function ServiceRow({ data, name, signIn, setup }: Services & { name: Runtime; setup?: boolean }) {
  const check = data.runtimes[name]
  const login = signIn.pending === name
  const ready = check.state === "ready" && !!check.models.length
  const action = useAction()
  const status = login ? "请在浏览器中完成登录" : connectionStatus(name, check)
  const waiting = check.checking || login
  const icon = waiting ? <Busy /> : ready ? <CheckCircle2 size={20} />
    : check.state === "error" || check.state === "no_models" ? <CircleAlert size={20} /> : <CircleDashed size={20} />
  const retry = () => {
    signIn.clear()
    void action.run(() => api("/runtimes/" + name + "/check", "POST"))
  }
  return (
    <section className="service-row" aria-label={names[name]}>
      <div className="service-summary">
        <div className={"connection-mark" + (ready ? " connected" : "")} aria-hidden>{icon}</div>
        <div className="service-state">
          <h2>{names[name]}{name === "agy" && <span> (agy)</span>}</h2>
          <div aria-live="polite">{status}</div>
        </div>
        <div className="service-actions">
          {login ? <button className="quiet" onClick={signIn.cancel}>取消登录</button>
            : check.state === "missing" ?
              <a href={guides[name]} target="_blank" rel="noreferrer" aria-label={names[name] + " 安装指南"}>
                安装指南 <ExternalLink size={14} />
              </a>
            : !waiting && !ready && (check.state !== "error" || !setup) ?
              <button className="secondary" disabled={!!signIn.pending} onClick={() => signIn.login(name)}>
                {check.state === "login" ? name === "codex" ? "使用 ChatGPT 登录" : "使用 Google 登录" : "重新登录"}
              </button> : null}
          {!setup && !waiting && !check.checking_tools &&
            <button className="quiet" disabled={action.busy} onClick={retry} aria-label={"重新检查 " + names[name]}>
              <RefreshCw size={14} />重新检查
            </button>}
        </div>
      </div>
      {!setup && ready && <Details data={data} name={name} />}
      <ErrorNote message={action.error || (!ready && signIn.failure?.name === name ? signIn.failure.message : "")} />
    </section>
  )
}

export function FirstConnection({ data, signIn, skip, offline }: Services & { skip: () => void; offline: boolean }) {
  const action = useAction()
  const ready = providers.some(name => data.runtimes[name].state === "ready" && data.runtimes[name].models.length)
  const pending = providers.filter(name => {
    const check = data.runtimes[name]
    return !check.checking && !check.checking_tools && check.state !== "ready" && signIn.pending !== name
  })
  function retry() {
    signIn.clear()
    void action.run(() => Promise.all(pending.map(name => api("/runtimes/" + name + "/check", "POST"))))
  }
  function start() {
    void action.run(async () => {
      const saved = await api<Workbench>("/setup", "POST")
      await client.cancelQueries({ queryKey: ["state"] })
      client.setQueryData(["state"], saved)
    })
  }
  return (
    <main className="fill first-connection">
      <div className="connection-content">
        <header>
          <div>
            <h1>欢迎使用 Spur</h1>
            <p>连接任一 AI 服务，即可开始讨论。<br />Spur 会为研究主持、假设构想、证据溯源和反例评议四位成员选择模型。</p>
          </div>
          <Research />
        </header>
        <div className="service-list">
          {providers.map(name => <ServiceRow key={name} name={name} data={data} signIn={signIn} setup />)}
        </div>
        {offline ? <ErrorNote message="与本机后台的连接已断开。">
          <button className="link" onClick={() => client.invalidateQueries({ queryKey: ["state"] })}>重新连接</button>
        </ErrorNote> : <ErrorNote message={action.error} />}
        <footer>
          {pending.length > 0 && <button className="quiet" onClick={retry} disabled={action.busy || offline}>
            <RefreshCw size={15} />重新检测
          </button>}
          <div className="spacer" />
          {!ready && <button className="quiet" onClick={skip} disabled={action.busy}>稍后连接</button>}
          <button className="primary" onClick={start} disabled={offline || !ready || action.busy}>
            {action.busy && ready && <Busy />}开始使用
          </button>
        </footer>
      </div>
    </main>
  )
}

export function Connections({ desk, close }: { desk: Desk; close: () => void }) {
  return (
    <Dialog className="connections" title="运行连接" close={close}>
      <div className="dialog-body">
        {providers.map(name => <ServiceRow key={name} name={name} data={desk.data} signIn={desk.signIn} />)}
      </div>
    </Dialog>
  )
}
