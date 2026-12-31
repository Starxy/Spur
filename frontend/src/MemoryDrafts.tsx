import { useState } from "react"
import { createPortal } from "react-dom"
import { useQuery } from "@tanstack/react-query"
import { BookOpenCheck } from "lucide-react"
import {
  api, historical, showTime, useAction, type DraftSource, type MemoryNote, type ProjectQuestion, type Room, type RoomPost,
} from "./api"
import { FindingEntry, RunLink } from "./ResearchLog"
import { Busy, Dialog, ErrorNote, type Desk } from "./shared"
import { RunHistory } from "./Turn"

type Context = { room: Room; desk: Desk; post: RoomPost }
const relation = { cited: "明确引用", received: "收到的结果和答复", activity: "本轮其他记录" }
const labels = { pending: "核对草稿", dismissed: "已搁置", accepted: "已采纳草稿" }
function author(room: Room, post: RoomPost) {
  const name = historical(room, post, post.sender_id)?.name
  const type = post.kind === "submit_report" ? "报告" : post.kind === "submit_result" ? "任务结果" : "答复"
  return (name || "成员") + " · " + type + " #" + post.seq
}

function Entry({ room, post, desk, source }: Context & { source: DraftSource }) {
  const unavailable = <p className="warn-text">记录已变或不可用 · {source.id.slice(0, 8)}</p>
  if (source.kind === "post") {
    const reply = room.posts.find(p => p.id === source.id && p.root_id === post.root_id && p.seq < post.seq)
    if (!reply || reply.draft?.changed || (reply.draft && reply.draft.post_sha256 !== source.sha256)) return unavailable
    return <details className="record-history">
      <summary>{author(room, reply)} · {showTime(reply.created_at, true)}</summary>
      <p className="pre">{reply.body}</p>
      {reply.evidence?.limitations && <p>限制　{reply.evidence.limitations}</p>}
      <Sources room={room} post={reply} desk={desk} />
    </details>
  }
  const turn = room.posts.filter(p => p.root_id === post.root_id)
    .flatMap(p => p.deliveries).find(t => t.id === source.turn_id && t.member_id === post.sender_id)
  if (!turn) return unavailable
  if (source.kind === "research") {
    const run = turn.research?.find(r => r.id === source.id && r.sha256 === source.sha256)
    return run ? <RunLink desk={desk} run={run} /> : unavailable
  }
  if (source.kind === "finding") {
    const item = turn.findings?.find(r => r.id === source.id)
    return item ? <FindingEntry desk={desk} note={item} /> : unavailable
  }
  const run = turn.experiments.find(r => r.id === source.id && r.sha256 === source.sha256)
  return run ? <RunHistory turn={{ ...turn, experiments: [run] }} /> : unavailable
}

export function Sources(props: Context) {
  const [open, toggle] = useState(false)
  const links = props.post.draft?.sources
  if (!links?.length) return null
  return <details className="record-history draft-sources" onToggle={e => toggle(e.currentTarget.open)}>
    <summary>来源与记录 · {links.length} 项</summary>
    {open && (["cited", "received", "activity"] as const).map(kind => {
      const group = links.filter(s => s.relation === kind)
      return group.length ? <section key={kind}>
        <h4>{relation[kind]}</h4>
        {group.map(source => <Entry key={source.id} {...props} source={source} />)}
      </section> : null
    })}
  </details>
}

export function draftsIn(room?: Room, question?: ProjectQuestion, root?: RoomPost) {
  if (!room) return []
  const roots = question && new Set(room.posts.filter(p => p.project_question?.id === question.id).map(p => p.id))
  return room.posts.filter(p => p.draft && (!root || p.root_id === root.id) && (!roots || roots.has(p.root_id))).reverse()
}

