import { lazy, StrictMode, Suspense, useEffect, useLayoutEffect, useRef, useState } from "react"
import { createRoot } from "react-dom/client"
import { QueryClientProvider, useQuery } from "@tanstack/react-query"
import {
  Activity,
  Blocks,
  BookOpen,
  Cable,
  CheckCircle2,
  ChevronRight,
  CircleAlert,
  FileStack,
  Folders,
  Menu,
  MessageSquarePlus,
  PanelLeftClose,
  PanelLeftOpen,
  Plus,
  RefreshCw,
  UsersRound,
} from "lucide-react"
import { Avatar } from "./Avatar"
import { Resources } from "./Resources"
import { RoomsPage } from "./Rooms"
import { Library, Preview } from "./Files"
import { MemberEditor, Members, Person, Work } from "./Members"
import {
  active,
  api,
  client,
  goChat,
  goRoom,
  memberWorking,
  modelLabel,
  names,
  navigate,
  newChat,
  problem,
  readRoute,
  showTime,
  useAction,
  type Draft,
  type RoomDraft,
  type Route,
  type Runtime,
  type Workbench,
} from "./api"
import { Busy, Dialog, ErrorNote, Icon, type Desk, type Editor, type SourceLocation } from "./shared"
import "./style.css"
import "./chat.css"
import "./rooms.css"
import "./resources.css"

// Keep the conversation viewer and Markdown parser out of the first load.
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
const ChatPage = lazy(() =>
  import("./Chat").then((m) => ({ default: m.ChatPage })).catch(() => ({ default: ReloadPage }))
)
const RoomPage = lazy(() =>
  import("./Room").then((m) => ({ default: m.RoomPage })).catch(() => ({ default: ReloadPage }))
)

function Brand() {
  return (
    <span className="brand">
      <svg width="25" height="29" viewBox="0 0 25 29" aria-hidden>
        <path d="M4 25V16M12.5 25V10M21 25V4" stroke="currentColor" strokeWidth="5.5" strokeLinecap="round" />
      </svg>
      Spur<span>V2</span>
    </span>
  )
}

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
                      {check.error && (
                        <p>
                          在 V2 目录登录后，点击重新检查。<code>.\\Start-SpurV2.ps1 -Login</code>
                        </p>
                      )}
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

function Navigation({ desk, route, collapse }: { desk: Desk; route: Route; collapse?: () => void }) {
  const { members, chats, runtimes, rooms } = desk.data
  const recentRooms = rooms.filter((r) => r.stage !== "archived").slice(0, 6)
  const count =
    chats.filter((c) => problem(c.status) || active(c.status)).length +
    rooms.filter((r) => r.active || r.issues || r.pending).length
  const available = Object.values(runtimes).filter((r) => r.models.length).length
  const loading = Object.values(runtimes).some((r) => r.checking)
  const enabled = members.filter((m) => !m.disabled)
  return (
    <nav className="sidebar" aria-label="工作台导航">
      {collapse && (
        <div className="brand-line">
          <Brand />
          <Icon label="收起侧栏" onClick={collapse}>
            <PanelLeftClose size={18} />
          </Icon>
        </div>
      )}
      <button className="primary new-chat" onClick={desk.start}>
        <MessageSquarePlus size={17} />
        新建单聊
      </button>
      <div className="nav-links">
        <button
          aria-current={["members", "person"].includes(route.page) ? "page" : undefined}
          onClick={() => navigate("members")}
        >
          <UsersRound />
          我的成员
        </button>
        <button
          aria-current={route.page === "rooms" || route.page === "room" ? "page" : undefined}
          onClick={() => navigate("rooms")}
        >
          <Folders />
          课题与群聊
        </button>
        <button
          aria-current={route.page === "materials" ? "page" : undefined}
          onClick={() => navigate("materials")}
        >
          <FileStack />
          材料库
        </button>
        <button
          aria-current={route.page === "resources" ? "page" : undefined}
          onClick={() => navigate("resources")}
        >
          <Blocks />
          技能与工具
        </button>
        <button aria-current={route.page === "work" ? "page" : undefined} onClick={() => navigate("work")}>
          <Activity />
          后台工作{!!count && <span className="count">{count}</span>}
        </button>
      </div>
      <div className="nav-scroll">
        {!!recentRooms.length && (
          <>
            <div className="nav-label">
              最近协作
              <button className="quiet small" onClick={() => navigate("rooms")}>
                全部
              </button>
            </div>
            {recentRooms.map((r) => (
              <button
                className="recent"
                key={r.id}
                onClick={() => goRoom(r.id, r.review_needed ? "reports" : undefined)}
                aria-current={route.page === "room" && route.id === r.id ? "page" : undefined}
              >
                <span className="ellipsis">{r.title}</span>
                <span className="hint">
                  <span>
                    {r.kind === "project" ? "课题" : "群聊"} · {r.member_ids.length} 位成员
                  </span>
                  {r.stage === "paused" ? (
                    "已暂停"
                  ) : r.decisions || r.issues ? (
                    <span className="warn-text">{r.decisions ? "等你决定" : r.review_needed ? "待核对" : "待处理"}</span>
                  ) : r.active ? (
                    <span className="success">进行中</span>
                  ) : r.pending ? (
                    "待交回"
                  ) : (
                    showTime(r.latest)
                  )}
                </span>
              </button>
            ))}
          </>
        )}
        {!!enabled.length && (
          <>
            <div className="nav-label">
              成员
              <Icon label="添加成员" onClick={() => desk.edit({})}>
                <Plus size={15} />
              </Icon>
            </div>
            {enabled.map((m) => (
              <button
                className="nav-person"
                key={m.id}
                onClick={() => navigate("person", m.id)}
                aria-current={route.page === "person" && route.id === m.id ? "page" : undefined}
              >
                <Avatar color={m.color} size={29} working={memberWorking(desk.data, m.id)} />
                <span className="ellipsis">{m.name}</span>
                <span className="hint ellipsis">{m.role}</span>
              </button>
            ))}
          </>
        )}
        {chats.length > 0 && (
          <>
            <div className="nav-label">
              最近单聊
              <button className="quiet small" onClick={() => navigate("work")}>
                全部
              </button>
            </div>
            {chats.slice(0, 12).map((c) => {
              const m = members.find((m) => m.id === c.member_id)
              return (
                <button
                  key={c.id}
                  className="recent"
                  onClick={() => goChat(c.id)}
                  aria-current={route.page === "chat" && route.id === c.id ? "page" : undefined}
                >
                  <span className="ellipsis">{c.title || "新单聊"}</span>
                  <span className="hint">
                    <span className="ellipsis">{m?.name}</span>
                    {problem(c.status) ? (
                      <span className="warn-text">待处理</span>
                    ) : active(c.status) ? (
                      <span className="success">进行中</span>
                    ) : (
                      showTime(c.updated_at)
                    )}
                  </span>
                </button>
              )
            })}
          </>
        )}
      </div>
      <div className="nav-footer">
        <button onClick={desk.connections}>
          <Cable size={18} />
          运行连接
          <span className="hint">
            {loading ? (
              <Busy />
            ) : (
              <>
                <i className={available === 2 ? "ok" : ""} />
                {available}/2 可用
              </>
            )}
          </span>
        </button>
        <span className="local">
          <BookOpen size={14} />
          本机工作台，限用合成材料
        </span>
      </div>
    </nav>
  )
}

