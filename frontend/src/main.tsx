import { lazy, StrictMode, Suspense, useEffect, useLayoutEffect, useRef, useState } from "react"
import { createRoot } from "react-dom/client"
import { QueryClientProvider, useQuery } from "@tanstack/react-query"
import {
  ArrowLeft,
  ChevronRight,
  CircleAlert,
  Menu,
  Plus,
} from "lucide-react"
import { Avatar } from "./Avatar"
import { Connections, FirstConnection, useSignIn } from "./Connections"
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
  names,
  newChat,
  readRoute,
  returnToHome,
  useAction,
  type Draft,
  type RoomDraft,
  type Workbench,
} from "./api"
import { Busy, Dialog, ErrorNote, Icon, type Desk, type Editor, type SourceLocation } from "./shared"
import "@fontsource-variable/manrope"
import "./style.css"
import "./chat.css"
import "./rooms.css"
import "./resources.css"
import { latestConversation, Mark, Navigation } from "./Navigation"
import { desktop } from "./desktop"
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
const Person = loadScreen(() => import("./Person").then(m => m.Person))
const Work = loadScreen(() => import("./Members").then(m => m.Work))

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
  const signIn = useSignIn()
  const [skipped, skipSetup] = useState(false)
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
      Object.values(q.state.data.runtimes).some((c) => c.checking || c.checking_tools)
        ? 1300
        : 6000,
  })
  // Enter the personal inbox once. A deep link or a refresh never changes the reader's place.
  const landed = useRef(false)
  const setup = state.data?.setup_required && !skipped
  useLayoutEffect(() => {
    if (!state.data || landed.current || setup) return
    landed.current = true
    if (location.hash) {
      if (!route) setRoute(readRoute())
      return
    }
    const hasProjects = state.data.rooms.some(r => r.kind === "project" && r.stage !== "archived")
    const latest = hasProjects ? "home" : latestConversation(state.data) ||
      (state.data.members.some(m => !m.disabled) ? "home" : undefined)
    if (latest) history.replaceState({}, "", "#" + latest)
    setRoute(readRoute())
    if (latest && latest !== "home" && window.matchMedia("(max-width: 900px)").matches) setDrawer(true)
  }, [state.data, route, setup])
  useEffect(() => {
    // A fresh hash entry has no state. Tag the initial entry too, so using
    // Back to revisit a deep link never treats Home as its origin.
    if (!history.state) history.replaceState({}, "")
    let homeSteps = history.state.homeSteps || 0
    function sync(event: HashChangeEvent) {
      const next = readRoute()
      // A member link can arrive before this window's next directory refresh.
      if (next.page === "person" && !client.getQueryData<Workbench>(["state"])?.members.some(m => m.id === next.id))
        void client.invalidateQueries({ queryKey: ["state"] })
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
  }, [route, setup])
  if (state.data && setup)
    return <>
      {desktop && <DesktopBar />}
      <FirstConnection data={state.data} signIn={signIn} offline={state.isError} skip={() => skipSetup(true)} />
    </>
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
    signIn,
    edit,
    connections: () => {
      if (data.setup_required && !editor) {
        landed.current = false
        skipSetup(false)
      } else connections(true)
    },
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
    person: "成员主页",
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
            <ChatPage key={route.id} id={route.id} anchor={route.post} desk={desk} drafts={drafts.current} />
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
