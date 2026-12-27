import { useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent } from "react"
import {
  ArrowUp, ArrowUpRight, AtSign, Check, ChevronDown, CirclePlus, ClipboardList,
  FileText, GitMerge, Info, ListTree, MessagesSquare, NotebookPen, Reply as ReplyIcon, X,
} from "lucide-react"
import { Avatar } from "./Avatar"
import { Busy, Dialog, modelDestination } from "../shared"
import { makeCard, type Editor } from "./Editors"
import {
  agentFor, busy, mentions, type Answer, type Message, type Navigate, type Post, type Route, type Save, type Study,
} from "./model.mts"

const states = {
  queued: "等待模型", running: "正在回答", unknown: "回执待核实，未自动重发。",
  unavailable: "模型未就绪。请检查服务和凭据。", invalid: "回复格式无效，未记为研究结果。",
  rejected: "模型未受理这次提问。", withheld: "课题版本或权限有变化，已停止本次答复。",
  done: "",
}

function stamp(at: string) {
  const d = new Date(at)
  const hour = d.toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit", hour12: false })
  return d.toDateString() === new Date().toDateString() ? hour : d.getMonth() + 1 + "/" + d.getDate() + " " + hour
}

type Base = {
  study: Study; path: Route; navigate: Navigate; save: Save; edit: (editor: Editor) => void
  follow: (message: Message, author?: Answer) => void
}
type Quote = Pick<Post, "replyTo" | "replyAgent">
export type Draft = { mode: Post["mode"]; text: string; quote?: Quote; unsure?: Post }

function quoteText(study: Study, quote: Quote) {
  const original = study.messages.find(m => m.id === quote.replyTo)
  const answers = original?.answers.filter(a => !quote.replyAgent || quote.replyAgent === a.agentId)
  if (!answers?.length) return "之前的答复"
  if (answers.length > 1) return answers.map(a => a.name).join("、") + "的答复"
  return answers[0].name + " · " + answers[0].text
}

type Props = Base & {
  draft?: Draft; conversation: string; drafts: Map<string, Draft>; inert: boolean
  posted: (post: Post) => Promise<boolean>; pending: boolean; blocked: boolean
  resize: (width?: number) => void
}

function Divider({ resize }: Pick<Props, "resize">) {
  const handle = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(350)
  useLayoutEffect(() => {
    const panel = handle.current!.parentElement!
    const observer = new ResizeObserver(() => setWidth(panel.offsetWidth))
    observer.observe(panel)
    return () => observer.disconnect()
  }, [])
  const change = (px: number) => resize(Math.min(640, Math.max(300, Math.round(px))))
  return <div ref={handle} className="rs-divider" role="separator" aria-label="调整讨论区宽度" tabIndex={0}
    aria-valuenow={width} aria-valuemin={300} aria-valuemax={640} aria-orientation="vertical"
    title="拖动调整宽度，双击恢复" onDoubleClick={() => resize()}
    onPointerDown={e => { if (e.button === 0) e.currentTarget.setPointerCapture(e.pointerId) }}
    onPointerMove={e => {
      if (e.currentTarget.hasPointerCapture(e.pointerId)) change(window.innerWidth - e.clientX)
    }}
    onKeyDown={e => {
      if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
        e.preventDefault()
        change(width + (e.key === "ArrowLeft" ? 32 : -32))
      }
      if (e.key === "Enter") resize()
    }}/>
}

