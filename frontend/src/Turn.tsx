import { Children, isValidElement, memo, useLayoutEffect, useRef, useState, type CSSProperties, type ReactNode } from "react"
import { useQuery } from "@tanstack/react-query"
import ReactMarkdown from "react-markdown"
import remarkGfm from "remark-gfm"
import {
  ChevronRight,
  CircleStop,
  ClipboardList,
  CornerUpLeft,
  History,
  Link2,
  ListChecks,
  RotateCcw,
  SquareTerminal,
} from "lucide-react"
import { WorkSummary } from "./WorkFields"
import { ResearchRecords } from "./ResearchLog"
import { ReferencedText } from "./MaterialMentions"
import { Avatar } from "./Avatar"
import { active, api, labels, names, showTime, size, useAction, type Attempt, type Conversation, type Session, type ToolReceipt, type Turn } from "./api"
import { ResultFile, MaterialLink } from "./Files"
import { Busy, Confirm, Copy, Dialog, ErrorNote, StatusLabel, type Desk } from "./shared"

type MarkdownProps = { text: string; inlineCode?: (value: string) => ReactNode }

function tableElements(nodes: ReactNode) {
  return Children.toArray(nodes).flatMap((item) =>
    isValidElement<{ children?: ReactNode; style?: CSSProperties }>(item) ? [item.props] : []
  )
}

function plainText(nodes: ReactNode): string {
  return Children.toArray(nodes).map((node) =>
    isValidElement<{ children?: ReactNode }>(node) ? plainText(node.props.children) : String(node)
  ).join("")
}

// GFM tables have a single header row. Repeat its plain labels in narrow
// prose tables without duplicating links or displacing the actual citations.
function MarkdownTable({ children, format }: { children: ReactNode; format: (value: ReactNode) => ReactNode }) {
  const [head, body] = tableElements(children)
  const [headerRow] = tableElements(head?.children)
  const headers = tableElements(headerRow?.children)
  const labels = headers.map((cell) => plainText(cell.children).trim())
  const rows = tableElements(body?.children).map((row) => tableElements(row.children))
  const prose = labels.length >= 3 && labels.every(Boolean) && new Set(labels).size === labels.length &&
    rows.some((row) => row.filter((cell) => plainText(cell.children).length >= 20).length >= 2)
  return (
    <div className="table-scroll" tabIndex={0}>
      <table role="table" className={prose ? "prose-table" : undefined}>
        <thead role="rowgroup"><tr role="row">{headers.map((cell, i) =>
          <th key={i} role="columnheader" scope="col" style={cell.style}>{cell.children}</th>
        )}</tr></thead>
        <tbody role="rowgroup">{rows.map((row, i) => (
          <tr key={i} role="row">{row.map((cell, j) => (
            <td key={j} role="cell" style={cell.style}>
              {prose && <span className="column-label" aria-hidden="true">{labels[j]}</span>}
              {format(cell.children)}
            </td>
          ))}</tr>
        ))}</tbody>
      </table>
    </div>
  )
}

export const Markdown = memo(function Markdown({ text, inlineCode }: MarkdownProps) {
  // Only decorate direct inline code. Never insert a button into a link or a code block.
  function decorate(children: ReactNode) {
    if (!inlineCode) return children
    return Children.map(children, (item) => {
      if (!isValidElement<{ children: unknown }>(item) || item.type !== "code") return item
      const value = item.props.children
      return typeof value === "string" ? inlineCode(value) ?? item : item
    })
  }
  return (
    <div className="markdown">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        skipHtml
        components={{
          ...(inlineCode && {
            p: ({ children }) => <p>{decorate(children)}</p>,
            li: ({ children, className }) => <li className={className}>{decorate(children)}</li>,
          }),
          a: ({ href, children }) =>
            /^https?:\/\//.test(href || "") ? (
              <a href={href} rel="noopener noreferrer" target="_blank">
                {children}
              </a>
            ) : (
              <>{children}</>
            ),
          img: ({ alt }) => (alt ? <span>{alt}</span> : null),
          table: ({ children }) => <MarkdownTable format={decorate}>{children}</MarkdownTable>,
        }}
      >
        {text}
      </ReactMarkdown>
    </div>
  )
})

