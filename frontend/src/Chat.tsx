import { useQuery } from "@tanstack/react-query"
import { Fragment, useEffect, useLayoutEffect, useReducer, useRef, useState } from "react"
import {
  ArrowDown,
  ArrowUp,
  ChevronDown,
  ChevronRight,
  FolderOpen,
  History,
  LockKeyhole,
  PanelRight,
  Paperclip,
  Pencil,
  Plus,
  RotateCcw,
  Settings2,
  ShieldCheck,
  X,
} from "lucide-react"
import { Capabilities, WorkSummary } from "./WorkFields"
import { ExecutionPicker, TurnPicker } from "./EnginePicker"
import { Avatar } from "./Avatar"
import { LoginNotice } from "./Connections"
import {
  active,
  api,
  ApiError,
  forTurn,
  modelLabel,
  names,
  navigate,
  refresh,
  showTime,
  unavailable,
  useAction,
  type Conversation,
  type Draft,
  type Member,
  type Post,
  type Turn,
} from "./api"
import { AccessEditor, DownloadFile, MaterialLink } from "./Files"
import { Busy, Confirm, Dialog, ErrorNote, Icon, Start, type Desk } from "./shared"
import { Exchange, useTranscript } from "./Turn"
import { Notebook } from "./ResearchLog"
import { useMentions } from "./MaterialMentions"

type Props = { chat: Conversation; member: Member; desk: Desk; access: () => void; stale: boolean }

function Details({
  chat,
  member,
  desk,
  access,
  rename,
  reset,
  reveal,
}: Props & { rename: () => void; reset: () => void; reveal: (id: string) => void }) {
  const allowed = desk.data.materials.filter((m) => chat.materials.includes(m.id))
  const files = chat.turns.flatMap((t) => t.artifacts.map((file) => ({ file, turn: t }))).reverse()
  const session = chat.sessions.find((s) => s.id === chat.session_id)!
  return (
    <div className="details">
      <div className="detail-person">
        <button className="person-link" onClick={() => navigate("person", member.id)}>
          <Avatar color={member.color} size={42} />
          <span className="grow">
            <strong>{member.name}</strong>
            <span className="hint">{member.role}</span>
          </span>
          <ChevronRight size={16} />
        </button>
        <dl className="facts">
          <dt>运行时</dt>
          <dd>{names[chat.engine?.runtime || member.runtime]}</dd>
          <dt>对话模型</dt>
          <dd>{modelLabel(chat.engine || member, desk.data)}</dd>
          <dt>工作环境</dt>
          <dd>
            <WorkSummary data={desk.data} work={member} native={chat.native_tools} />
          </dd>
        </dl>
        {member.instructions && <details className="role-guidance">
          <summary>角色指令</summary>
          <p className="pre">{member.instructions}</p>
        </details>}
      </div>
      <section>
        <div className="line">
          <h3 className="grow">
            <ShieldCheck size={16} />
            已授权材料 <span>{chat.materials.length}</span>
          </h3>
          {!member.disabled && (
            <button className="link" onClick={access}>
              {allowed.length ? "管理" : "添加"}
            </button>
          )}
        </div>
        {allowed.length ? (
          allowed.map((f) => <MaterialLink key={f.id} file={f} desk={desk} />)
        ) : (
          <p className="hint">尚未授权材料库中的文件。</p>
        )}
        {chat.access.length > 1 && (
          <details className="access-log">
            <summary>
              <History size={14} />
              授权记录
              <ChevronDown size={14} />
            </summary>
            {chat.access
              .slice()
              .reverse()
              .map((a) => (
                <div key={a.revision}>
                  <strong>{a.reason}</strong>
                  <span className="hint">{showTime(a.created_at, true)}</span>
                  {a.materials.length ? (
                    a.materials.map((id) => {
                      const m = desk.data.materials.find((f) => f.id === id)
                      return (
                        m && (
                          <button className="link" key={id} onClick={() => desk.preview(id)}>
                            {m.name} · {m.sha256.slice(0, 8)}
                          </button>
                        )
                      )
                    })
                  ) : (
                    <p className="hint">无材料授权</p>
                  )}
                </div>
              ))}
          </details>
        )}
      </section>
      <section>
        <h3>
          <FolderOpen size={16} />
          交回文件 <span>{files.length}</span>
        </h3>
        {files.length ? (
          files.map(({ file, turn }) => (
            <div key={file.id}>
              <DownloadFile file={file} />
              <button className="file-origin link small" onClick={() => reveal(turn.id)}>
                {turn.session_id === session.id ? "查看来源" : "历史会话"}　{showTime(turn.updated_at, true)}
              </button>
            </div>
          ))
        ) : (
          <p className="hint">这段单聊还没有交回文件。</p>
        )}
      </section>
      <section className="options">
        <button onClick={rename}>
          <Pencil size={15} />
          重命名单聊
        </button>
        {!member.disabled && (
          <>
            <button onClick={() => desk.edit({ member: chat.member })}>
              <Settings2 size={15} />
              编辑成员
            </button>
            <button onClick={reset}>
              <RotateCcw size={15} />
              重新开始会话
            </button>
          </>
        )}
      </section>
    </div>
  )
}