function App() {
  const [route, setRoute] = useState(readRoute)
  const [side, setSide] = useState(true)
  const [drawer, setDrawer] = useState(false)
  const [editor, edit] = useState<Editor>()
  const [links, connections] = useState(false)
  const [start, openStart] = useState(false)
  const [preview, showPreview] = useState<{ id: string; location?: SourceLocation }>()
  const drafts = useRef(new Map<string, Draft>())
  const roomDrafts = useRef(new Map<string, RoomDraft>())
  const main = useRef<HTMLElement>(null)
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
  useEffect(() => {
    function sync() {
      setRoute(readRoute())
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
  if (!state.data)
    return (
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
    )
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
    members: "成员管理",
    resources: "工作环境",
    materials: "材料库",
    work: "后台工作",
    person: "成员资料",
    chat: "单聊",
    rooms: "团队协作",
    room: "群聊",
  }[route.page]
  return (
    <div className={"shell" + (side ? "" : " collapsed")}>
      {side && (
        <div className="fixed-nav">
          <Navigation desk={desk} route={route} collapse={() => setSide(false)} />
        </div>
      )}
      <main
        ref={main}
        tabIndex={-1}
        className={"main " + (route.page === "chat" || route.page === "room" ? "in-chat" : "")}
      >
        <div className="top">
          <Icon className="mobile" label="打开导航" onClick={() => setDrawer(true)}>
            <Menu size={20} />
          </Icon>
          {!side && (
            <Icon className="desktop" label="展开侧栏" onClick={() => setSide(true)}>
              <PanelLeftOpen size={18} />
            </Icon>
          )}
          <h1>{title}</h1>
          <div className="spacer" />
          {!state.isError && (
            <button className="top-connection" onClick={desk.connections}>
              <i />
              本机后台
            </button>
          )}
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
              <Busy>正在加载对话…</Busy>
            </div>
          }
        >
          {route.page === "chat" && route.id ? (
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
        <Dialog className="drawer left" title={<Brand />} close={() => setDrawer(false)}>
          <div
            className="drawer-nav"
            onClick={(e) => {
              if ((e.target as Element).closest("button")) setDrawer(false)
            }}
          >
            <Navigation desk={desk} route={route} />
          </div>
        </Dialog>
      )}
      {start && <NewChat desk={desk} close={() => openStart(false)} />}
      {editor && <MemberEditor desk={desk} editor={editor} close={() => edit(undefined)} />}
      {links && <Connections desk={desk} close={() => connections(false)} />}
      {file && <Preview file={file} location={preview?.location} close={() => showPreview(undefined)} />}
    </div>
  )
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={client}>
      <App />
    </QueryClientProvider>
  </StrictMode>
)
