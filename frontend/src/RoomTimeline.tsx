import { Fragment, useLayoutEffect, useRef, useState } from "react"
import {
  ArrowDown,
  ArrowRight,
  CheckCircle2,
  ChevronRight,
  CircleHelp,
  CircleStop,
  CornerUpLeft,
  FileCheck2,
  ListChecks,
  MessageSquareText,
  Send,
} from "lucide-react"
import { Avatar } from "./Avatar"
import { Answer, Controls, Events, Markdown } from "./Turn"
import {
  active,
  api,
  goRoom,
  goPost,
  names,
  problem,
  showTime,
  type Delivery,
  type Room,
  type RoomDraft,
  type RoomPost,
} from "./api"
import { Back, Confirm, Copy, Icon, StatusLabel, type Desk } from "./shared"
import { GroupComposer, isTask, publicPost, source, type Assignment, type GroupDrafts } from "./RoomMessages"

export type View = { room: Room; desk: Desk; assign: (p: Assignment) => void }
const kinds = {
  brief: "自主委托",
  message: "群消息",
  note: "群公告",
  assign_task: "指派任务",
  send_message: "咨询同伴",
  reply_message: "答复问题",
  submit_result: "交回结果",
  submit_report: "正式报告",
  request_decision: "请你决定",
  decision: "研究决定",
  follow_up: "补充要求",
}

const current = (r: Room, p: RoomPost) => p.epoch === r.epoch && r.stage === "active"
export function historical(room: Room, p: RoomPost, id?: string | null) {
  return room.versions.find((v) => v.revision === p.revision)?.settings.members.find((m) => m.member_id === id)
}
export const answered = (room: Room, p: RoomPost) =>
  room.posts.some((x) => x.reply_to === p.id && ["decision", "submit_result", "reply_message"].includes(x.kind))
export const finished = (room: Room, root: RoomPost) =>
  !!root.stopped_at ||
  root.epoch !== room.epoch ||
  room.posts.some(
    (p) =>
      p.root_id === root.id &&
      (p.kind === "submit_report" || (p.kind === "submit_result" && p.reply_to === root.id))
  )
export function needsDecision(room: Room, p: RoomPost) {
  const root = room.posts.find((r) => r.id === p.root_id)
  return p.kind === "request_decision" && root && !finished(room, root) && !answered(room, p)
}
function jump(id: string) {
  const target = document.getElementById("answer-" + id) || document.getElementById("post-" + id)
  if (target) {
    target.focus({ preventScroll: true })
    target.scrollIntoView({ block: target.offsetHeight > window.innerHeight / 2 ? "start" : "center" })
  }
}

function Quotation({ room, post }: { room: Room; post: RoomPost }) {
  const ref = room.posts.find((p) => p.id === post.quote_post || p.deliveries.some((t) => t.id === post.quote_turn))
  if (!ref) return null
  const text = source(room, { post: ref.id, turn: post.quote_turn || undefined })
  return (
    <button
      className="quote"
      title={text}
      onClick={() => {
        const id = post.quote_turn || ref.id
        if (document.getElementById("post-" + ref.id)) jump(id)
        else goPost(room.id, id)
      }}
    >
      <CornerUpLeft size={13} />
      <span className="ellipsis">{text}</span>
    </button>
  )
}