function Review({ room, desk, post, close }: Context & { close: () => void }) {
  const draft = post.draft!
  const root = room.posts.find(p => p.id === post.root_id)!
  const question = room.questions.find(q => q.id === root.project_question?.id)
  const [revision] = useState(room.revision)
  const [version] = useState(draft.version)
  const [scope, share] = useState("task")
  const [body, write] = useState(draft.body)
  const [compare, show] = useState(false)
  const outdated = draft.changed || post.epoch !== room.epoch
  const changed = version !== draft.version || revision !== room.revision
  const pending = draft.state === "pending"
  const action = useAction()
  const editable = pending && !outdated && room.stage !== "archived" && !changed
  const update = (choice: "accept" | "dismiss" | "restore") => action.run(() =>
    api("/memories/review", "POST", {
      room_id: room.id, room_revision: revision, post_id: post.id, version, action: choice,
      ...(choice === "accept" ? { body, scope } : {}),
    }), close)
  const note = useQuery({
    queryKey: ["memory-versions", room.id, draft.note_id],
    queryFn: () => api<MemoryNote[]>("/memories/" + draft.note_id + "?room_id=" + room.id),
    enabled: !!draft.note_id,
  })
  const saved = note.data?.[0]
  const canAccept = editable && !!body.trim() && !action.busy
  return (
    <Dialog title={pending ? "核对记忆草稿" : labels[draft.state]} className="note-edit draft-review"
      busy={action.busy} close={close}>
      <form onSubmit={e => { e.preventDefault(); e.stopPropagation(); if (canAccept) void update("accept") }}>
        <div className="dialog-body form-body">
          <div className="draft-original">
            <div className="hint">{author(room, post)} · {showTime(post.created_at, true)}</div>
            <p className="summary-line">{root.body}</p>
            <details className="record-history">
              <summary>查看原文</summary>
              <p className="pre">{post.body}</p>
              <span className="hint">原文 SHA-256　{draft.post_sha256}</span>
            </details>
            {post.evidence?.limitations && <p className="pre warn-text">限制　{post.evidence.limitations}</p>}
            <Sources room={room} desk={desk} post={post} />
          </div>
          {outdated && <p className="note warning">授权或原文已变，旧稿仅供核查。</p>}
          <label>{draft.mode === "excerpt" ? "自动摘录" : "成员提炼的要点"}
            <textarea data-focus required rows={5} value={body} maxLength={600} readOnly={!editable}
              disabled={action.busy} onChange={e => write(e.target.value)} />
          </label>
          {editable && <>
            {body !== draft.body && <details className="record-history" onToggle={e => show(e.currentTarget.open)}>
              <summary>对照原草稿</summary>{compare && <p className="pre">{draft.body}</p>}
            </details>}
            <label>下次可在哪些委托中选用
              <select value={scope} disabled={action.busy} onChange={e => share(e.target.value)}>
                <option value="task">仅在继续这次委托时</option>
                {question && <option value="question">同一任务 · {question.title}</option>}
                <option value="project">这个课题的所有委托</option>
              </select>
              <span className="hint">采纳后保留原稿和出处。只有你在委托中选用，接收人才会看到记忆内容。</span>
            </label>
          </>}
          {draft.note_id && (note.isError ? <ErrorNote message={note.error.message}>
            <button type="button" className="link" onClick={() => void note.refetch()}>重试</button>
          </ErrorNote> : saved ? <section className="draft-original">
            <div className="hint">已保存 · 第 {saved.version} 版{saved.retired && " · 已停用"}</div>
            <p className="pre">{saved.body}</p>
          </section> : <Busy />)}
          <ErrorNote message={changed ? "课题或草稿已有更新，请返回后重新核对。" : action.error} />
        </div>
        <div className="actions">
          <button type="button" className="secondary" disabled={action.busy} onClick={close}>返回</button>
          {room.stage !== "archived" && !changed && (pending ? <>
            <button type="button" className="quiet" disabled={action.busy} onClick={() => void update("dismiss")}>搁置</button>
            {editable && <button type="submit" className="primary" disabled={!canAccept}>采纳为记忆</button>}
          </> : draft.state === "dismissed" &&
            <button type="button" className="primary" disabled={action.busy} onClick={() => void update("restore")}>恢复待确认</button>)}
        </div>
      </form>
    </Dialog>
  )
}

export function DraftButton(props: Context) {
  const [open, show] = useState(false)
  if (!props.post.draft) return null
  return <>
    <button type="button" className="link" onClick={() => show(true)}>
      <BookOpenCheck size={15} />{labels[props.post.draft.state]}
    </button>
    {open && createPortal(<Review {...props} close={() => show(false)} />, document.body)}
  </>
}

export function DraftRows({ room, desk, items, query }: {
  room: Room; desk: Desk; items: RoomPost[]; query: string
}) {
  const matches = items.filter(p => (p.draft!.body + " " + author(room, p)).toLowerCase().includes(query.trim().toLowerCase()))
  return <>
    <p className="hint">草稿只供你核对，不会随新委托发送。</p>
    {!matches.length && <p className="empty">{query ? "没有匹配的草稿。" : "这里还没有草稿。"}</p>}
    {matches.map(post => (
      <article className="memory-row" key={post.id}>
        <div className="line">
          <span className="hint grow">{author(room, post)} · {showTime(post.created_at, true)}</span>
          <DraftButton room={room} desk={desk} post={post} />
        </div>
        <p className="pre">{post.draft!.body}</p>
        {(post.draft!.changed || post.epoch !== room.epoch) && <span className="warn-text">授权或原文已变，仅供核查</span>}
      </article>
    ))}
  </>
}