export function ToolRecord({ receipt, author, at }: { receipt: ToolReceipt; author: string; at: string }) {
  const [open, show] = useState(false)
  const query = useQuery({
    queryKey: ["mcp", receipt.event_id, receipt.sha256],
    queryFn: () => api<{ text: string; sha256: string }>("/mcp/receipts/" + receipt.event_id),
    enabled: open && !!receipt.saved,
    retry: false,
    gcTime: 0,
  })
  return (
    <>
      <button className="link small tool-record" onClick={() => show(true)}>
        {receipt.saved ? "查看返回正文" : "查看返回摘要"} · {receipt.label}
      </button>
      {open && (
        <Dialog title="本机 MCP 返回记录" close={() => show(false)} className="tool-receipt">
          <div className="dialog-body">
            <strong>{receipt.label} · {receipt.name}</strong>
            <p>{author}　{showTime(at, true)}　127.0.0.1:{receipt.port}/mcp</p>
            <p className="hint">工具定义 SHA-256　{receipt.tool_sha256}</p>
            <p className="hint">返回正文 SHA-256　{receipt.sha256} · {size(receipt.size)}</p>
            {!receipt.saved ? (
              <p className="note">当时只授权保留摘要，工作台没有保存返回正文。</p>
            ) : query.isFetching ? (
              <Busy>核对本机记录…</Busy>
            ) : query.isError || query.data?.sha256 !== receipt.sha256 ? (
              <ErrorNote message={query.error?.message || "返回记录与原摘要不符。"}>
                <button className="link" onClick={() => query.refetch()}>重试</button>
              </ErrorNote>
            ) : (
              <pre tabIndex={0}>{query.data.text}</pre>
            )}
          </div>
          <div className="actions">
            <button className="secondary" onClick={() => show(false)}>返回</button>
          </div>
        </Dialog>
      )}
    </>
  )
}

function AttemptRecord({ receipt: a, index }: { receipt: Attempt; index: number }) {
  const [expanded, set] = useState(false)
  const total = a.usage?.totalTokens
  const duration = a.ended_at ? (Date.parse(a.ended_at) - Date.parse(a.claimed_at)) / 1000 : null
  const tools = !a.sent_at ? "拟开放工具" : a.scope.runtime === "codex" ? "已核对工具" : "向 ACP 提供的工具"
  const outcome = a.outcome === "queued" ? "投递前退回队列" : a.outcome ? labels[a.outcome] : "进行中"
  return (
    <div className="attempt">
      <button type="button" aria-expanded={expanded} className="link" onClick={() => set(!expanded)}>
        <ChevronRight size={14} />
        第 {index + 1} 次 · {outcome}
        {duration !== null && " · " + duration.toFixed(1) + " 秒"}
        {a.scope.goal_revision && " · 目标第 " + a.scope.goal_revision + " 版"}
      </button>
      {expanded && (
        <div>
          <p>{a.runtime_version || "版本未确认"} · {a.method || "连接未确认"}</p>
          <p>实际模型　{a.actual_model || "未确认"} · 推理强度 {a.effort || "未确认"}</p>
          {a.scope.directory && <p>工作目录　{a.scope.directory.access === "write" ? "可修改" : "只读"}</p>}
          <p>{tools}　{a.scope.tools.join("、") || "无"}</p>
          <p>{a.scope.runtime === "codex" ? "会话累计" : "本次用量"}　{total == null ? "未知" : total.toLocaleString() + " tokens"}</p>
          {a.scope.epoch !== undefined && <p>课题授权代次　{a.scope.epoch}</p>}
          {!!a.scope.library?.length && <p>随附 {a.scope.materials.length} 份，另有资料集 {a.scope.library.length} 份可检索</p>}
          {a.scope.source_report_id && <p>接续来源　{a.scope.source_report_id}</p>}
          {a.scope.discussion_replies && <p>本轮一并投递　{a.scope.discussion_replies.length} 份同题答复</p>}
          {a.scope.memories?.map(m => <p key={m.id}>
            {a.sent_at ? "已发出" : "准备中"} · {m.scope === "team" ? "团队约定" : m.scope === "project" ? "课题记忆" : "问题或任务记忆"}
            {" "}第 {m.version} 版 · {m.id}
          </p>)}
          {a.scope.references.map((r) => <p key={r.id}>引用版本　{r.id} · SHA-256 {r.sha256}</p>)}
          {a.role_sha256 && <p>角色指令 SHA-256　{a.role_sha256}</p>}
          {a.prompt_sha256 && <p>本轮输入 SHA-256　{a.prompt_sha256}</p>}
        </div>
      )}
    </div>
  )
}

