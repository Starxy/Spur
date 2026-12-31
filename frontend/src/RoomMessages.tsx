import { useEffect, useRef, useState } from "react"
import { ArrowUp, AtSign, ChevronDown, CircleStop, FileCheck2, Network, RotateCcw, Send, X } from "lucide-react"
import { Capabilities, WorkSummary, scopeText } from "./WorkFields"
import { ExecutionPicker, RoomPicker } from "./EnginePicker"
import { blankGoal, GoalFields, goalFields, HandoffPreview, useContinuation } from "./Goals"
import { Avatar } from "./Avatar"
import { LoginNotice } from "./Connections"
import { directoryLabel } from "./RoomDirectory"
import { isReturn } from "./taskProgress"
import { excerpt } from "./excerpt"
import { ChooseMemory } from "./Memory"
import { documentFile } from "./Files"
import { commonGrants, useMentions } from "./MaterialMentions"
import {
  active,
  api,
  ApiError,
  canRestoreFocus,
  forTurn,
  goRoom,
  historical,
  modelLabel,
  names,
  providers,
  refresh,
  showTime,
  useAction,
  recordId as postId,
  type DecisionOption,
  type EngineChoices,
  type MemoryNote,
  type ProjectQuestion,
  type NewPost,
  type Participant,
  type ResearchGoal,
  type ReplyMode,
  type Room,
  type RoomDraft,
  type RoomPost,
  type TaskTopic,
} from "./api"
import { Busy, Dialog, ErrorNote, Icon, type Desk } from "./shared"

export const publicPost = (p: RoomPost) => p.root_id === p.id && ["message", "decision", "note"].includes(p.kind)
export function source(room: Room, ref?: RoomDraft["quote"]) {
  if (!ref) return ""
  const p = room.posts.find((x) => x.id === ref.post)
  return (ref.turn ? p?.deliveries.find((d) => d.id === ref.turn)?.answer : p?.body) || ""
}