function Composer({
  chat,
  member,
  desk,
  access,
  drafts,
  onChoiceChanged,
  quote,
  onQuoted,
  stale,
}: Props & {
  drafts: Map<string, Draft>
  onChoiceChanged: () => void
  quote?: Turn
  onQuoted: () => void
}) {
  const session = chat.session_id
  const [draft, setDraft] = useState<Draft>(() => drafts.get(session) || { body: "" })
  const action = useAction()
  const editor = useRef<HTMLTextAreaElement>(null)
  const selected = draft.quote && chat.turns.find((t) => t.id === draft.quote && t.session_id === session)
  const ahead = chat.turns.some((t) => t.session_id === session && active(t.status))
  const waiting = chat.turns.some((t) => t.session_id === session && ["blocked", "unknown"].includes(t.status))
  const canSend = draft.body.trim() && !action.busy && !stale
  const engine = draft.engine === undefined ? chat.engine : draft.engine
  const native = draft.native_tools ?? chat.native_tools
  const activeMember = forTurn(member, engine)
  const previous = chat.turns.findLast(t => t.session_id === session && t.sent_at)
  const check = desk.data.runtimes[activeMember.runtime]
  const issue = native ? check.error || !check.models.some(m => m.id === activeMember.model)
    : unavailable(activeMember, check, desk.data.runtimes.codex)
  const cleared = { body: "", engine, native_tools: native }

  function update(value: Draft) {
    drafts.set(session, value)
    setDraft(value)
    if (value.engine !== draft.engine || value.native_tools !== draft.native_tools) onChoiceChanged()
  }
  const mentions = useMentions({
    input: editor,
    files: desk.data.materials.filter((file) => chat.materials.includes(file.id)),
    skills: desk.data.skills.filter(s => member.skills.includes(s.id)),
    canRun: native || member.tools.includes("run_python"),
    body: draft.body,
    update: (body) => update({ ...draft, body }),
    locked: stale || action.busy || !!draft.unsure,
  })
  useLayoutEffect(() => {
    const input = editor.current
    if (!input) return
    input.style.height = "auto"
    input.style.height = Math.min(input.scrollHeight, 160) + "px"
  }, [draft.body])

  useLayoutEffect(() => {
    if (quote && quote.session_id === session && !draft.unsure) {
      update({ ...draft, quote: quote.id })
      editor.current?.focus()
      onQuoted()
    }
  }, [quote, session])
  useEffect(() => {
    if (draft.unsure && chat.turns.some((t) => t.id === draft.unsure?.id)) {
      update(cleared)
      action.setError("")
    }
  }, [chat.turns, draft.unsure])

  function send() {
    if (!canSend) return
    const post: Post = draft.unsure || {
      id: crypto.randomUUID().replaceAll("-", ""),
      revision: chat.revision,
      body: draft.body.trim(),
      quote_id: draft.quote,
      engine: engine ?? null,
      native_tools: native,
    }
    void action.run(
      async () => {
        try {
          await api("/chats/" + chat.id + "/messages", "POST", post)
        } catch (e) {
          if (e instanceof ApiError && e.status && e.status < 500) throw e
          update({ ...draft, unsure: post })
          throw new Error("未收到后台回执。用原请求重试不会重复投递。")
        }
      },
      () => {
        update(cleared)
        requestAnimationFrame(() => {
          // The user may already have moved to a source in the new message.
          if (document.activeElement === document.body) editor.current?.focus()
        })
      }
    )
  }

  return (
    <div className="compose-zone">
      <div className="compose-width">
        {member.disabled ? (
          <p className="warning note">
            成员已停用。
            <button className="link" onClick={() => navigate("person", member.id)}>
              查看成员
            </button>
          </p>
        ) : (
          <>
            <ErrorNote message={action.error} />
            {stale && <p className="note warning">授权或接收方已变化，正在重新核对。</p>}
            {check.state === "login" ? <LoginNotice desk={desk} name={activeMember.runtime} members={[member.name]} />
            : issue && !check.checking && !check.checking_tools && (
              <div className="note warning">
                连接未就绪，发送后会保留待办。
                <button className="link" onClick={desk.connections}>
                  检查连接
                </button>
              </div>
            )}
            <div className="composer">
              {mentions.menu}
              {selected && (
                <div className="quote">
                  <span className="ellipsis">引用　{selected.answer}</span>
                  <Icon
                    label="取消引用"
                    disabled={!!draft.unsure || action.busy}
                    onClick={() => update({ ...draft, quote: undefined })}
                  >
                    <X size={15} />
                  </Icon>
                </div>
              )}
              <textarea
                ref={editor}
                aria-label="消息内容"
                rows={1}
                maxLength={32000}
                placeholder={"发消息给" + member.name + "…"}
                value={draft.body}
                readOnly={action.busy || !!draft.unsure}
                {...mentions.field}
                onKeyDown={(e) => {
                  if (mentions.handleKey(e)) return
                  if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing && e.keyCode !== 229) {
                    e.preventDefault()
                    send()
                  }
                }}
              />
              <div className="turn-picker">
                <TurnPicker desk={desk} person={member} value={engine}
                  previous={previous?.engine?.runtime || (previous && chat.sessions.find(s => s.id === session)?.member.runtime)}
                  locked={stale || action.busy || !!draft.unsure}
                  onChange={engine => update({...draft,engine})} />
                <ExecutionPicker native={native} locked={stale || action.busy || !!draft.unsure}
                  set={native_tools => update({...draft,native_tools})} />
              </div>
              <div className="compose-bar">
                <button type="button" className="attach" disabled={action.busy || stale} onClick={access}>
                  <Paperclip size={16} />
                  {chat.materials.length ? "已授权 " + chat.materials.length + " 份" : "授权材料"}
                </button>
                {mentions.button}
                {mentions.skillButton}
                <div className="spacer" />
                {draft.unsure && (
                  <button
                    className="quiet small"
                    disabled={action.busy}
                    onClick={() => {
                      update({ body: "" })
                      action.setError("")
                    }}
                  >
                    放弃重试
                  </button>
                )}
                <button
                  className="primary send"
                  title={draft.unsure ? "用原请求重试" : "Enter 发送，Shift + Enter 换行"}
                  aria-label={draft.unsure ? "用原请求重试" : "发送消息"}
                  disabled={!canSend}
                  onClick={send}
                >
                  {action.busy ? <Busy /> : draft.unsure ? <RotateCcw size={18} /> : <ArrowUp size={20} />}
                </button>
              </div>
            </div>
            {native ? <span className="hint native-hint">联网搜索 · 读写本会话工作区 · 终端执行</span>
              : <Capabilities desk={desk} person={activeMember} count={chat.materials.length} route="chat" />}
            {(waiting || ahead) && <p className="caption" role="status">
              {waiting ? "前一轮待处理，新消息将排队。" : "工作进行中，新消息将按顺序排队。"}
            </p>}
          </>
        )}
      </div>
    </div>
  )
}