export function Events({ turn, desk, ids, session }: { turn: Turn; desk: Desk; ids: string[]; session: Session }) {
  const files = desk.data.materials.filter((f) => ids.includes(f.id))
  const reads = new Set(turn.events.filter((e) => e.kind === "read" && e.material_id).map((e) => e.material_id)).size
  const library = new Set(turn.attempts?.at(-1)?.scope.library?.map(m => m.id))
  const member = session.member
  return (
    <details className="events">
      <summary>
        <ChevronRight size={14} />
        <ListChecks size={15} />
        工作记录
        {!!reads && <span>工具读取 {reads} 份</span>}
      </summary>
      <div className="events-body">
        <div className="event-config">
          <strong>{names[member.runtime]}</strong> 预设模型 {member.model}
          {"　"}
          <WorkSummary data={desk.data} work={member} />
          <span className="hint">
            {member.role}　设置版本 {member.revision}
          </span>
        </div>
        {turn.attempts?.map((a, i) => <AttemptRecord key={a.id} receipt={a} index={i} />)}
        <div className="event-files">
          本轮授权 {ids.length} 份
          {files.filter(f => !library.has(f.id)).map((f) => (
            <MaterialLink key={f.id} file={f} desk={desk} />
          ))}
          {!!library.size && <details><summary>本轮可检索的 {library.size} 份资料</summary>
            {files.filter(f => library.has(f.id)).map(f => <MaterialLink key={f.id} file={f} desk={desk} />)}
          </details>}
        </div>
        {turn.events.map((e) => (
          <div className={"event " + e.kind} key={e.id}>
            <time dateTime={e.created_at}>{showTime(e.created_at)}</time>
            <div className="grow">
              {e.kind === "command" && <SquareTerminal size={14} />}
              {e.material_id ? (
                <button className="link" onClick={() => desk.preview(e.material_id!)}>
                  {e.title}
                </button>
              ) : (
                <strong>{e.title}</strong>
              )}
              {e.detail &&
                (["command", "output", "change"].includes(e.kind) ? (
                  <pre tabIndex={0}>{e.detail}</pre>
                ) : (
                  <p>{e.detail}</p>
                ))}
              {e.receipt && <ToolRecord receipt={e.receipt} author={member.name} at={e.created_at} />}
            </div>
          </div>
        ))}
        <div className="hint turn-id">操作号　{turn.id}</div>
      </div>
    </details>
  )
}

export function RunHistory({ turn }: { turn: Turn }) {
  if (!turn.experiments.length) return null
  return (
    <div className="run-history">
      {turn.experiments.map((x) => (
        <div key={x.id}>
          <strong className={x.exit_code === 0 ? "success" : "warn-text"}>
            {x.artifact_id ? "复跑 " : ""}
            {x.script} · {x.sha256.slice(0, 10)} ·{" "}
            {x.exit_code === null
              ? active(turn.status) && x.duration_ms === null
                ? "等待执行回执"
                : "未确认执行结果"
              : "Python 退出码 " + x.exit_code}
          </strong>
          {x.duration_ms !== null && (
            <span className="hint">
              {x.artifact_id && "运行 " + x.id.slice(0, 8) + " · "}含启动及核对，用时 {(x.duration_ms / 1000).toFixed(2)} 秒
            </span>
          )}
          {x.comparisons.map((c) => (
            <div className={c.actual === c.expected ? "success" : "warn-text"} key={c.id}>
              {c.name} ·{" "}
              {c.actual === c.expected ? "与交回版本字节一致" : c.actual ? "内容有差异" : "未生成或未收录"}
              <span className="hint">
                原件 {c.expected.slice(0, 10)}
                {c.actual && c.actual !== c.expected ? " · 复跑 " + c.actual.slice(0, 10) : ""}
              </span>
            </div>
          ))}
          {!x.artifact_id && x.outputs.length > 0 && (
            <details>
              <summary>运行后新增或变化的文件　{x.outputs.length} 份</summary>
              {x.outputs.map((f) => (
                <p key={f.name}>
                  {f.name} · {f.sha256.slice(0, 10)}
                </p>
              ))}
            </details>
          )}
          {x.skipped && <span className="hint">部分文件未能核对，请查看工作记录。</span>}
        </div>
      ))}
    </div>
  )
}

