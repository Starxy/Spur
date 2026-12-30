import { lazy, StrictMode, Suspense, useEffect, useLayoutEffect, useRef, useState } from "react"
import { createRoot } from "react-dom/client"
import { QueryClientProvider, useQuery } from "@tanstack/react-query"
import {
  ArrowLeft,
  CheckCircle2,
  ChevronRight,
  CircleAlert,
  Menu,
  Plus,
  RefreshCw,
} from "lucide-react"
import { Avatar } from "./Avatar"
import { MemberEditor } from "./MemberEditor"
import { Resources } from "./Resources"
import { RoomsPage } from "./Rooms"
import { Home } from "./Home"
import { Library, Preview } from "./Files"
import {
  active,
  api,
  client,
  goChat,
  modelLabel,
  names,
  newChat,
  readRoute,
  returnToHome,
  showTime,
  useAction,
  type Draft,
  type RoomDraft,
  type Runtime,
  type Workbench,
} from "./api"
import { Busy, Dialog, ErrorNote, Icon, type Desk, type Editor, type SourceLocation } from "./shared"
import "@fontsource-variable/manrope"
import "./style.css"
import "./chat.css"
import "./rooms.css"
import "./resources.css"
import { latestConversation, Mark, Navigation } from "./Navigation"
import { desktop, local } from "./desktop"
import { DesktopBar } from "./DesktopBar"

if (desktop) document.documentElement.classList.add("app-window")

// Home needs neither the Markdown renderer nor the team records on first load.
function ReloadPage() {
  return (
    <div className="center">
      <ErrorNote message="页面资源暂时无法加载。请确认本机后台已启动。">
        <button className="link" onClick={() => location.reload()}>
          重新加载
        </button>
      </ErrorNote>
    </div>
  )
}
function loadScreen<P extends object>(load: () => Promise<React.ComponentType<P>>) {
  return lazy(() => load().then(component => ({ default: component })).catch(() => ({ default: ReloadPage })))
}
const ChatPage = loadScreen(() => import("./Chat").then(m => m.ChatPage))
const RoomPage = loadScreen(() => import("./Room").then(m => m.RoomPage))
const Members = loadScreen(() => import("./Members").then(m => m.Members))
const Person = loadScreen(() => import("./Members").then(m => m.Person))
const Work = loadScreen(() => import("./Members").then(m => m.Work))

function Connections({ desk, close }: { desk: Desk; close: () => void }) {
  const action = useAction()
  return (
    <Dialog className="connections" title="运行连接" close={close}>
      <div className="dialog-body">
        <p className="hint">本机后台连接所选软件。检查连接会核对模型和工作环境，不向模型发送消息。</p>
        {(["codex", "agy"] as Runtime[]).map((name) => {
          const check = desk.data.runtimes[name]
          const preferred = check.models.find((m) => m.default)
          return (
            <section key={name}>
              <div className="line">
                <h3 className="grow">{names[name]}</h3>
                <button
                  className="secondary small"
                  disabled={check.checking || action.busy}
                  onClick={() => action.run(() => api("/runtimes/" + name + "/check", "POST"))}
                >
                  {check.checking ? <Busy /> : <RefreshCw size={14} />}重新检查
                </button>
              </div>
              {check.checking ? (
                <Busy>正在检查…</Busy>
              ) : (
                <>
                  <ErrorNote message={check.error} />
                  {!check.error && (
                    <div className="line success">
                      <CheckCircle2 size={15} />
                      {check.models.length} 个模型可用
                      <span className="hint">{check.version}</span>
                    </div>
                  )}
                  {!check.error && (
                    <p className={preferred ? "hint" : "warn-text"}>
                      {preferred
                        ? "新建成员默认使用 " + modelLabel({ runtime: name, model: preferred.id }, desk.data)
                        : "默认模型不可用，新建成员时请手动选择。"}
                    </p>
                  )}
                  {name === "codex" ? (
                    <>
                      <p>使用 Spur 专用的登录和会话目录。个人 Codex 的聊天不会在这里接续。</p>
                      {check.terminal.length > 0 && (
                        <p className="line success">
                          <CheckCircle2 size={15} />
                          只读{check.terminal.includes("write") && "、仅 outputs 可写"}及相邻目录访问限制已通过检查
                        </p>
                      )}
                      {check.python && (
                        <p className="line success">
                          <CheckCircle2 size={15} />
                          Python 3.12 已通过运行、目录隔离和本机连接限制检查
                        </p>
                      )}
                      {check.python_error && <p className="warning note">{check.python_error}</p>}
                      {check.terminal_error && <p className="warning note">{check.terminal_error}</p>}
                      {check.error && (desktop ? (
                        <button
                          className="secondary small"
                          disabled={action.busy}
                          onClick={() => action.run(async () => {
                            if (desktop && await local(desktop.loginCodex()))
                              await api("/runtimes/codex/check", "POST")
                          })}
                        >
                          登录 Spur 专用 Codex
                        </button>
                      ) : (
                        <p>
                          在 V2 目录登录后，点击重新检查。<code>.\\Start-SpurV2.ps1 -Login</code>
                        </p>
                      ))}
                    </>
                  ) : (
                    <p>
                      按会话分配独立目录，使用本机 Antigravity 登录。原生终端关闭。运行 Python 需要另行授权，并使用
                      Spur 专用 Codex 沙箱。
                    </p>
                  )}
                  {check.checked_at && <span className="hint">检查于 {showTime(check.checked_at, true)}</span>}
                </>
              )}
            </section>
          )
        })}
        <ErrorNote message={action.error} />
        <p className="hint">仅供本机单人使用。请使用合成材料，消息和获准内容可能发送给对应的模型服务。</p>
      </div>
    </Dialog>
  )
}