export function GroupFeed({
  room,
  desk,
  assign,
  edit,
  drafts,
  anchor,
}: View & { edit: () => void; drafts: GroupDrafts; anchor?: string }) {
  const posts = room.posts.filter(publicPost)
  const people = room.members.filter((p) => !p.disabled)
  const project = room.kind === "project"
  const live = room.stage === "active"
  const [quote, setQuote] = useState<RoomDraft["quote"]>()
  const scroller = useRef<HTMLDivElement>(null)
  const stick = useRef(true)
  const [below, showBelow] = useState(false)
  const tail = posts.at(-1)
  const lastChange = posts
    .flatMap((p) => p.deliveries.map((t) => t.updated_at))
    .sort()
    .at(-1)
  function latest() {
    const el = scroller.current
    if (el) {
      el.scrollTop = el.scrollHeight
      stick.current = true
      showBelow(false)
    }
  }
  useLayoutEffect(() => {
    if (stick.current) latest()
  }, [tail?.id, lastChange, room.epoch])
  useLayoutEffect(() => {
    if (!anchor) return
    const frame = requestAnimationFrame(() => jump(anchor))
    return () => cancelAnimationFrame(frame)
  }, [anchor])
  return (
    <div className="chat">
      <div
        className="transcript"
        ref={scroller}
        tabIndex={0}
        aria-label="群聊记录"
        onScroll={(e) => {
          const el = e.currentTarget
          stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 85
          showBelow(!stick.current)
        }}
      >
        <div className="transcript-width group-feed">
          {posts.map((p, i) => (
            <Fragment key={p.id}>
              {(i === 0 || posts[i - 1].epoch !== p.epoch) && p.epoch !== room.epoch && (
                <div className="separator">历史讨论，仅供回看</div>
              )}
              {i > 0 && posts[i - 1].epoch !== p.epoch && p.epoch === room.epoch && (
                <div className="separator">已按新安排开始讨论</div>
              )}
              <article id={"post-" + p.id} tabIndex={-1} className="group-post">
                <div className="me">
                  <div className="me-text">
                    <div className="post-line">
                      {p.kind === "message"
                        ? p.recipients.map((mid) => "@" + historical(room, p, mid)?.name).join("　")
                        : kinds[p.kind]}
                    </div>
                    <Quotation post={p} room={room} />
                    <p className="pre">{p.body}</p>
                  </div>
                  <div className="line">
                    {current(room, p) && (
                      <button className="quiet small" onClick={() => setQuote({ post: p.id })}>
                        <CornerUpLeft size={13} />
                        引用
                      </button>
                    )}
                    {current(room, p) && project && !!people.length && (
                      <button
                        className="quiet small"
                        onClick={() =>
                          assign({ kind: room.lead_id ? "brief" : "assign_task", quote: { post: p.id } })
                        }
                      >
                        转为委托
                      </button>
                    )}
                    <time dateTime={p.created_at}>{showTime(p.created_at)}</time>
                  </div>
                </div>
                {p.deliveries.map((t) => (
                  <Answer
                    key={t.id}
                    turn={t}
                    ids={t.materials}
                    session={t.session}
                    current={!!t.current}
                    desk={desk}
                    quote={() => setQuote({ post: p.id, turn: t.id })}
                    commission={
                      project
                        ? () =>
                            assign({
                              kind: room.lead_id ? "brief" : "assign_task",
                              quote: { post: p.id, turn: t.id },
                            })
                        : undefined
                    }
                  />
                ))}
              </article>
            </Fragment>
          ))}
          {tail && tail.epoch !== room.epoch && (
            <div className="restart-note">安排已更新，成员将从新会话开始。旧讨论仅供你回看。</div>
          )}
          {!posts.length && (
            <div className="chat-welcome">
              <div className="faces-line">
                {people.length ? (
                  people.slice(0, 5).map((p) => <Avatar key={p.member_id} color={p.color} size={48} />)
                ) : (
                  <MessageSquareText size={36} />
                )}
              </div>
              <h2>{people.length ? "开始" + (project ? "课题讨论" : "群聊") : "邀请成员一起工作"}</h2>
              <p className="intro">{room.goal || "点名需要答复的成员，或在群里留一条公告。"}</p>
              {live && (
                <div className="welcome-actions">
                  <button className="secondary" onClick={edit}>
                    {people.length ? "分工与材料" : "邀请成员"}
                  </button>
                  {project && !!people.length && (
                    <button
                      className="primary"
                      onClick={() => assign({ kind: room.lead_id ? "brief" : "assign_task" })}
                    >
                      {room.lead_id ? "交给负责人" : "指派任务"}
                    </button>
                  )}
                </div>
              )}
            </div>
          )}
        </div>
      </div>
      {below && (
        <Icon label="回到最新消息" className="to-bottom" onClick={latest}>
          <ArrowDown size={17} />
        </Icon>
      )}
      {live && (
        <GroupComposer
          key={room.epoch}
          room={room}
          drafts={drafts}
          quote={quote}
          clear={() => setQuote(undefined)}
          edit={edit}
          latest={latest}
        />
      )}
    </div>
  )
}