// A timeout does not mean the server rejected a commission. Keep the immutable
// request around, reconcile by its id, and never silently generate a new one.
function usePost<T extends { id: string } = NewPost>(
  room: Room, after: (post: T) => void, uncertain: (post?: T) => void, suffix = ""
) {
  const pending = useRef(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  async function send(input: T) {
    if (pending.current) return
    pending.current = true
    setBusy(true)
    setError("")
    try {
      try {
        await api("/rooms/" + room.id + "/posts" + suffix, "POST", input)
      } catch (e) {
        if (e instanceof ApiError && e.status >= 400 && e.status < 500) {
          uncertain()
          setError(e.message)
          void refresh()
          return
        }
        const check = await api<Room>("/rooms/" + room.id).catch(() => undefined)
        if (!check?.posts.some((p) => p.id === input.id)) {
          uncertain(input)
          setError("尚未收到后台回执。请用原操作号核对，避免重复发送。")
          return
        }
      }
      // The post has its own durable acknowledgement. A slow sidebar or
      // transcript refresh must not keep the next message locked.
      after(input)
      void refresh()
    } finally {
      pending.current = false
      setBusy(false)
    }
  }
  return { busy, send, error, setError }
}

function Recipients({
  room,
  ids,
  panel,
  opening,
  close,
  save,
}: {
  room: Room
  ids: string[]
  panel: boolean
  opening: boolean
  close: () => void
  save: (ids: string[]) => void
}) {
  const people = room.members.filter((p) => !p.disabled)
  const [selected, set] = useState(ids)
  return (
    <Dialog title={opening ? "选择先发言的成员" : "点名成员"} close={close}>
      <div className="dialog-body">
        <p className="hint">{panel
          ? "选 2 至 4 位成员分别评议。负责人收到定稿后综合。"
          : opening ? "这位成员先回答，其他人可以接话、互相点名或跳过。"
            : "群里共享消息和答复，只有点名成员会收到本轮工作。"}</p>
        {!opening && !panel && <button
          className="link"
          onClick={() => set(selected.length === people.length ? [] : people.map((p) => p.member_id))}
        >
          {selected.length === people.length ? "清空选择" : "点名全员"}
        </button>}
        <div className="enrollment">
          {people.map((p) => (
            <label className="line candidate" key={p.member_id}>
              <input
                type={opening ? "radio" : "checkbox"}
                name={opening ? "opener" : undefined}
                checked={selected.includes(p.member_id)}
                disabled={panel && (p.member_id === room.lead_id || (!selected.includes(p.member_id) && selected.length >= 5))}
                onChange={(e) =>
                  set(opening ? [p.member_id] :
                    e.target.checked ? [...selected, p.member_id] : selected.filter((id) => id !== p.member_id))
                }
              />
              <Avatar color={p.color} size={33} />
              <span className="grow">
                {p.name}{panel && p.member_id === room.lead_id && " · 综合"}
                <span className="hint">
                  {names[p.runtime]} · {p.duty || p.role}
                </span>
              </span>
              {!!p.materials.length && <span className="hint">{p.materials.length} 份材料</span>}
            </label>
          ))}
        </div>
      </div>
      <div className="actions">
        <button className="secondary" onClick={close}>
          取消
        </button>
        <button className="primary" disabled={panel ? selected.length < 3 : !selected.length} onClick={() => save(selected)}>
          {opening ? "确定" : "确定（" + selected.length + "）"}
        </button>
      </div>
    </Dialog>
  )
}

type Revision = {
  id: string
  revision: number
  goal_revision: number
  goal: ResearchGoal
  reason: string
}

export function ReviseDialog({ room, root, close }: { room: Room; root: RoomPost; close: () => void }) {
  const [initial] = useState({ revision: room.revision, version: root.research_goal?.versions.at(-1) })
  const before = initial.version ? goalFields(initial.version) : { ...blankGoal, question: root.body }
  const [goal, set] = useState(before)
  const [reason, explain] = useState("")
  const [unsure, keep] = useState<Revision>()
  const person = room.members.find((p) => p.member_id === root.recipients[0])
  const action = usePost<Revision>(room, close, keep, "/" + root.id + "/revise")
  const stale = initial.revision !== room.revision || initial.version?.revision !== root.research_goal?.versions.at(-1)?.revision
  const locked = action.busy || !!unsure
  const ready = !!unsure || (!stale && goal.question.trim() && reason.trim() && JSON.stringify(before) !== JSON.stringify(goal))
  return (
    <Dialog title="修订研究目标" close={close} busy={action.busy} className="assign">
      <form onSubmit={(e) => {
        e.preventDefault()
        if (!ready || action.busy) return
        void action.send(unsure || {
          id: postId(), revision: initial.revision, goal_revision: initial.version?.revision || 0, goal, reason,
        })
      }}>
        <div className="dialog-body form-body">
          <div className="recipient">
            <div className="grow">
              <strong>第 {(initial.version?.revision || 1) + 1} 版 · 仅对本项委托生效</strong>
              <p>将新要求排入{person?.name}的队列。旧口径不能再提交报告。已派出的同伴任务继续，材料和工具授权不变。</p>
            </div>
          </div>
          <GoalFields goal={goal} set={set} locked={locked} focus />
          <label>
            修订原因
            <textarea rows={2} required maxLength={2000} value={reason} disabled={locked}
              onChange={(e) => explain(e.target.value)} />
          </label>
          <p className="hint">只想留下讨论记录时，请在群聊选择「记录决定」。</p>
          {stale && !unsure && <p className="warning note">课题或目标已变化，请重新核对。</p>}
          <ErrorNote message={action.error} />
        </div>
        <div className="actions">
          <button type="button" className="secondary" onClick={close} disabled={action.busy}>
            {unsure ? "放弃重试" : "取消"}
          </button>
          <button className="primary" disabled={!ready || action.busy}>
            {action.busy && <Busy />}{unsure ? "用原请求重试" : "修订并通知"}
          </button>
        </div>
      </form>
    </Dialog>
  )
}

export type GroupDrafts = Map<string, RoomDraft>

function ReturnPicker({ room, reports, choose, close }: {
  room: Room; reports: RoomPost[]; choose: (id: string) => void; close: () => void
}) {
  const [id, select] = useState(reports[0]?.id)
  const selected = reports.find(p => p.id === id)
  function version(post: RoomPost) {
    const parent = room.posts.find(r => r.id === post.root_id)
    const title = room.questions.find(q => q.id === parent?.project_question?.id)?.title
    return [title || excerpt(parent?.body || post.body).slice(0, 45),
      historical(room, post, post.sender_id)?.name, showTime(post.created_at, true), "#" + post.seq].join(" · ")
  }
  return <Dialog title="引用课题交回" close={close}>
    <div className="dialog-body form-body">
      {reports.length > 1 ? <label>选择交回版本
        <select data-focus value={id} onChange={e => select(e.target.value)}>
          {reports.map(p => <option key={p.id} value={p.id}>{version(p)}</option>)}
        </select>
      </label> : selected && <strong className="pre">{version(selected)}</strong>}
      <p className="hint">只引用下方正文。附件和成员之间的消息不会一并发送。</p>
      {selected && <p className="pre source-text">{selected.body}</p>}
    </div>
    <div className="actions">
      <button className="secondary" type="button" onClick={close}>取消</button>
      <button className="primary" type="button" disabled={!selected} onClick={() => choose(id)}>加入草稿</button>
    </div>
  </Dialog>
}

export function GroupComposer({
  room,
  desk,
  drafts,
  quote,
  clear,
  edit,
  latest,
  study,
  topic,
}: {
  room: Room
  desk: Desk
  drafts: GroupDrafts
  quote?: RoomDraft["quote"]
  clear: () => void
  edit: () => void
  latest: () => void
  study?: (plan: Assignment) => void
  topic?: TaskTopic
}) {
  const key = room.id + "/" + room.epoch + (topic ? "/" + topic.id : "")
  const input = useRef<HTMLTextAreaElement>(null)
  const people = room.members.filter((p) => !p.disabled)
  const last = room.posts.findLast(p => p.epoch === room.epoch && p.kind === "message" &&
    (p.topic_id ?? undefined) === topic?.id)
  const taskOwner = topic && room.questions.find(q => q.id === topic.task_id)?.owner_id
  const previous = last?.recipients.length === 1 ? last.recipients[0] : undefined
  const first = people.find(p => p.member_id === previous) ||
    people.find(p => p.member_id === taskOwner) || people.find(p => p.member_id === room.lead_id) || people[0]
  const fallback = first ? [first.member_id] : []
  const [draft, setDraft] = useState<RoomDraft>(
    () => drafts.get(key) || { kind: "message", body: "", recipients: fallback }
  )
  const [picking, pick] = useState(false)
  const [citing, cite] = useState(false)
  const reports = topic ? room.posts.filter(p => p.epoch === room.epoch && isReturn(p)).reverse() : []
  const refocus = useRef(false)
  const message = draft.kind === "message"
  const panel = message && !!draft.panel
  const mode = (topic || room).discussion_mode
  const automatic = message && !panel && mode === "auto"
  const change = useAction()
  const running = last?.discussion_mode === "auto" && !last.stopped_at &&
    last.deliveries.some(t => active(t.status) || t.status === "blocked") ? last : undefined
  const modeChanged = message && !panel && !draft.unsure && draft.mode && draft.mode !== mode
  const lead = people.find(p => p.member_id === room.lead_id)
  const opener = people.find(p => p.member_id === (draft.opener || draft.recipients[0])) || first
  const selected = automatic && opener
    ? [opener, ...people.filter(p => p !== opener)]
    : people.filter(p => draft.recipients.includes(p.member_id))
  const recipients = automatic ? selected.map(p => p.member_id) : draft.recipients
  const peers = selected.filter(p => p !== lead)
  const lastPanel = panel ? room.posts.findLast(p => p.epoch === room.epoch && p.panel_lead &&
    (p.topic_id ?? undefined) === topic?.id) : undefined
  const previousAdvice = lastPanel?.deliveries.find(t =>
    t.member_id === lastPanel.panel_lead && t.status === "done")?.answer
  // The previous answer only travels as visible, editable text in the new
  // question, never as a hidden attachment or a resumed conversation.
  const opening = previousAdvice ? "上轮综合建议\n" + previousAdvice.replace(/^/gm, "> ") + "\n\n" : ""
  function changeKind(value: string) {
    if (value === "panel" && lead) {
      const reviewers = peers.length >= 2 ? peers : people.filter(p => p !== lead)
      update({ ...draft, kind: "message", panel: true, quote: undefined,
        recipients: [...reviewers.slice(0, 4), lead].map(p => p.member_id) })
    } else {
      update({ ...draft, kind: value as RoomDraft["kind"], panel: false, quote: undefined,
        recipients: panel ? fallback : draft.recipients })
    }
  }
  const saved = topic ? topic.engines : room.engines
  const engines = { ...saved, ...draft.engines }
  const native = draft.native_tools ?? topic?.native_tools ?? room.native_tools
  function update(d: RoomDraft) {
    // Keep the intended audience while another window changes the shared mode.
    const composing = d.kind === "message" && (d.body.trim() || d.quote)
    const next = { ...d, mode: composing ? d.mode ?? mode : undefined }
    drafts.set(key, next)
    setDraft(next)
  }
  const action = usePost<NewPost>(
    room,
    (post) => {
      const recipients = post.kind === "message" && post.recipients.length === 1 ? post.recipients : fallback
      refocus.current = true
      update({ kind: "message", body: "", recipients: automatic ? draft.recipients : recipients,
        opener: draft.opener, engines, native_tools: native })
      latest()
    },
    (unsure) => update({ ...draft, unsure })
  )
  const locked = !!draft.unsure || action.busy || change.busy
  function setMode(next: ReplyMode) {
    const apply = () => {
      action.setError("")
      change.setError("")
      update({ ...draft, mode: next })
    }
    if (next === mode) {
      if (modeChanged) apply()
      return
    }
    void change.run(() => api("/rooms/" + room.id + "/discussion-mode", "PUT", {
      revision: room.revision, topic_id: topic?.id, mode: next,
    }), apply)
  }
  useEffect(() => {
    // The acknowledgement can arrive before React re-enables the textarea.
    if (locked || !refocus.current) return
    refocus.current = false
    if (canRestoreFocus()) input.current?.focus({ preventScroll: true })
  }, [draft, locked])
  const shared = commonGrants(panel ? selected : room.members)
  const mentions = useMentions({
    input,
    files: desk.data.materials.filter((m) => shared.includes(m.id)),
    body: draft.body,
    update: (body) => update({ ...draft, body }),
    locked,
    group: true,
    room: panel ? undefined : room,
  })
  useEffect(() => {
    if (!quote || locked) return
    const turn = room.posts.find((p) => p.id === quote.post)?.deliveries.find((t) => t.id === quote.turn)
    const newDraft: RoomDraft = {
      ...draft,
      quote,
      panel: false,
      kind: "message",
      recipients: turn && mode === "named" ? [turn.member_id] : panel ? fallback : draft.recipients,
      opener: turn && mode === "auto" ? turn.member_id : draft.opener,
    }
    update(newDraft)
    input.current?.focus()
    clear()
  }, [quote, locked])
  const canSend = !action.busy && !change.busy && !modeChanged &&
    (draft.unsure || (draft.body.trim() && (!message || !!recipients.length)))
  function address(recipients: string[]) {
    update(automatic ? { ...draft, opener: recipients[0] } :
      { ...draft, recipients: recipients.length ? recipients : fallback })
    input.current?.focus()
  }
  function send() {
    if (!canSend) return
    void action.send(
      draft.unsure || {
        id: postId(),
        revision: room.revision,
        topic_id: topic?.id,
        body: draft.body.trim(),
        kind: draft.kind,
        panel,
        discussion_mode: message && !panel ? mode : undefined,
        recipients: message ? recipients : [],
        engines: message ? Object.fromEntries(recipients.map(id => [id, engines[id] ?? null])) : undefined,
        native_tools: message && !panel && native,
        quote_post: draft.quote?.turn ? undefined : draft.quote?.post,
        quote_turn: draft.quote?.turn,
      }
    )
  }
  const picker = people.length > 4 || people.some((p) => p.name.length > 5)
  const visible = picker ? selected.slice(0, 2) : people
  return (
    <div className="compose-zone group-zone">
      <div className="compose-width">
        <ErrorNote message={change.error || (modeChanged && !change.busy
          ? "回复模式已改变，请重新选择点名回复或自主讨论。"
          : action.error || (draft.unsure ? "这条消息尚未核对回执。" : ""))} />
        {message && providers.map(name => {
          if (desk.data.runtimes[name].state !== "login") return null
          const affected = selected.filter(m => (engines[m.member_id] || m).runtime === name).map(m => m.name)
          return affected.length ? <LoginNotice key={name} desk={desk} name={name} members={affected} /> : null
        })}
        <div className="composer group-compose">
          {mentions.menu}
          {draft.quote && (
            <div className="quote">
              <span className="ellipsis">{source(room, draft.quote)}</span>
              <Icon label="取消引用" onClick={() => update({ ...draft, quote: undefined })} disabled={locked}>
                <X size={14} />
              </Icon>
            </div>
          )}
          <textarea
            ref={input}
            aria-label={topic ? "任务讨论内容" : "群消息内容"}
            rows={1}
            maxLength={16000}
            disabled={locked}
            placeholder={
              message
                ? !people.length ? "邀请成员后就能讨论" : panel ? "哪一个问题值得独立评议？" :
                  automatic ? "提出问题，让成员接续讨论…" : topic ? "讨论这项任务…" :
                  study ? "想讨论什么，或需要改哪份文件？" : "输入问题，@ 点名成员"
                : draft.kind === "note"
                  ? "写一条群公告…"
                  : "记录决定和理由…"
            }
            value={draft.body}
            {...mentions.field}
            onKeyDown={(e) => {
              if (e.nativeEvent.isComposing || e.keyCode === 229) return
              if (mentions.handleKey(e)) return
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault()
                send()
              }
              if (
                e.key === "@" &&
                message &&
                people.length &&
                (!e.currentTarget.selectionStart || /\s/.test(draft.body[e.currentTarget.selectionStart - 1]))
              ) {
                e.preventDefault()
                pick(true)
              }
            }}
          />
          {panel && lead && <div className="task-recipients">
            <button type="button" aria-label="选择评议人" aria-haspopup="dialog" disabled={locked} onClick={() => pick(true)}>
              <span className="ellipsis">{peers.map(p => p.name).join("、")} 评议 · {lead.name} 综合</span>
              <ChevronDown size={13}/>
            </button>
          </div>}
          {message && !panel && people.length > (topic ? 1 : 0) && (
            <div className="reply-options">
              {people.length > 1 && <div className="reply-mode" role="group" aria-label="回复模式">
                <button type="button" aria-pressed={!automatic} disabled={locked}
                  onClick={() => setMode("named")}>点名回复</button>
                <button type="button" aria-pressed={automatic} disabled={locked}
                  onClick={() => setMode("auto")}>自主讨论</button>
              </div>}
              {automatic && opener && <>
                <button type="button" aria-label={"选择先发言的成员，当前为" + opener.name} className="opener"
                  title={opener.name + " 先发言"}
                  aria-haspopup="dialog" disabled={locked} onClick={() => pick(true)}>
                  <Avatar color={opener.color} size={20} /><span className="ellipsis">{opener.name}</span>
                  <span className="first-label">先说</span><ChevronDown size={13}/>
                </button>
                <span className="hint">全组 {people.length} 人，最多调用 {Math.min(people.length * 2, room.max_deliveries)} 次</span>
              </>}
              {!automatic && !topic && (
                <div className="mentions" role="group" aria-label="接收成员">
                  <span className="hint">回复人</span>
                  {visible.map(p => (
                    <button className="chip" type="button" key={p.member_id} aria-label={"点名" + p.name}
                      aria-pressed={draft.recipients.includes(p.member_id)}
                      title={p.name + " · " + (p.duty || p.role) + " · " + names[(engines[p.member_id] || p).runtime]}
                      onClick={() => address([p.member_id])} disabled={locked}>
                      <Avatar color={p.color} size={20} /><span className="ellipsis">{p.name}</span>
                    </button>
                  ))}
                  {people.length > 1 && <button type="button" className="chip choose-people" aria-label="点名成员"
                    title="选择一位或多位成员" disabled={locked} onClick={() => pick(true)}>
                    <AtSign size={15} />
                    {picker && selected.length > visible.length ? "另 " + (selected.length - visible.length) + " 位" : picker ? "选择成员" : "多人"}
                  </button>}
                </div>
              )}
            </div>
          )}
          {message && !panel && !automatic && topic && people.length > 0 && (
            <div className="task-recipients" role="group" aria-label="接收成员">
              {people.length > 1 ? (
                <button type="button" aria-label="点名成员" aria-haspopup="dialog" disabled={locked}
                  title={"回复人　" + selected.map(p => p.name).join("、")} onClick={() => pick(true)}>
                  {selected[0] && <Avatar color={selected[0].color} size={20}/>}
                  <span className="ellipsis">{selected[0]?.name || "点名成员"}</span>
                  {selected.length > 1 && <span>+{selected.length - 1}</span>}
                  <ChevronDown size={13}/>
                </button>
              ) : <span><Avatar color={people[0].color} size={20}/>{people[0].name}</span>}
            </div>
          )}
          {running && (
            <div className="discussion-running">
              <span className="hint">{panel ? "发起独立评议将停止本轮自主讨论" : "发新问题或切回点名将停止本轮"}</span>
              <button type="button" className="quiet small" disabled={change.busy || action.busy}
                onClick={() => void change.run(() => api("/rooms/" + room.id + "/posts/" + running.id + "/stop",
                  "POST", {revision: room.revision}))}>
                <CircleStop size={15}/>结束本轮
              </button>
            </div>
          )}
          {message && !!selected.length && <div className="turn-picker">
            <RoomPicker key={automatic ? opener?.member_id : "named"}
              desk={desk} people={selected} choices={engines} saved={saved}
              locked={locked} update={engines => update({...draft,engines})} />
            {!panel && <ExecutionPicker native={native} set={native_tools => update({...draft,native_tools})} locked={locked}/>}
          </div>}
          <div className="compose-bar">
            <select
              aria-label="消息类型"
              value={panel ? "panel" : draft.kind}
              disabled={locked}
              onChange={(e) => changeKind(e.target.value)}
            >
              <option value="message">{topic ? "讨论" : "群消息"}</option>
              {lead && people.length >= 3 && <option value="panel">独立评议</option>}
              <option value="note">{topic ? "留记录" : "群公告"}</option>
              {room.kind === "project" && <option value="decision">记录决定</option>}
            </select>
            {!draft.unsure && !people.length && (
              <button className="attach" disabled={locked} onClick={edit}>邀请成员</button>
            )}
            {mentions.button}
            {opening && !draft.body.includes(opening.trim()) && opening.length + draft.body.length <= 16000 && (
              <button type="button" className="quiet study-start" disabled={locked}
                title="把上轮综合原文插入草稿，可修改后再发送"
                onClick={() => {
                  update({ ...draft, body: opening + draft.body })
                  requestAnimationFrame(() => {
                    input.current?.focus()
                    input.current?.setSelectionRange(opening.length, opening.length)
                  })
                }}>带入上轮建议</button>
            )}
            {message && !panel && !!reports.length && !draft.unsure && <button type="button"
              className="quiet cite-return" disabled={locked} aria-label="引用课题交回" title="引用课题交回"
              onClick={() => cite(true)}>
              <FileCheck2 size={16}/><span>引用交回</span>
            </button>}
            {study && message && !panel && !draft.quote && !draft.unsure && (
              <button type="button" className="quiet study-start" disabled={locked} onClick={() =>
                study({ kind: "brief", autonomous: true, fromDraft: draft.body.trim(), onSent: () => {
                  if (drafts.get(key) === draft) update({ ...draft, body: "" })
                } })}>
                <Network size={15} />自主研究
              </button>
            )}
            <span className="spacer" />
            {draft.unsure && (
              <button
                className="quiet small"
                onClick={() => update({ kind: "message", body: "", recipients: fallback })}
                disabled={action.busy}
              >
                放弃重试
              </button>
            )}
            <button
              className="primary send"
              aria-label={draft.unsure ? "用原请求重试" : panel ? "发起独立评议" : topic ? "发送任务讨论" : "发送群消息"}
              title={draft.unsure ? "用原请求重试" : "Enter 发送，Shift + Enter 换行"}
              disabled={!canSend}
              onClick={send}
            >
              {action.busy ? <Busy /> : draft.unsure ? <RotateCcw size={17} /> : <ArrowUp size={20} />}
            </button>
          </div>
        </div>
        {panel && <span className="hint native-hint">
          各自用新会话评议，随后由负责人综合。仅附共同材料（{shared.length} 份），不读聊天记录或工作目录。
        </span>}
        {message && !panel && native && !!selected.length && <span className="hint native-hint">
          联网搜索 · 终端执行 · {room.directory && !room.directory.desktop_only
            ? room.directory.access === "write" ? "可直接修改目录原件" : "共享目录只读"
            : "读写独立工作区"}
        </span>}
        {citing && <ReturnPicker room={room} reports={reports} close={() => cite(false)}
          choose={post => {
            update({ ...draft, quote: { post } })
            cite(false)
            requestAnimationFrame(() => input.current?.focus())
          }} />}
        {picking && (
          <Recipients
            key={mode}
            room={room}
            panel={panel}
            ids={automatic && opener ? [opener.member_id] : draft.recipients}
            opening={automatic}
            close={() => pick(false)}
            save={(recipients) => {
              address(recipients)
              pick(false)
              requestAnimationFrame(() => input.current?.focus())
            }}
          />
        )}
      </div>
    </div>
  )
}