export function Controls({
  turn,
  desk,
  current,
  session,
}: {
  turn: Turn
  desk: Desk
  current: boolean
  session: Session
}) {
  const action = useAction()
  const [confirm, setConfirm] = useState(false)
  const verb = (name: string) => api("/turns/" + turn.id + "/" + name, "POST")
  const unknown = turn.status === "unknown"
  const blocked = turn.status === "blocked"
  const pending = active(turn.status)
  return (
    <>
      <div className="turn-controls">
        {turn.status !== "done" && <StatusLabel value={turn.status} />}
        {pending && turn.status !== "stopping" && (
          <button className="quiet" disabled={action.busy} onClick={() => action.run(() => verb("stop"))}>
            <CircleStop size={15} />
            {turn.status === "queued" ? "取消排队" : "中断工作"}
          </button>
        )}
        {current && blocked && (
          <>
            <button className="link" onClick={desk.connections}>
              <Link2 size={14} />
              检查连接
            </button>
            <button className="link" disabled={action.busy} onClick={() => action.run(() => verb("retry"))}>
              <RotateCcw size={14} />
              继续投递
            </button>
          </>
        )}
        {current && unknown && session.member.runtime === "codex" && (
          <button className="link" disabled={action.busy} onClick={() => action.run(() => verb("check"))}>
            <History size={14} />
            核对原回执
          </button>
        )}
        {current && (unknown || blocked) && (
          <button className="quiet" disabled={action.busy} onClick={() => setConfirm(true)}>
            {unknown ? "结束跟进" : "取消这条消息"}
          </button>
        )}
        {action.busy && <Busy />}
      </div>
      <ErrorNote message={action.error} />
      {confirm && (
        <Confirm
          danger
          title={unknown ? "结束跟进这轮工作？" : "取消尚未投递的消息？"}
          label={unknown ? "结束并隔离旧会话" : "确认取消"}
          close={() => setConfirm(false)}
          onConfirm={async () => {
            await verb("close")
          }}
        >
          {unknown
            ? "原运行时可能已经执行。本操作不会重发，接下来会取消后续排队，在当前授权下重新开始会话。"
            : "这条消息不会发给模型。后面的消息会按顺序继续投递。"}
        </Confirm>
      )}
    </>
  )
}

// Keep the last message in view through a resize, but leave readers of older turns where they are.
export function useTranscript() {
  const scroller = useRef<HTMLDivElement>(null)
  const stick = useRef(true)
  const [below, setBelow] = useState(false)
  const viewport = useRef({ width: 0, height: 0 })
  function onScroll() {
    const el = scroller.current
    // A reflow can dispatch scroll before the observer sees the new viewport.
    if (!el || el.clientWidth !== viewport.current.width || el.clientHeight !== viewport.current.height) return
    stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80
    setBelow(!stick.current)
  }
  function latest() {
    const el = scroller.current
    if (!el) return
    el.scrollTop = el.scrollHeight
    stick.current = true
    setBelow(false)
  }
  useLayoutEffect(() => {
    const el = scroller.current!
    const measure = () => { viewport.current = { width: el.clientWidth, height: el.clientHeight } }
    measure()
    const observer = new ResizeObserver(() => {
      measure()
      if (stick.current) el.scrollTop = el.scrollHeight
      else onScroll()
    })
    observer.observe(el)
    return () => observer.disconnect()
  }, [])
  return { scroller, onScroll, stick, below, latest }
}