function Proposal({ study, message, save, answer }: Pick<Base, "study" | "save"> & { message: Message; answer: Answer }) {
  const items = answer.tasks ?? []
  const [chosen, setChosen] = useState(() => items.map((_, i) => i).filter(i => !message.adopted.includes(i)))
  const [saving, setSaving] = useState(false)
  const pending = chosen.filter(i => !message.adopted.includes(i))
  const all = items.length === message.adopted.length
  return <div className="rs-proposal">
    <b><ClipboardList size={15}/>分工建议</b>
    {items.map((task, i) => {
      const done = message.adopted.includes(i)
      return <label key={i}><input type="checkbox" aria-label={task.title} disabled={done || saving}
        checked={done || pending.includes(i)}
        onChange={e => setChosen(e.target.checked ? [...pending, i] : pending.filter(j => j !== i))}/>
        <span>{task.title}<small>{agentFor(study, task.owner)?.name ?? "我"} · {done ? "已加入看板" : task.detail}</small></span>
      </label>
    })}
    {all ? <span className="rs-added"><Check size={14}/>已加入看板</span> :
      <button className="primary" disabled={saving || !pending.length} onClick={async () => {
        setSaving(true)
        await save({ type: "adopt", message: message.id, indices: pending })
        setSaving(false)
      }}>确认加入看板（{pending.length}）</button>}
  </div>
}

function Reply({ answer: a, message, ...props }: Base & { answer: Answer; message: Message }) {
  const [show, setShow] = useState(false)
  const report = props.study.reports.find(r => r.taskId === message.taskId)
  return <div className="rs-reply">
    <Avatar color={a.avatar} size={33} working={busy(a)}/>
    <div>
      <div className="rs-sender"><b>{a.name}</b><span>{a.role}</span><time>{a.at && stamp(a.at)}</time></div>
      {busy(a) ? <Busy>{states[a.status]}</Busy> : a.status !== "done" ?
        <p className="rs-reply-error">{states[a.status]}</p> : <>
          <p className="rs-message-body">{a.text}</p>
          {a.tasks && <Proposal {...props} answer={a} message={message}/>}
        </>}
      {!busy(a) && <div className="rs-turn-actions">
        {a.status === "done" && <button aria-label={"追问" + a.name} onClick={() => props.follow(message, a)}>
          <ReplyIcon size={13}/>追问</button>}
        {a.status === "done" && !a.tasks && <button onClick={() => props.edit({
          type: "card", value: makeCard({ title: message.text.slice(0, 70), detail: a.text?.slice(0, 3500) ?? "",
            owner: a.agentId, source: message.id, sourceAgent: a.agentId, taskId: message.taskId }),
        })}><CirclePlus size={13}/>转为任务</button>}
        <button onClick={() => setShow(true)} aria-label={a.name + "的答复来源"} title="答复来源"><Info size={13}/>来源</button>
      </div>}
    </div>
    {show && <Dialog title="答复来源" close={() => setShow(false)}>
      <p>{a.name} · {a.role}</p>
      <dl><dt>模型</dt><dd>{a.model}</dd><dt>操作号</dt><dd>{a.operationId}</dd>
        <dt>模型请求</dt><dd>{a.requests ?? "待核实"}</dd>
        <dt>用量</dt><dd>输入 {a.inputTokens ?? "未知"}，输出 {a.outputTokens ?? "未知"} token</dd>
        <dt>看板版本</dt><dd>{message.revision}</dd>
        {message.taskId && <><dt>核查任务</dt><dd>{message.taskId}</dd></>}
        {report && <><dt>报告编号</dt><dd>{report.reportId}</dd>
          <dt>结果导出版本</dt><dd>{report.inputs.predictions}</dd>
          {report.judgmentId && <><dt>原判断编号</dt><dd>{report.judgmentId}</dd></>}</>}
      </dl>
      <p className="rs-disclosure">各角色使用同一模型，意见不能视为独立复核。没有访问文件、调用工具或提交计算。</p>
    </Dialog>}
  </div>
}