function Rename({ chat, close }: { chat: Conversation; close: () => void }) {
  const action = useAction()
  const [title, setTitle] = useState(chat.title)
  return (
    <Dialog close={close} busy={action.busy} title="重命名单聊" className="confirm">
      <form
        onSubmit={(e) => {
          e.preventDefault()
          void action.run(() => api("/chats/" + chat.id, "PATCH", { title }), close)
        }}
      >
        <div className="dialog-body">
          <label>
            单聊标题
            <input data-focus value={title} required maxLength={100} onChange={(e) => setTitle(e.target.value)} />
          </label>
          <ErrorNote message={action.error} />
        </div>
        <div className="actions">
          <button type="button" className="secondary" onClick={close}>
            取消
          </button>
          <button className="primary" disabled={action.busy || !title.trim()}>
            保存
          </button>
        </div>
      </form>
    </Dialog>
  )
}

function ChatView({ chat, desk, drafts, stale }: { chat: Conversation; desk: Desk; drafts: Map<string, Draft>; stale: boolean }) {
  const [wide, setWide] = useState(() => window.matchMedia("(min-width: 1180px)").matches)
  const [panel, setPanel] = useState(false)
  const [pop, setPop] = useState<"rename" | "access" | { reset: number }>()
  const [quote, setQuote] = useState<Turn>()
  const { scroller, stick, below, onScroll, latest: newMessages } = useTranscript()
  const latest = chat.turns.at(-1)
  const session = chat.sessions.find((s) => s.id === chat.session_id)!
  const member = { ...session.member, color: chat.member.color, runtime: chat.member.runtime, model: chat.member.model }
  // Keep the side panel in sync with the draft without re-rendering the
  // transcript on every keystroke.
  const [, onChoiceChanged] = useReducer(version => version + 1, 0)
  const draft = drafts.get(session.id)
  const engine = draft?.engine === undefined ? chat.engine : draft.engine
  const native = draft?.native_tools ?? chat.native_tools
  const activeMember = forTurn(member, engine)
  const sessionTurns = chat.turns.filter((t) => t.session_id === session.id)
  const access = () => !stale && setPop("access")
  const close = () => setPop(undefined)
  const shared = { chat, desk, member, access, stale }
  function reveal(id: string) {
    if (!wide) setPanel(false)
    requestAnimationFrame(() => {
      const article = document.getElementById("turn-" + id)
      article?.focus({ preventScroll: true })
      article?.scrollIntoView({ block: "center" })
    })
  }
  const details = (
    <Details
      {...shared}
      member={activeMember}
      chat={{ ...chat, engine, native_tools: native }}
      rename={() => setPop("rename")}
      reset={() => setPop({ reset: chat.revision })}
      reveal={reveal}
    />
  )
  useEffect(() => {
    const query = window.matchMedia("(min-width: 1180px)")
    function sync() {
      setWide(query.matches)
      if (!query.matches) setPanel(false)
    }
    query.addEventListener("change", sync)
    return () => query.removeEventListener("change", sync)
  }, [])
  useLayoutEffect(() => {
    const el = scroller.current!
    if (stick.current) el.scrollTop = el.scrollHeight
  }, [latest?.answer, latest?.status, latest?.id, latest?.events.length, chat.session_id, quote])
  return (
    <div className="thread">
      <div className="chat-head">
        <Avatar color={member.color} size={35} working={chat.turns.some((t) => active(t.status))} />
        <div className="grow">
          <div className="line">
            <h1 className="ellipsis">{member.name}</h1>
            <span className="privacy">
              <LockKeyhole size={12} />
              单聊
            </span>
          </div>
          <button className="chat-title" onClick={() => setPop("rename")} title="重命名单聊">
            <span className="ellipsis">{chat.title || "新单聊"}</span>
            <Pencil size={12} />
          </button>
        </div>
        <Notebook chat={chat} desk={desk} reveal={reveal} />
        {!member.disabled && <Start member={member} label="新单聊" className="secondary head-new" />}
        <Icon label="单聊资料" aria-pressed={panel} onClick={() => setPanel(!panel)}>
          <PanelRight size={19} />
        </Icon>
      </div>
      <div className="thread-body">
        <div className="chat">
          <div
            ref={scroller}
            className="transcript"
            tabIndex={0}
            aria-label="单聊消息"
            onScroll={onScroll}
          >
            <div className="transcript-width">
              {chat.turns.map((t, i) => {
                const s = chat.sessions.find((a) => a.id === t.session_id)!
                const prev = chat.turns[i - 1]
                return (
                  <Fragment key={t.id}>
                    {s.id !== prev?.session_id && (i > 0 || s.id !== session.id) && (
                      <div className="separator">
                        <span>{s.id === session.id ? s.reason + "，已开始新会话" : "历史会话，仅供回看"}</span>
                      </div>
                    )}
                    <Exchange turn={t} desk={desk} session={s} chat={chat} quote={setQuote} />
                  </Fragment>
                )
              })}
              {!sessionTurns.length &&
                !member.disabled &&
                (chat.turns.length ? (
                  <div className="restart-note">
                    <ShieldCheck size={17} />
                    <div>
                      <strong>{session.reason}</strong>
                      <p>下一条消息会开启新会话。旧消息和交回文件仅供你回看。</p>
                    </div>
                  </div>
                ) : (
                  <div className="chat-welcome">
                    <Avatar color={member.color} size={62} />
                    <h2>和{member.name}单聊</h2>
                    <p>{member.role}</p>
                    <button className="secondary" onClick={access}>
                      <Plus size={16} />
                      {chat.materials.length ? "管理授权材料" : "选择要分享的材料"}
                    </button>
                  </div>
                ))}
            </div>
          </div>
          {below && (
            <Icon label="回到最新消息" className="to-bottom" onClick={newMessages}>
              <ArrowDown size={17} />
            </Icon>
          )}
          <Composer
            key={session.id}
            {...shared}
            drafts={drafts}
            onChoiceChanged={onChoiceChanged}
            quote={quote}
            onQuoted={() => setQuote(undefined)}
          />
        </div>
        {wide && panel && (
          <aside className="context" aria-label="单聊资料">
            {details}
          </aside>
        )}
        {!wide && panel && (
          <Dialog className="drawer" title="单聊资料" close={() => setPanel(false)}>
            {details}
          </Dialog>
        )}
        {pop === "access" && <AccessEditor desk={desk} member={activeMember} chat={chat}
          native={native} stale={stale} close={close} />}
        {pop === "rename" && <Rename chat={chat} close={close} />}
        {typeof pop === "object" && (
          <Confirm
            title="重新开始会话？"
            label="确认重新开始"
            close={close}
            danger
            onConfirm={async () => {
              await api("/chats/" + chat.id + "/reset", "POST", { revision: pop.reset })
              setPanel(wide)
            }}
          >
            将取消排队并请求中断本轮工作。新会话沿用当前材料授权，旧消息和交回文件只供你回看。未发送的草稿会清空。
          </Confirm>
        )}
      </div>
    </div>
  )
}

export function ChatPage({ id, desk, drafts }: { id: string; desk: Desk; drafts: Map<string, Draft> }) {
  const query = useQuery({
    queryKey: ["chat", id],
    queryFn: () => api<Conversation>("/chats/" + id),
    refetchInterval: (q) => (q.state.data?.turns.some((t) => active(t.status)) ? 900 : 6000),
  })
  const listed = desk.data.chats.find((c) => c.id === id)
  const stale = !!query.data && !!listed && listed.revision > query.data.revision
  useEffect(() => {
    if (stale) void query.refetch({ cancelRefetch: false })
  }, [id, stale, listed?.revision])
  if (!query.data)
    return (
      <div className="center">
        {query.isError ? (
          <ErrorNote message={query.error.message}>
            <button className="link" onClick={() => query.refetch()}>
              重新加载
            </button>
          </ErrorNote>
        ) : (
          <Busy>打开单聊…</Busy>
        )}
      </div>
    )
  return (
    <>
      {query.isError && (
        <ErrorNote message={query.error.message}>
          <button className="link" onClick={() => refresh()}>
            重新连接
          </button>
        </ErrorNote>
      )}
      <ChatView key={id} desk={desk} chat={query.data} drafts={drafts} stale={stale} />
    </>
  )
}