function Status({ room, root }: { room: Room; root: RoomPost }) {
  const steps = room.posts.filter((p) => p.root_id === root.id)
  const turns = steps.flatMap((p) => p.deliveries)
  const result = steps.some(
    (p) => p.kind === "submit_report" || (p.kind === "submit_result" && p.reply_to === root.id)
  )
  if (result)
    return (
      <span className="success line">
        <CheckCircle2 size={14} />
        {root.kind === "brief" ? "已汇报" : "已交回"}
      </span>
    )
  if (root.stopped_at || root.epoch !== room.epoch) return <span className="hint">已停止</span>
  if (room.stage === "paused") return <span className="hint">已暂停</span>
  if (steps.some((p) => needsDecision(room, p))) return <span className="warn-text">等你决定</span>
  if (turns.some((t) => t.current && (t.status === "unknown" || t.status === "blocked")))
    return <span className="warn-text">待处理</span>
  const working = turns.find((t) => active(t.status))
  return working ? <StatusLabel value={working.status} /> : <span className="warn-text">待交回</span>
}

export function TaskList({ room, assign }: View) {
  const roots = room.posts.filter(isTask).reverse()
  return (
    <div className="page-scroll">
      <div className="work-width">
        <div className="line work-title">
          <h2 className="grow">委托与任务</h2>
          {room.stage === "active" && room.members.some((m) => !m.disabled) && (
            <button className="secondary" onClick={() => assign({ kind: "assign_task" })}>
              直接指派
            </button>
          )}
        </div>
        {!roots.length ? (
          <div className="empty-view">
            <ListChecks size={29} />
            <h3>还没有委托</h3>
            <p>交给负责人组织协作，或指定一位成员独立完成。</p>
          </div>
        ) : (
          <div className="list tasks">
            {roots.map((root) => {
              const thread = room.posts.filter((p) => p.root_id === root.id)
              const person = historical(room, root, root.recipients[0])!
              const last = thread.at(-1)!
              return (
                <button className="list-row" key={root.id} onClick={() => goRoom(room.id, "tasks", root.id)}>
                  <Avatar size={36} color={person.color} />
                  <span className="grow">
                    <strong className="line-clamp">{root.body}</strong>
                    <span className="hint">
                      {person.name} · {kinds[root.kind]}　{thread.flatMap((p) => p.deliveries).length} 轮投递
                    </span>
                    <span className="hint">
                      {showTime(last.created_at, true)}　{kinds[last.kind]}
                    </span>
                  </span>
                  <Status room={room} root={root} />
                  <ChevronRight size={15} />
                </button>
              )
            })}
          </div>
        )}
      </div>
    </div>
  )
}

function Receipt({ t, desk }: { t: Delivery; desk: Desk }) {
  const who = t.session.member
  const last = t.events.at(-1)
  const busy = active(t.status)
  return (
    <div className="receipt">
      <div className="line">
        <Avatar size={20} color={who.color} working={busy} />
        <strong>{who.name}</strong>
        <span className="hint">{names[who.runtime]}</span>
        {t.status === "done" ? <span className="hint">本轮结束</span> : <StatusLabel value={t.status} />}
      </div>
      {busy && last && <p className="hint">{last.kind === "progress" ? last.detail : last.title}</p>}
      {t.error && (
        <div className={problem(t.status) ? "warning note" : "hint"}>
          {t.error}
          {t.status === "unknown" && " 不会自动重发。"}
        </div>
      )}
      {t.status !== "done" && <Controls desk={desk} current={!!t.current} turn={t} session={t.session} />}
      <div className="answer-actions">
        <Events desk={desk} session={t.session} turn={t} ids={t.materials} />
        {t.answer && (
          <details className="runtime-answer">
            <summary>查看{t.status === "done" ? "本轮答复" : "已收到的文字"}</summary>
            <Markdown text={t.answer} />
          </details>
        )}
      </div>
    </div>
  )
}