function Turn({ message, ...props }: Base & { message: Message }) {
  const { study, navigate } = props
  const focus = study.cards.find(c => c.id === message.cardId)
  const evidence = study.reports.find(r => r.taskId === message.taskId)
  const lead = agentFor(study, "lead")!
  return <article className="rs-turn" id={"turn-" + message.id}>
    <div className="rs-user-line">
      <div><span>{message.mode === "note" ? "我的笔记" : "我"}</span><time>{stamp(message.at)}</time></div>
      {(focus || message.taskId) && <button className="rs-context-link" onClick={() => navigate(focus
        ? { card: focus.id, report: undefined } : { report: message.taskId ?? undefined, card: undefined })}>
        <FileText size={12}/>{focus?.title ?? (evidence ? evidence.covered + "/" + evidence.expected + " 核查报告" : "关联报告")}<ArrowUpRight size={12}/></button>}
      {message.replyTo && <button className="rs-quoted" onClick={() =>
        document.getElementById("turn-" + message.replyTo)?.scrollIntoView({ block: "center" })}>
        <ReplyIcon size={12}/><span>{quoteText(study, message)}</span></button>}
      <p className="rs-message-body">{message.text}</p>
      {message.mode === "note" && <button className="rs-note-link" onClick={() => props.edit({
        type: "card", value: makeCard({ title: message.text.slice(0, 60), detail: message.text, source: message.id, taskId: message.taskId }),
      })}>转为任务</button>}
    </div>
    {message.answers.map(a => <Reply {...props} key={a.operationId} answer={a} message={message}/>)}
    {message.answers.length > 1 && message.answers.every(a => a.status === "done") &&
      <button className="rs-convene" onClick={() => props.follow(message)}>
        <GitMerge size={14}/>请{lead.name}归纳分歧
      </button>}
  </article>
}