export type Assignment = {
  autonomous?: boolean
  fromDraft?: string
  onSent?: () => void
  question?: ProjectQuestion
  kind: "brief" | "assign_task" | "decision" | "follow_up"
  choice?: string
  ref?: RoomPost
  quote?: RoomDraft["quote"]
  target?: string
  report?: RoomPost
}

export function Proposal({ item, selected = false }: { item: DecisionOption; selected?: boolean }) {
  return (
    <span className="grow">
      <span className="line">
        <strong>{item.label}</strong>
        {item.recommended && <span className="hint">成员建议</span>}
        {selected && <strong className="link">你的选择</strong>}
      </span>
      <span className="impact">{item.impact}</span>
    </span>
  )
}

export function AssignmentForm({
  room,
  desk,
  close,
  plan,
  inline = false,
}: {
  room: Room
  desk: Desk
  close: () => void
  plan: Assignment
  inline?: boolean
}) {
  const [initial] = useState(room)
  const people = initial.members.filter((p) => !p.disabled)
  const [kind, switchTo] = useState(plan.kind)
  const [autonomous, setAutonomous] = useState(!!plan.autonomous)
  const [choice, choose] = useState(plan.choice || "")
  const [member, select] = useState(plan.target || "")
  const [goal, setGoal] = useState<ResearchGoal>()
  const question = plan.question
  const prompt = question?.prompt
  const [memories, chooseNotes] = useState<MemoryNote[]>([])
  const [detailed, editDetails] = useState(plan.ref?.can_close ? "请按原要求正式交回。若无法完成，请说明已有依据和限制。" :
    plan.fromDraft || prompt || question?.title || "")
  const [study, changeStudy] = useState(plan.fromDraft || question?.title || initial.goal)
  const [body, write] = autonomous ? [study, changeStudy] as const : [detailed, editDetails] as const
  function changeAssignment(next: "brief" | "assign_task") {
    if (next === kind) return
    chooseNotes([])
    switchTo(next)
  }
  const [files, setFiles] = useState("")
  const [review, requireReview] = useState(false)
  const [supervise, allowFollowUp] = useState(false)
  const [isolated, isolate] = useState(false)
  const expected = autonomous ? [] : files.split(/\r?\n/).map((name) => name.trim()).filter(Boolean)
  const fileIssue = expected.length > 12
    ? "每项委托最多约定 12 份文件。"
    : new Set(expected.map((name) => name.toLowerCase())).size < expected.length
      ? "文件名不能重复。"
      : ""
  const [unsure, keep] = useState<NewPost>()
  const brief = kind === "brief"
  const direct = kind === "assign_task"
  const newWork = brief || direct
  const [choices, setChoices] = useState<EngineChoices>({})
  const [native, setNative] = useState(true)
  const reviewPermission = native ? initial.native_review_issue : initial.review_issue
  const unsupported = expected.filter((name) =>
    !initial.review_formats.some((ext) => name.toLowerCase().endsWith(ext))
  )
  const reviewIssue = brief && review && !autonomous
    ? reviewPermission || (unsupported.length ? "无法复核 " + unsupported.join("、") + "。请用 UTF-8 文件或可提取文字的 PDF、DOCX、XLSX、PPTX。" : "")
    : ""
  const target = people.find((p) => p.member_id === (brief ? initial.lead_id : member))
  const solo = direct || initial.posts.some((p) => p.id === plan.ref?.root_id && p.kind === "assign_task")
  // A follow-up resumes the requester's original channel. In particular an
  // isolated reviewer cannot inherit the project roster's peer contact grant.
  const prior = plan.ref?.source_turn && kind === "decision"
    ? initial.posts.flatMap((p) => p.deliveries).find((t) => t.id === plan.ref?.source_turn)
    : plan.ref?.deliveries[0]
  function forRequest(person: Participant) {
    const tools = person.tools.filter((t) => {
      if (prior && !prior.session.member.tools.includes(t)) return false
      if (t === "convene") return !solo && person.can_ask
      return !solo || !["request_review", "read_artifact", "replay_python"].includes(t)
    })
    return { ...person, tools }
  }
  const recipient = target && forRequest(target)
  const latest = prior && initial.posts.flatMap(p => p.deliveries).findLast(t => t.session_id === prior.session_id)
  const activeNative = newWork ? native : !!latest?.native_tools
  const savedEngine = latest?.engine
  const activeChoices = recipient ? { [recipient.member_id]: savedEngine ?? null, ...choices } : choices
  const activeRecipient = recipient && forTurn(recipient, activeChoices[recipient.member_id])
  const scope = brief ? people.map(p => p.member_id === activeRecipient?.member_id ? activeRecipient : forRequest(p))
    : activeRecipient ? [activeRecipient] : []
  const selection = useContinuation(initial, plan.report, recipient?.member_id, brief)
  const handoff = selection.draft
  const limits = initial.supervision_limits
  const previous = handoff?.view.goal_follow_ups_used || 0
  const allowance = limits && Math.min(limits.commission, limits.goal - previous)
  const quoteFrom = plan.quote?.turn
    ? initial.posts.find((p) => p.id === plan.quote!.post)?.deliveries.find((t) => t.id === plan.quote?.turn)
        ?.session.member.name
    : "我"
  const action = usePost<NewPost>(
    initial,
    (p) => {
      plan.onSent?.()
      if (!inline) close()
      if (inline && location.hash !== "#room/" + room.id + "/question/" + question?.id) return
      if (location.hash.startsWith("#room/" + room.id)) goRoom(room.id, "tasks", plan.ref?.root_id || p.id)
    },
    keep
  )
  const locked = !!unsure || action.busy
  const stale = room.revision !== initial.revision || room.stage !== initial.stage ||
    (!!question && (room.questions.find(q => q.id === question.id)?.version !== question.version ||
      room.posts.findLast(p => p.project_question?.id === question.id)?.id !==
        initial.posts.findLast(p => p.project_question?.id === question.id)?.id))
  const editor = useRef<HTMLTextAreaElement>(null)
  useEffect(() => {
    if (!inline) return
    const frame = requestAnimationFrame(() => {
      if (!canRestoreFocus()) return
      const field = editor.current
      const first = field?.form?.querySelector<HTMLElement>("select[data-focus]") || field
      first?.focus({ preventScroll: true })
    })
    return () => cancelAnimationFrame(frame)
  }, [inline])
  const mentions = useMentions({
    input: editor, body, update: write, locked: locked || stale, files: [],
    room: newWork ? initial : undefined,
    skills: desk.data.skills.filter(s => recipient?.skills.includes(s.id) &&
      (!prior || prior.session.member.skills.includes(s.id))),
    canRun: activeNative || recipient?.tools.includes("run_python"),
  })
  const answered = kind === "decision" && room.posts.some((p) => p.kind === "decision" && p.reply_to === plan.ref?.id)
  const message = [choice, body.trim()].filter(Boolean).join("\n")
  const tooLong = message.length > 16000
  const blocked = action.busy || !message || tooLong || !recipient || (!unsure &&
    (stale || answered || !!fileIssue || !!reviewIssue || (!!plan.report && !handoff?.goal.question.trim())))
  const label = autonomous ? "开始自主研究" : brief ? "交给负责人" : direct ? "指派任务" : kind === "decision" ? "答复并继续" : plan.ref?.can_close ? "发送催交" : "补充要求"
  const linked = question && { id: question.id, version: question.version }
  const canFollow = brief && limits && (!plan.report || !!handoff)
  const canSwitch = brief && !plan.report && !plan.ref && !plan.quote
  const studyHelp = people.length < 2 ? "本次由负责人独立处理。" :
    !recipient?.can_ask ? "负责人可独立处理或分工，当前未开启同伴咨询和方案复核。" :
      "负责人可直接回答，也可按需分工、请同伴复核。"
  const form = (
      <form
        onKeyDown={e => {
          if (inline && e.key === "Escape" && !e.defaultPrevented && !locked && !e.nativeEvent.isComposing &&
              e.currentTarget.contains(e.target as Node) && !(e.target instanceof HTMLSelectElement)) close()
        }}
        onSubmit={(e) => {
          e.preventDefault()
          if (blocked || !recipient) return
          const routing = newWork ? {
            engines: { [recipient.member_id]: choices[recipient.member_id] ?? null },
            native_tools: native,
          } : recipient.member_id in choices ? { engines: { [recipient.member_id]: choices[recipient.member_id] } } : {}
          if (autonomous) {
            void action.send(unsure || {
              ...routing,
              id: postId(), revision: initial.revision, kind: "brief", recipients: [recipient.member_id],
              body: message, autonomous: true, project_question: linked,
            })
            return
          }
          void action.send(
            unsure || {
              ...routing,
              id: postId(),
              kind,
              body: message,
              choice: choice || undefined,
              revision: initial.revision,
              recipients: [recipient.member_id],
              reply_to: plan.ref?.id,
              quote_post: plan.quote?.turn ? undefined : plan.quote?.post,
              quote_turn: plan.quote?.turn,
              expected_files: newWork && expected.length ? expected : undefined,
              require_review: brief && review ? true : undefined,
              supervise: brief && supervise && allowance > 0 ? true : undefined,
              isolated_review: brief && review && isolated ? true : undefined,
              goal: handoff?.goal || (goal || memories.length
                ? { ...(goal || blankGoal), question: body.trim() } : undefined),
              project_question: linked,
              memories: memories.length ? memories.map(({ id, version }) => ({ id, version })) : undefined,
              continuation: handoff && {
                source_report_id: handoff.view.source_report_id,
                preview_sha256: handoff.view.preview_sha256,
                ...handoff.carry,
              },
            }
          )
        }}
      >
        <div className="dialog-body form-body">
          {question && (inline ? <h2 className="pre">{question.title}</h2> : <strong className="pre">{question.title}</strong>)}
          {!autonomous && newWork && initial.lead_id && (!question?.owner_id || question.owner_id === initial.lead_id) && (
            <div className="segments">
              <button type="button" aria-pressed={brief} disabled={locked} onClick={() => changeAssignment("brief")}>
                负责人自主协作
              </button>
              <button type="button" aria-pressed={direct} disabled={locked} onClick={() => changeAssignment("assign_task")}>
                直接指派
              </button>
            </div>
          )}
          {direct && !question?.owner_id && (
            <label>
              接手人
              <select value={member} required data-focus={!member || undefined} disabled={locked} onChange={(e) => {
                chooseNotes([])
                select(e.target.value)
              }}>
                <option value="">选择成员</option>
                {people.map((p) => (
                  <option key={p.member_id} value={p.member_id}>
                    {p.name} · {p.duty || p.role}
                  </option>
                ))}
              </select>
            </label>
          )}
          {recipient && (
            <div className="line recipient">
              <Avatar color={recipient.color} size={35} />
              <span className="grow">
                <strong>{recipient.name}</strong>　{names[(activeRecipient || recipient).runtime]}
                <span className="hint">
                  {recipient.duty || recipient.role} · {directoryLabel(initial)}
                  {!!recipient.materials.length && " · " + recipient.materials.length + " 份材料"}
                  {!!recipient.library?.length && " · 资料集 " + recipient.library.length + " 份"}
                </span>
              </span>
            </div>
          )}
          {recipient && <div className="turn-picker">
            <RoomPicker desk={desk} people={[recipient]} choices={activeChoices} locked={locked} update={setChoices}
              saved={savedEngine ? { [recipient.member_id]: savedEngine } : undefined}/>
            {newWork && <ExecutionPicker native={native} set={setNative} locked={locked}/>}
            {activeNative && <span className="hint">参与者可联网搜索、读写独立工作区和使用终端。独立复核沿用受限权限。</span>}
          </div>}
          {plan.ref && <p className="pre source-text">{plan.ref.body}</p>}
          {kind === "decision" && plan.ref?.options && (
            <fieldset className="proposals" disabled={locked}>
              <legend>选择方案或另写决定</legend>
              {plan.ref.options.map((item) => (
                <label key={item.label}>
                  <input type="radio" name="choice" checked={choice === item.label} data-focus={choice === item.label || undefined}
                    onChange={() => choose(item.label)} />
                  <Proposal item={item} />
                </label>
              ))}
              <label>
                <input type="radio" name="choice" checked={!choice} onChange={() => choose("")} />
                另写决定
              </label>
            </fieldset>
          )}
          {plan.quote && (
            <div className="source-text pre">
              <b>只带入这条引用 · {quoteFrom}</b>
              <p>{source(initial, plan.quote)}</p>
            </div>
          )}
          <div className="assignment-message">
            <div className="line">
              <label htmlFor="assignment-body" className="grow">
                {autonomous ? "研究问题" : plan.report ? "这次要补查什么" : newWork ? "委托内容" : choice ? "补充说明（可选）" : kind === "decision" ? "你的决定" : "跟进内容"}
              </label>
              {canSwitch && <button type="button" className="link small" disabled={locked}
                onClick={() => {
                  if (!autonomous && detailed && detailed !== prompt && study === (question?.title || initial.goal)) changeStudy(detailed)
                  setAutonomous(!autonomous)
                  editor.current?.focus()
                }}>{autonomous ? "改为详细委托" : "只提研究问题"}</button>}
              {mentions.button}
              {!autonomous && mentions.skillButton}
            </div>
            {mentions.menu}
            <textarea
              id="assignment-body"
              ref={editor}
              required={!choice}
              data-focus={choice ? undefined : true}
              disabled={locked}
              maxLength={16000}
              rows={autonomous ? 4 : plan.report || plan.ref?.options ? 3 : 5}
              value={body}
              {...mentions.field}
              onKeyDown={mentions.handleKey}
              placeholder={autonomous ? "写下你想解决的研究问题…" : plan.report ? "补充了哪些材料，想请成员重新判断什么？" : newWork ? "说明要做什么、需要交回什么和应遵守的限制…" : "告诉成员接下来怎么做…"}
            />
          </div>
          {autonomous && <div className="study-scope">
            <p>{studyHelp}</p>
            <p className="hint">问题和获准摘要可发给同伴的模型服务。最多 {room.max_deliveries} 轮投递，含最多 {limits.commission} 次跟进。
              本次不带入旧会话和记忆，不自动确认研究结论。</p>
          </div>}
          {recipient && (
            <Capabilities desk={desk} person={activeRecipient || recipient} native={activeNative} count={recipient.materials.length + (recipient.library?.length ?? 0)}
              scope={scope} route={solo ? "direct" : "team"}>
              {scope.map((p) => (
                <div key={p.member_id} className="scope-person">
                  <strong>{p.name}</strong>　{names[(activeChoices[p.member_id] || p).runtime]} · {modelLabel(activeChoices[p.member_id] || p, desk.data)}
                  <span className="hint">
                    {p.duty || p.role} · {p.materials.length} 份材料
                    {!!p.library?.length && " · 资料集 " + p.library.length + " 份"}
                    {brief && p.member_id === initial.lead_id ? " · 负责人" : ""}
                    {brief && p.can_ask ? " · 可咨询同伴" : ""}
                    {brief && p.can_ask && p.tools.includes("convene") &&
                      (people.length >= 3 ? " · 可向 2 至 4 人发起专题会商" : " · 同伴不足 2 人，无法会商")}
                  </span>
                  {!activeNative && <span className="hint">{scopeText(p)}</span>}
                  <WorkSummary data={desk.data} work={p} native={activeNative} />
                  {!!p.library?.length && <details>
                    <summary>按需检索的 {p.library.length} 份资料 · 不复制到工作区</summary>
                    {desk.data.materials.filter(f => p.library?.includes(f.id)).map(f => (
                      <button type="button" className="link" key={f.id} onClick={() => desk.preview(f.id)}>
                        {f.name} · {f.sha256.slice(0, 8)}
                      </button>
                    ))}
                  </details>}
                  {desk.data.materials
                    .filter((f) => p.materials.includes(f.id))
                    .map((f) => (
                      <button type="button" className="link" key={f.id} onClick={() => desk.preview(f.id)}>
                        {f.name} · {f.sha256.slice(0, 8)}
                      </button>
                    ))}
                </div>
              ))}
              {brief && !reviewPermission && scope.some(p => p.tools.includes("replay_python")) && (
                <p>复跑会在独立沙箱执行收到的程序，可读取复核人获准的材料。</p>
              )}
              {newWork && !plan.report && !autonomous && <p>本次委托不附带群聊历史。</p>}
            </Capabilities>
          )}
          {plan.report && recipient && <HandoffPreview selection={selection} locked={locked} desk={desk} />}
          {!autonomous && newWork && <div className="assignment-extras">
            {recipient && (!plan.report || (handoff && !handoff.view.restriction)) && (
              <ChooseMemory room={initial} chosen={memories} update={chooseNotes} recipient={recipient.name}
                question={question} locked={locked || stale}
                root={plan.report ? initial.posts.find(p => p.id === plan.report?.root_id) : undefined} />
            )}
            {(canFollow || !plan.report) && (
              <details className="assignment-options">
                <summary>
                  {plan.report ? "自动跟进" : canFollow ? "跟进与判断标准" : inline ? "判断标准" : "判断标准与停止条件"}
                  {canFollow && supervise && allowance > 0 && " · 自动提醒最多 " + allowance + " 轮"}
                  {goal && " · 保存判据"}
                </summary>
                {canFollow && (
                  <div className="expected follow-choice">
                    <label className="review-check">
                      <input type="checkbox" disabled={locked || allowance <= 0} checked={supervise && allowance > 0}
                        onChange={(e) => allowFollowUp(e.target.checked)} aria-describedby="follow-budget" />
                      允许自动跟进
                    </label>
                    <p className="hint" id="follow-budget">
                      {previous > 0 && <>同一目标已用 {previous} 轮。</>}
                      {allowance > 0 ? <>
                        缺交回时最多提醒 {allowance} 轮，计入本次 {room.max_deliveries} 轮投递。同一目标累计最多 {limits.goal} 轮。
                      </> : "自动跟进额度已用完，仍可手动催交。"}
                    </p>
                  </div>
                )}
                {!plan.report && (
                  <div className="expected">
                    <label className="review-check">
                      <input type="checkbox" checked={!!goal} disabled={locked}
                        onChange={(e) => setGoal(e.target.checked ? blankGoal : undefined)} />
                      {question || memories.length ? "补充判据与停止条件" : "保存研究目标与判据"}
                    </label>
                    {goal && <GoalFields goal={goal} set={setGoal} locked={locked} hideQuestion />}
                  </div>
                )}
              </details>
            )}
            <details className="expected">
              <summary>
                {inline ? "交回文件" : "约定交回文件"}{brief && "与复核"}
                {expected.length ? " · " + expected.length + " 份" : !inline && "（可选）"}
                {brief && review && (isolated ? " · 独立会话复核" : " · 需复核")}
              </summary>
              <label>
                交回文件名
                <textarea
                  placeholder={"run.py\ndetail.csv\nsummary.csv"}
                  rows={3}
                  disabled={locked}
                  value={files}
                  onChange={(e) => setFiles(e.target.value)}
                  maxLength={4812}
                />
              </label>
              <p className="hint">每行一个文件名，按 outputs 中的相对路径核对。缺件时仍可提交文字说明。</p>
              {brief && (
                <label className="review-check">
                  <input type="checkbox" disabled={locked} checked={review} onChange={(e) => requireReview(e.target.checked)} />
                  需要独立文件复核
                </label>
              )}
              {brief && review && !reviewPermission && (
                <>
                  {expected.some(name => documentFile.test(name)) && (
                    <p className="hint">Office 和 PDF 只复核提取的文字，可能含隐藏的单元格。图表、版式和公式结果请另行核对。</p>
                  )}
                  <label className="review-check">
                    <input type="checkbox" disabled={locked} checked={isolated} onChange={(e) => isolate(e.target.checked)} />
                    每次送审新开独立会话
                  </label>
                  <p className="hint">
                    {isolated
                      ? "不带入复核人此前的对话。复核人仍可看到送审要求、指定文件和获准材料。"
                      : "由作者以外的同伴复核，沿用该成员在本次委托中的会话。"}
                  </p>
                </>
              )}
            </details>
          </div>}
          <ErrorNote message={fileIssue || reviewIssue} />
          {!autonomous && brief && <p className="hint">负责人可向同伴及其模型服务转述委托。最多 {room.max_deliveries} 轮投递。</p>}
          {stale && !unsure && <p className="note" role="alert">
            {inline ? "课题或委托已更新。草稿保留在本页，请回到概览核对后再委托。" : "课题安排已变化，请关闭后重新核对。"}
          </p>}
          {!unsure && answered && <p className="note" role="alert">这条请示已在其他窗口答复。此处的内容未发送。</p>}
          {tooLong && <p className="note" role="alert">方案和补充说明合计不能超过 16000 个字符。</p>}
          <ErrorNote message={action.error} />
        </div>
        <div className="actions">
          <button type="button" className="secondary" onClick={close} disabled={action.busy}>
            {unsure ? "放弃重试" : "取消"}
          </button>
          {inline && stale && !unsure ? <button type="button" className="primary" onClick={() => goRoom(room.id)}>查看概览</button> :
          <button className="primary" disabled={blocked}>
            {action.busy ? <Busy /> : unsure ? <RotateCcw size={15} /> : <Send size={15} />}
            {unsure ? "用原请求重试" : label}
          </button>}
        </div>
      </form>
  )
  if (inline) return <section className="assign question-work" aria-label="委托课题任务">{form}</section>
  return (
    <Dialog title={autonomous ? "自主研究" : plan.report ? "继续这个问题" : newWork ? "发起委托" : label}
      close={close} busy={action.busy} className={plan.report ? "assign continuing" : "assign"}>
      {form}
    </Dialog>
  )
}