function Record({
  post,
  root,
  room,
  desk,
  assign,
  summary = false,
}: View & { post: RoomPost; root: RoomPost; summary?: boolean }) {
  const sender = historical(room, post, post.sender_id)
  const target = historical(room, post, post.recipients[0])
  const reference = room.posts.find((p) => p.id === post.reply_to)
  const isReport = post.kind === "submit_report" || (post.kind === "submit_result" && post.reply_to === root.id)
  const need = needsDecision(room, post)
  const canAct = current(room, root) && !finished(room, root)
  const canFollow =
    canAct && target && ["brief", "assign_task", "send_message"].includes(post.kind) && !answered(room, post)
  return (
    <article
      tabIndex={-1}
      id={"post-" + post.id}
      className={"handoff" + (isReport ? " official" : need ? " question" : "")}
    >
      <div className="handoff-head">
        {sender ? <Avatar size={31} color={sender.color} /> : <span className="researcher">我</span>}
        <div className="grow">
          <div className="line">
            <strong>{sender?.name || "我"}</strong>
            {(target || sender) && (
              <>
                <ArrowRight size={13} />
                <span>{target?.name || "我"}</span>
              </>
            )}
            <span className="handoff-kind">
              {isReport && <FileCheck2 size={14} />}
              {kinds[post.kind]}
            </span>
          </div>
          <time dateTime={post.created_at}>{showTime(post.created_at, true)}</time>
        </div>
      </div>
      <div className="handoff-content">
        <Quotation room={room} post={post} />
        {summary && root.id !== post.id && (
          <button className="quote" onClick={() => goRoom(room.id, "tasks", root.id)}>
            <CornerUpLeft size={13} />
            <span className="ellipsis">{root.body}</span>
          </button>
        )}
        {reference && !summary && (
          <button className="quote" onClick={() => jump(reference.id)}>
            <CornerUpLeft size={13} />
            <span className="ellipsis">{reference.body}</span>
          </button>
        )}
        {sender ? <Markdown text={post.body} /> : <p className="pre">{post.body}</p>}
        {post.deliveries.map((t) => (
          <Receipt t={t} desk={desk} key={t.id} />
        ))}
        <div className="line record-actions">
          {canAct && need && (
            <button
              className="primary small"
              onClick={() => assign({ kind: "decision", ref: post, target: sender!.member_id })}
            >
              <CircleHelp size={14} />
              答复并继续
            </button>
          )}
          {post.kind === "request_decision" && !need && (
            <span className="hint">{answered(room, post) ? "已答复" : "已结束"}</span>
          )}
          {canFollow && (
            <button
              className="link small"
              onClick={() => assign({ kind: "follow_up", ref: post, target: target.member_id })}
            >
              <Send size={13} />
              补充要求
            </button>
          )}
          {sender && <Copy value={post.body} label="复制" />}
          {summary && (
            <button
              className="link small"
              onClick={() => (publicPost(post) ? goPost(room.id, post.id) : goRoom(room.id, "tasks", root.id))}
            >
              {publicPost(post) ? "返回群聊" : "查看原委托"}
              <ChevronRight size={13} />
            </button>
          )}
        </div>
      </div>
    </article>
  )
}