export function Chat(props: Props) {
  const { study, path, navigate, draft, posted, pending, conversation, drafts } = props
  const direct = path.direct ? agentFor(study, path.direct) : undefined
  const card = study.cards.find(c => c.id === path.card)
  const reportId = path.report ?? card?.taskId ?? null
  const report = study.reports.find(r => r.taskId === reportId)
  const channel = direct?.id ?? "team"
  const [text, setText] = useState(() => drafts.get(conversation)?.text ?? "")
  const [quote, setQuote] = useState<Quote | undefined>(() => drafts.get(conversation)?.quote)
  const [mode, setMode] = useState<Post["mode"]>(() => drafts.get(conversation)?.mode ?? "chat")
  const [picker, setPicker] = useState(false)
  const [info, setInfo] = useState(false)
  const [menu, setMenu] = useState(false)
  const [warning, setWarning] = useState("")
  const [unsure, setUnsure] = useState<Post | undefined>(() => drafts.get(conversation)?.unsure)
  const input = useRef<HTMLTextAreaElement>(null)
  const rooms = useRef<HTMLButtonElement>(null)
  const feed = useRef<HTMLDivElement>(null)
  const shouldFollow = useRef(true)
  const messages = study.messages.filter(m => m.channel === channel &&
    (card ? m.cardId === card.id && m.taskId === reportId : !reportId || m.taskId === reportId))
  const total = messages.reduce((n, m) => n + m.answers.filter(a => !busy(a)).length, messages.length)
  const suggested = direct ?? agentFor(study, "lead")!
  const trigger = text.match(/(?<![a-zA-Z0-9._%+-])@([\p{L}\p{N}_-]*)$/u)
  const parsed = mentions(text, study.agents.map(a => a.name))
  const named = parsed.named.map(name => study.agents.find(a => a.name === name)!)
  const recipients = mode === "note" ? [] : mode === "plan" ? [agentFor(study, "lead")!] :
    direct || !named.length ? [suggested] : named
  const choices = study.agents.filter(a => !trigger || a.name.startsWith(trigger[1]))
  const unavailable = props.blocked || !!path.card && !card || !!path.direct && !direct
  const ready = !pending && !!text.trim() && !card?.archived && !unavailable
  useLayoutEffect(() => {
    // Keep unsent work only in this signed-in tab, never in browser storage.
    if (text || quote || unsure) drafts.set(conversation, { text, mode, quote, unsure })
    else drafts.delete(conversation)
  }, [conversation, drafts, text, mode, quote, unsure])
  useEffect(() => {
    if (draft) {
      setText(draft.text)
      setMode(draft.mode)
      setQuote(draft.quote)
      setUnsure(undefined)
      setWarning("")
      setPicker(false)
      input.current?.focus()
    }
  }, [draft])
  useLayoutEffect(() => {
    const node = feed.current
    if (node && shouldFollow.current) node.scrollTop = node.scrollHeight
  }, [total, messages.length, messages.at(-1)?.id])
  useLayoutEffect(() => {
    const node = feed.current
    if (!node) return
    // A mobile tab can be hidden when a reply arrives. Preserve a reader's scrolled-up position.
    const observer = new ResizeObserver(() => {
      if (shouldFollow.current && node.clientHeight) node.scrollTop = node.scrollHeight
    })
    observer.observe(node)
    return () => observer.disconnect()
  }, [unavailable])
  function suggest(value: string, mode: Post["mode"] = "chat") {
    setText(value)
    setMode(mode)
    if (mode === "note") setQuote(undefined)
    setMenu(false)
    setPicker(false)
    setWarning("")
    input.current?.focus()
  }
  function mention(name: string) {
    const without = trigger ? text.slice(0, text.lastIndexOf("@")) : text
    suggest((without.trimEnd() ? without.trimEnd() + " " : "") + "@" + name + " ")
  }
  function keys(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.nativeEvent.isComposing) return
    if (e.key === "Escape") setPicker(false)
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault()
      if (picker && !direct && mode === "chat" && choices.length) mention(choices[0].name)
      else if (ready) void submit()
    }
  }
  async function submit() {
    if (!ready) return
    if (recipients.length > 4) return setWarning("每条消息最多邀请四位成员。")
    if (mode === "chat" && !direct && parsed.unknown.length) {
      return setWarning("有未识别的名字，请从 @ 列表选择成员。")
    }
    if (mode === "chat" && !direct && !parsed.question) {
      return setWarning("请补充要讨论的问题。")
    }
    const post: Post = unsure ?? {
      id: crypto.randomUUID(), text: text.trim(), agents: recipients.map(a => a.id),
      cardId: card?.id ?? null, taskId: reportId, revision: study.revision, channel, mode, ...quote,
    }
    setWarning("")
    setPicker(false)
    shouldFollow.current = true
    if (await posted(post)) {
      drafts.delete(conversation)
      setText("")
      setQuote(undefined)
      setUnsure(undefined)
      setMode("chat")
    } else {
      drafts.set(conversation, { text, mode, quote, unsure: post })
      setUnsure(post)
    }
  }
  if (unavailable) return <aside className="rs-chat" aria-label="研究讨论" inert={props.inert}>
    <div className="rs-chat-title"><MessagesSquare size={19}/><b>研究讨论</b></div>
    <div className="rs-empty">当前讨论对象不可用。<br/>
      <button className="link" onClick={() => navigate({ card: undefined, direct: undefined, report: undefined })}>返回团队讨论</button>
    </div><div className="spacer"/>
    <div className="rs-composer-wrap"><div className="rs-composer"><textarea disabled aria-label="讨论内容" /></div></div>
  </aside>
  const title = direct ? direct.name : "团队讨论"
  const context = card ? card.title : report ? report.covered + "/" + report.expected + " · " + report.question
    : reportId ? "当前报告" : ""
  const prompts = direct ? ["你能为这个课题做什么？", "你认为最需要补证据的地方在哪里？"] :
    reportId ? ["@小数 这份报告能确定什么，还缺什么依据？", "@方差 哪些结论现在还不能下？"] :
    card ? ["这项任务的验收条件怎么定？", "有哪些可能的反例？"] :
    study.starters ?? ["先梳理一下目前最关键的问题", "哪些证据能推翻我们的假设？"]
  return <aside className="rs-chat" aria-label="研究讨论" inert={props.inert}>
    <Divider resize={props.resize}/>
    <div className="rs-chat-title" onBlur={e => {
      if (!e.currentTarget.contains(e.relatedTarget)) setMenu(false)
    }} onKeyDown={e => {
      if (e.key === "Escape" && menu) { setMenu(false); rooms.current?.focus() }
    }}>
      {direct ? <Avatar color={direct.avatar} size={30}/> : <MessagesSquare size={19}/>}
      <button className="rs-rooms" ref={rooms} onClick={() => setMenu(!menu)} aria-expanded={menu}>
        <b>{title}</b><ChevronDown size={14}/></button>
      <span className="spacer"/>
      {direct ? <button className="rs-plain" onClick={() => navigate({ direct: undefined })}>回到群聊</button> :
        <button className="rs-team-stack" onClick={() => setMenu(!menu)} aria-label="选择对话" aria-expanded={menu}>
          {study.agents.slice(0, 3).map(a => <Avatar key={a.id} color={a.avatar} size={24}/>)}<span>+{study.agents.length - 3}</span>
        </button>}
      <button className="rs-icon" aria-label="讨论范围" title="讨论范围" onClick={() => setInfo(true)}><Info size={16}/></button>
      {menu && <div className="rs-pop rs-rooms-list">
        <button onClick={() => { setMenu(false); navigate({ direct: undefined }) }}><MessagesSquare size={17}/>团队讨论</button>
        {study.agents.map(a => <button key={a.id} onClick={() => { setMenu(false); navigate({ direct: a.id }) }}>
          <Avatar color={a.avatar} size={25}/>{a.name}<small>{a.role}</small></button>)}
      </div>}
    </div>
    {!!context && <div className="rs-chat-context">
      <FileText size={15}/><span title={context}>{context}</span>
      <button className="rs-icon" title="回到全部讨论" aria-label="回到全部讨论" onClick={() => navigate({ card: undefined, report: undefined })}><X size={15}/></button>
    </div>}
    <div ref={feed} className="rs-feed" role="log" aria-label="讨论记录"
      onScroll={e => { const n = e.currentTarget; shouldFollow.current = n.scrollHeight - n.scrollTop - n.clientHeight < 80 }}>
      {!messages.length && <div className="rs-welcome">
        <div>{(direct ? [direct] : study.agents.slice(0, 3)).map(a => <Avatar key={a.id} color={a.avatar} size={51}/>)}</div>
        <h2>{direct ? "和" + direct.name + "单独讨论" : context ? "围绕当前" + (card ? "任务" : "报告") + "讨论" : "和课题组聊聊"}</h2>
        <p>{direct ? direct.instructions : "默认由" + suggested.name + "接话。输入 @ 邀请一位或多位成员，听听不同意见。"}</p>
        {prompts.map(p => <button key={p} onClick={() => suggest(p.replace("@小数", "@" + agentFor(study, "data")!.name)
          .replace("@方差", "@" + agentFor(study, "stats")!.name))}>{p.replace(/^@\S+ /, "")}<ArrowUpRight size={14}/></button>)}
      </div>}
      {messages.map(m => <Turn {...props} message={m} key={m.id}/>)}
    </div>
    <div className="rs-composer-wrap">
      {(warning || unsure) && <div className="rs-chat-warn" role="alert">{warning || "消息未确认，可按原请求重试。"}
        {unsure && <button className="link" onClick={() => setUnsure(undefined)}>修改草稿</button>}</div>}
      <div className="rs-composer">
        {(picker && !direct && mode === "chat") && <div className="rs-pop rs-picker">
          {choices.map(a => <button key={a.id} onClick={() => mention(a.name)}><Avatar color={a.avatar} size={25}/>{a.name}<small>{a.role}</small></button>)}
          {!choices.length && <small>没有找到这个成员</small>}
          <button className="rs-picker-close" onClick={() => setPicker(false)}>关闭点名</button>
        </div>}
        {mode !== "chat" && <button className="rs-mode" aria-label="切回普通提问" disabled={pending || !!unsure} onClick={() => setMode("chat")}>
          {mode === "plan" ? "负责人拆解任务" : "只记笔记"}<X size={13}/></button>}
        {quote && <div className="rs-quoting"><ReplyIcon size={13}/><span>{quoteText(study, quote)}</span>
          <button className="rs-icon" disabled={!!unsure} aria-label="取消引用" onClick={() => setQuote(undefined)}><X size={13}/></button>
        </div>}
        <textarea aria-label="讨论内容" ref={input} value={text} maxLength={2000} rows={2}
          disabled={pending || !!unsure || card?.archived} onKeyDown={keys}
          placeholder={card?.archived ? "恢复任务后可继续讨论" : mode === "note" ? "写下研究记录，不调用模型" :
            direct ? "给" + direct.name + "发消息…" : "输入问题，@ 点名智能体…"}
          onChange={e => {
            setText(e.target.value)
            setWarning("")
            const partial = e.target.value.match(/(?<![a-zA-Z0-9._%+-])@([\p{L}\p{N}_-]*)$/u)
            setPicker(!!partial && study.agents.some(a => a.name.startsWith(partial[1])) &&
              !study.agents.some(a => a.name === partial[1]))
          }} />
        <div className="rs-compose-actions">
          {!direct && <>
            <button className="rs-icon" aria-label="点名智能体" title="点名智能体" disabled={pending || !!unsure}
              onClick={() => { setMode("chat"); setPicker(!picker); input.current?.focus() }}><AtSign size={18}/></button>
            <button className="rs-icon" aria-label="请负责人拆解" title="请负责人拆解" aria-pressed={mode === "plan"}
              disabled={pending || !!unsure} onClick={() => suggest(text, mode === "plan" ? "chat" : "plan")}><ListTree size={17}/></button>
            <button className="rs-icon" aria-label="只记笔记" title="只记笔记" aria-pressed={mode === "note"}
              disabled={pending || !!unsure} onClick={() => suggest(text, mode === "note" ? "chat" : "note")}><NotebookPen size={17}/></button>
          </>}
          <span className="spacer"/>
          <span className="rs-recipient" title={recipients.map(a => a.name).join("、")}>{!recipients.length ? "不调用模型" :
            recipients.length === 1 ? recipients[0].name + "回答" : recipients.length + " 位分别回答"}</span>
          <button className="rs-send" aria-label={unsure ? "重试消息" : "发送消息"} disabled={!ready}
            onClick={submit}><ArrowUp size={19}/></button>
        </div>
      </div>
      <button className="rs-model" title="查看本次共享范围" onClick={() => setInfo(true)}>
        {mode === "note" ? "保存在当前课题" : (study.modelUrl ? "模型服务 " : "本机 ") + study.model + (reportId ? "，附报告摘要" : "")}<Info size={12}/></button>
    </div>
    {info && <Dialog title="讨论范围" close={() => setInfo(false)}>
      <div className="help"><p>每位被点名的智能体各请求一次 {modelDestination(study)}，以各自职责作答。单聊与群聊分别保存。</p>
        <p>发送时包含课题名称、研究问题和当前发言。近期发言只取自同一会话、任务和报告，且限于使用当前服务地址和模型时的讨论。笔记不会自动发给模型。拆解任务还会附上成员分工和普通任务标题。</p>
        {quote && <p>本次还附带所引用答复的作者、角色和每人前 600 字。</p>}
        {card && <p>当前附带任务名称、说明、负责人、类别与进展。</p>}
        {reportId && <p>当前附带报告号、原问题、覆盖与异常计数、最多 8 个缺项示例及原角色解释节选。不发送原始文件。</p>}
        <p>答复只供讨论。分工建议需要你确认。这里不执行文件操作、联网检索或提交计算。</p></div>
    </Dialog>}
  </aside>
}