function NewChat({ desk, close }: { desk: Desk; close: () => void }) {
  const action = useAction()
  return (
    <Dialog title="选择单聊成员" close={close} busy={action.busy}>
      <div className="dialog-body">
        {desk.data.members
          .filter((m) => !m.disabled)
          .map((m) => (
            <button
              key={m.id}
              className="list-row"
              disabled={action.busy}
              onClick={() =>
                action.run(
                  () => newChat(m.id),
                  (chat) => {
                    close()
                    goChat(chat.id)
                  }
                )
              }
            >
              <Avatar color={m.color} size={38} />
              <span className="grow">
                <strong>{m.name}</strong>
                <span className="hint">{m.role}</span>
              </span>
              {names[m.runtime]}
              <ChevronRight size={16} />
            </button>
          ))}
        <button
          className="link new-member"
          onClick={() => {
            close()
            desk.edit({})
          }}
        >
          <Plus size={16} />
          创建成员
        </button>
        <ErrorNote message={action.error} />
      </div>
    </Dialog>
  )
}

function App() {
  const [route, setRoute] = useState(() => location.hash ? readRoute() : undefined)
  const [side, setSide] = useState(true)
  const [drawer, setDrawer] = useState(false)
  const [editor, edit] = useState<Editor>()
  const [links, connections] = useState(false)
  const [start, openStart] = useState(false)
  const [preview, showPreview] = useState<{ id: string; location?: SourceLocation }>()
  const drafts = useRef(new Map<string, Draft>())
  const roomDrafts = useRef(new Map<string, RoomDraft>())
  const main = useRef<HTMLElement>(null)
  useEffect(() => desktop?.onReconnect(() => void client.invalidateQueries()), [])
  const state = useQuery({
    queryKey: ["state"],
    queryFn: () => api<Workbench>("/state"),
    refetchInterval: (q) =>
      !q.state.data ||
      q.state.data.chats.some((c) => active(c.status)) ||
      q.state.data.rooms.some((r) => r.active) ||
      Object.values(q.state.data.runtimes).some((c) => c.checking)
        ? 1300
        : 6000,
  })
  // Enter the personal inbox once. A deep link or a refresh never changes the reader's place.
  const landed = useRef(false)
  useLayoutEffect(() => {
    if (!state.data || landed.current) return
    landed.current = true
    if (location.hash) {
      if (!route) setRoute(readRoute())
      return
    }
    const hasProjects = state.data.rooms.some(r => r.kind === "project" && r.stage !== "archived")
    const latest = hasProjects ? "home" : latestConversation(state.data)
    if (latest) history.replaceState({}, "", "#" + latest)
    setRoute(readRoute())
    if (latest && !hasProjects && window.matchMedia("(max-width: 900px)").matches) setDrawer(true)
  }, [state.data, route])
  useEffect(() => {
    // A fresh hash entry has no state. Tag the initial entry too, so using
    // Back to revisit a deep link never treats Home as its origin.
    if (!history.state) history.replaceState({}, "")
    let homeSteps = history.state.homeSteps || 0
    function sync(event: HashChangeEvent) {
      const next = readRoute()
      if (next.page === "room" && !history.state) {
        const from = new URL(event.oldURL).hash
        const sameRoom = from.startsWith("#room/" + next.id)
        history.replaceState({ homeSteps: from === "#home" ? 1 : sameRoom && homeSteps ? homeSteps + 1 : 0 }, "")
      }
      homeSteps = history.state?.homeSteps || 0
      setRoute(next)
      setDrawer(false)
      edit(undefined)
      connections(false)
      openStart(false)
      showPreview(undefined)
    }
    window.addEventListener("hashchange", sync)
    return () => window.removeEventListener("hashchange", sync)
  }, [])
  useLayoutEffect(() => {
    main.current?.focus({ preventScroll: true })
  }, [route])
  if (!state.data || !route)
    return <>
      {desktop && <DesktopBar />}
      <div className="center fill">
        {state.isError ? (
          <ErrorNote message={state.error.message}>
            <button className="link" onClick={() => state.refetch()}>
              重新连接
            </button>
          </ErrorNote>
        ) : (
          <Busy>打开工作台…</Busy>
        )}
      </div>
    </>
  const data = state.data
  const desk: Desk = {
    data,
    edit,
    connections: () => connections(true),
    preview: (id, location) => showPreview({ id, location }),
    start: () => {
      if (!data.members.some((m) => !m.disabled)) edit({})
      else openStart(true)
    },
  }
  const chosen = data.members.find((m) => m.id === route.id)
  const file = data.materials.find((f) => f.id === preview?.id)
  const title = {
    home: "工作台",
    members: "我的成员",
    resources: "技能与工具",
    materials: "材料库",
    work: "后台工作",
    person: "成员资料",
    chat: "单聊",
    rooms: "课题与群聊",
    room: "群聊",
  }[route.page]
  return <>
    {desktop && <DesktopBar desk={desk} />}
    <div className={"shell" + (side ? "" : " collapsed")}>
      <div className="fixed-nav">
        <Navigation desk={desk} route={route} collapsed={!side} toggle={() => setSide(!side)} />
      </div>
      <main
        ref={main}
        tabIndex={-1}
        className={"main " + (route.page === "chat" || route.page === "room" ? "in-chat" : "")}
      >
        <div className="top">
          {route.page === "room" && history.state?.homeSteps ? (
            <Icon className="mobile" label="返回工作台" onClick={returnToHome}><ArrowLeft size={21} /></Icon>
          ) : (
            <Icon className="mobile" label="打开导航" onClick={() => setDrawer(true)}><Menu size={20} /></Icon>
          )}
          <h1>{title}</h1>
          <div className="spacer" />
        </div>
        {state.isError && (
          <div className="offline" role="alert">
            <CircleAlert size={16} />
            与本机后台的连接已断开
            <button className="link" onClick={() => state.refetch()}>
              重新连接
            </button>
          </div>
        )}
        <Suspense
          fallback={
            <div className="center">
              <Busy>正在打开…</Busy>
            </div>
          }
        >
          {route.page === "home" ? (
            <Home desk={desk} />
          ) : route.page === "chat" && route.id ? (
            <ChatPage key={route.id} id={route.id} desk={desk} drafts={drafts.current} />
          ) : route.page === "rooms" ? (
            <RoomsPage desk={desk} />
          ) : route.page === "room" && route.id ? (
            <RoomPage key={route.id} id={route.id} route={route} desk={desk} drafts={roomDrafts.current} />
          ) : route.page === "person" && chosen ? (
            <Person key={chosen.id} desk={desk} m={chosen} />
          ) : route.page === "resources" ? (
            <Resources desk={desk} />
          ) : route.page === "materials" ? (
            <Library desk={desk} />
          ) : route.page === "work" ? (
            <Work desk={desk} />
          ) : (
            <Members desk={desk} />
          )}
        </Suspense>
      </main>
      {drawer && (
        <Dialog className="drawer left" title={<span className="brand"><Mark />Spur</span>} close={() => setDrawer(false)}>
          <Navigation desk={desk} route={route} close={() => setDrawer(false)} />
        </Dialog>
      )}
      {start && <NewChat desk={desk} close={() => openStart(false)} />}
      {editor && <MemberEditor desk={desk} editor={editor} close={() => edit(undefined)} />}
      {links && <Connections desk={desk} close={() => connections(false)} />}
      {file && <Preview file={file} location={preview?.location} close={() => showPreview(undefined)} />}
    </div>
  </>
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={client}>
      <App />
    </QueryClientProvider>
  </StrictMode>
)