export function TaskDetail({ root, ...view }: View & { root: RoomPost }) {
  const { room } = view
  const [stopping, stop] = useState<number>()
  const posts = room.posts.filter((p) => p.root_id === root.id)
  const turns = posts.flatMap((p) => p.deliveries)
  const closed = finished(room, root)
  const stuck =
    !closed &&
    room.stage === "active" &&
    !turns.some((t) => active(t.status)) &&
    !posts.some((p) => needsDecision(room, p))
  const issue = turns.some((t) => t.current && (t.status === "unknown" || t.status === "blocked"))
  const scrolling = useRef<HTMLDivElement>(null)
  const stick = useRef(!closed)
  const [below, setBelow] = useState(false)
  const last = posts.at(-1)!
  function bottom() {
    const el = scrolling.current
    if (el) {
      el.scrollTop = el.scrollHeight
      stick.current = true
      setBelow(false)
    }
  }
  useLayoutEffect(() => {
    if (!stick.current) return
    if (closed && !root.stopped_at) {
      document.getElementById("post-" + last.id)?.scrollIntoView({ block: "start" })
      stick.current = false
    } else bottom()
  }, [last.id, closed, turns.map((t) => t.status).join()])
  return (
    <div className="chat">
      <div className="task-head">
        <Back label="返回全部委托" onClick={() => goRoom(room.id, "tasks")} />
        <div className="grow">
          <strong className="ellipsis" title={root.body}>
            {root.body}
          </strong>
          <span className="hint">
            {turns.length} / {room.max_deliveries} 轮投递 · 仅按委托关系传递
          </span>
        </div>
        <Status room={room} root={root} />
        {closed &&
          (last.kind === "submit_report" || (last.kind === "submit_result" && last.reply_to === root.id)) && (
            <button className="link small" onClick={() => jump(last.id)}>
              {root.kind === "brief" ? "查看报告" : "查看结果"}
            </button>
          )}
        {!closed && (
          <button className="quiet small" onClick={() => stop(room.revision)}>
            <CircleStop size={15} />
            结束委托
          </button>
        )}
      </div>
      <div
        className="page-scroll task-scroll"
        ref={scrolling}
        tabIndex={0}
        aria-label="委托过程"
        onScroll={(e) => {
          const el = e.currentTarget
          stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80
          setBelow(!stick.current)
        }}
      >
        <div className="work-width">
          {posts.map((p) => (
            <Record key={p.id} {...view} root={root} post={p} />
          ))}
          {stuck && (
            <p className="warning note">
              {issue
                ? "有投递需要处理，请检查对应成员的工作记录。"
                : turns.length >= room.max_deliveries
                  ? "已到投递上限。请核对已有结果后结束委托。"
                  : "本轮已结束，仍缺正式提交。可以在原委托或对应问题下补充要求。"}
            </p>
          )}
        </div>
      </div>
      {below && (
        <Icon className="to-bottom" label="查看最新进展" onClick={bottom}>
          <ArrowDown size={17} />
        </Icon>
      )}
      {stopping && (
        <Confirm
          title="结束这项委托？"
          danger
          label="确认结束"
          close={() => stop(undefined)}
          onConfirm={async () => {
            await api("/rooms/" + room.id + "/posts/" + root.id + "/stop", "POST", { revision: stopping })
          }}
        >
          停止这项委托的派工和自动接续，取消排队并请求中断在途工作。已有记录会保留。
        </Confirm>
      )}
    </div>
  )
}

export function Reports(view: View) {
  const { room } = view
  const posts = room.posts
    .filter(
      (p) =>
        ["submit_report", "request_decision", "decision"].includes(p.kind) ||
        (p.kind === "submit_result" && p.reply_to === p.root_id)
    )
    .reverse()
    .sort((a, b) => Number(!!needsDecision(room, b)) - Number(!!needsDecision(room, a)))
  return (
    <div className="page-scroll">
      <div className="work-width report-list">
        <h2 className="work-title">报告与决定</h2>
        {posts.length ? (
          posts.map((p) => (
            <Record key={p.id} {...view} root={room.posts.find((x) => x.id === p.root_id)!} post={p} summary />
          ))
        ) : (
          <div className="empty-view">
            <FileCheck2 size={30} />
            <h3>还没有报告或决定</h3>
            <p>这里会保留正式提交、成员请示和你的决定。</p>
          </div>
        )}
      </div>
    </div>
  )
}