export function ResearcherMessage({ time, to, children, actions }: {
  time: string
  to?: string
  children: ReactNode
  actions?: ReactNode
}) {
  return (
    <div className="me">
      <Avatar size={36} />
      <div className="grow">
        <div className="author-line">
          <strong>我</strong>
          {to && <span className="post-line">{to}</span>}
          <time dateTime={time} title={showTime(time, true)}>{showTime(time)}</time>
          {actions && <div className="message-tools">{actions}</div>}
        </div>
        <div className="me-text">{children}</div>
      </div>
    </div>
  )
}

export function Exchange({
  turn,
  desk,
  chat,
  session,
  quote,
}: {
  turn: Turn
  desk: Desk
  chat: Conversation
  session: Session
  quote: (turn: Turn) => void
}) {
  const current = turn.session_id === chat.session_id
  const cited = turn.quote_id && chat.turns.find((t) => t.id === turn.quote_id)
  const ids = chat.access.find((a) => a.revision === turn.revision)?.materials ?? []
  return (
    <article className="exchange" tabIndex={-1} aria-label={"消息 " + turn.seq} id={"turn-" + turn.id}>
      <ResearcherMessage time={turn.created_at}>
        {cited && (
          <button
            className="quote"
            onClick={() => {
              const target = document.getElementById("answer-" + cited.id)
              target?.scrollIntoView({ block: "center" })
              target?.focus({ preventScroll: true })
            }}
          >
            <CornerUpLeft size={13} />
            <span className="ellipsis">{cited.answer}</span>
          </button>
        )}
        <ReferencedText body={turn.body} ids={ids} desk={desk} />
      </ResearcherMessage>
      <Answer
        turn={turn}
        desk={desk}
        session={session}
        current={current}
        quote={quote}
        ids={ids}
      />
    </article>
  )
}

export function Answer({
  turn,
  desk,
  session,
  current,
  quote,
  commission,
  changes,
  ids,
}: {
  turn: Turn
  desk: Desk
  session: Session
  current: boolean
  quote?: (t: Turn) => void
  commission?: () => void
  changes?: ReactNode
  ids: string[]
}) {
  const member = session.member
  const pending = active(turn.status)
  const last = turn.events.at(-1)
  const model = turn.attempts?.at(-1)?.actual_model
  const completed = turn.status === "done"
  return (
    <div className="answer" id={"answer-" + turn.id} tabIndex={-1}>
      <Avatar color={member.color} working={pending} size={36} />
      <div className="grow">
        <div className="author-line answer-head">
          <strong>{member.name}</strong>
          <time dateTime={turn.updated_at} title={showTime(turn.updated_at, true)}>{showTime(turn.updated_at)}</time>
          {model && <span className="ellipsis" title={model}>{model}</span>}
        </div>
        {pending && !turn.answer && (
          <div className="pending" role="status">
            <Busy />
            {last?.kind === "progress" ? last.detail : last?.title || labels[turn.status]}
          </div>
        )}
        {turn.error && (
          <div className={turn.status === "cancelled" || turn.status === "closed" ? "hint" : "warning note"}>
            {turn.error}
            {turn.status === "unknown" && " 回执不明，不会自动重发。"}
            {current && (turn.status === "blocked" || turn.status === "unknown") && " 后续消息将等待处理。"}
          </div>
        )}
        {turn.answer && (
          <>
            {!completed && !pending && <div className="hint">以下是中断前收到的部分内容。</div>}
            <Markdown text={turn.answer} />
          </>
        )}
        <ResearchRecords desk={desk} turn={turn} />
        <RunHistory turn={turn} />
        {!!turn.artifacts.length && (
          <div className="returned">
            {turn.artifacts.map((f) => (
              <ResultFile key={f.id} file={f} />
            ))}
          </div>
        )}
        {!completed && <Controls turn={turn} desk={desk} current={current} session={session} />}
        <div className="answer-actions">
          {changes}
          <Events turn={turn} ids={ids} desk={desk} session={session} />
          {completed && !!turn.answer && (
            <>
              <Copy value={turn.answer} label="复制" />
              {current && quote && (
                <button className="quiet small" onClick={() => quote(turn)}>
                  <CornerUpLeft size={14} />
                  引用追问
                </button>
              )}
              {current && commission && (
                <button className="quiet small" onClick={commission}>
                  <ClipboardList size={14} />
                  转为委托
                </button>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  )
}
