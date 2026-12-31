import { useState } from "react"
import { createPortal } from "react-dom"
import { useQuery } from "@tanstack/react-query"
import { ArrowUpRight, Bookmark, ChevronLeft, ChevronRight, History, Plus, Search, X } from "lucide-react"
import {
  api, goPost, goRoom, recordId, showTime, useAction,
  type MemoryNote, type ProjectQuestion, type Room, type RoomPost,
} from "./api"
import { Busy, Dialog, ErrorNote, Icon, type Desk } from "./shared"
import { draftsIn, DraftRows } from "./MemoryDrafts"
import "./memory.css"

type Scope = { room?: Room; question?: ProjectQuestion; root?: RoomPost; source?: RoomPost; desk?: Desk }
type SelectNotes = { chosen: MemoryNote[]; update: (items: MemoryNote[]) => void }
const headings = { team: "团队约定", project: "课题记忆", question: "任务记忆" }
const labelOf = (note: MemoryNote) => note.root_id ? "委托记忆" : headings[note.scope]

function sourceFor(room: Room | undefined, note: MemoryNote) {
  return room?.posts.find(p => p.id === (note.source_post || note.root_id))
}

function Origin({ room, note, close }: { room?: Room; note: MemoryNote; close: () => void }) {
  const src = sourceFor(room, note)
  if (!room || !src) return null
  return (
    <button type="button" className="link small" onClick={() => {
      close()
      if (["note", "message", "decision"].includes(src.kind) && src.root_id === src.id) goPost(room.id, src.id)
      else goRoom(room.id, "tasks", src.root_id, src.id)
    }}>查看出处<ArrowUpRight size={14} /></button>
  )
}

function EditNote({ room, question, root, source, existing, close }: Scope & { existing?: MemoryNote; close: () => void }) {
  const [id] = useState(() => existing?.id || recordId())
  const [revision] = useState(room?.revision)
  const [body, write] = useState(existing?.body || "")
  const [showVersions, toggle] = useState(false)
  const [retired, retire] = useState(existing?.retired || false)
  const roomId = existing ? existing.room_id : room?.id
  const [share, setShare] = useState("task")
  const related = room?.questions.find(q => q.id === root?.project_question?.id)
  const qid = existing ? existing.question_id : share === "question" ? related?.id : question?.id
  const rootId = existing ? existing.root_id : share === "task" ? root?.id : undefined
  const post = existing ? existing.source_post : source?.id
  const label = !roomId ? "团队约定" : qid ? "任务记忆" : rootId ? "委托记忆" : "课题记忆"
  const action = useAction()
  const versions = useQuery({
    queryKey: ["memory-versions", roomId, id],
    queryFn: () => api<MemoryNote[]>("/memories/" + id + (roomId ? "?room_id=" + roomId : "")),
    enabled: showVersions,
  })
  const original = room?.posts.find(p => p.id === (post || rootId))
  const stale = !!roomId && room?.revision !== revision
  const unchanged = existing && !existing.outdated && retired === existing.retired && body.trim() === existing.body
  const blocked = action.busy || stale || !body.trim() || unchanged
  const save = () => action.run(() => api("/memories", "POST", {
    id, version: existing?.version || 0, body, retired,
    room_id: roomId, room_revision: roomId ? revision : undefined,
    question_id: qid, root_id: rootId, source_post: post,
  }), close)
  return (
    <Dialog title={source ? "记下要点" : (existing ? "编辑" : "添加") + label}
      close={close} busy={action.busy} className="note-edit">
      <form onSubmit={e => { e.stopPropagation(); e.preventDefault(); if (!blocked) void save() }}>
        <div className="dialog-body form-body">
          {source && root && !existing ? <label>下次可在哪些委托中选用
            <select value={share} onChange={e => setShare(e.target.value)} disabled={action.busy}>
              <option value="task">仅从这份报告继续研究时</option>
              {related && <option value="question">同一任务下的委托</option>}
              <option value="project">这个课题的所有委托</option>
            </select>
            <span className="hint">只保存你写下的要点，原文留在出处。</span>
          </label> : <p className="note-context">
            {!roomId ? "所有课题都可以选用这条约定。" :
              qid ? room?.questions.find(q => q.id === qid)?.title :
                rootId ? "只有继续这项委托时才能选用。" : "只供「" + room?.title + "」选用。"}
          </p>}
          {original && <details className="record-history">
            <summary>来源 · {showTime(original.created_at, true)}</summary>
            <p className="pre">{original.body}</p>
          </details>}
          <label>记忆内容
            <textarea data-focus required rows={5} maxLength={600} value={body} disabled={action.busy}
              placeholder={roomId ? "保留什么判断？什么情况下需要复查？" : "例如，注明文献的检索范围和日期。"}
              onChange={e => write(e.target.value)} />
          </label>
          {existing?.outdated && <p className="note warning">授权已变。保存后将按当前课题范围重新确认这条记录。</p>}
          {existing && <>
            <label className="line">
              <input type="checkbox" checked={retired} disabled={action.busy} onChange={e => retire(e.target.checked)} />
              停用这条记忆
            </label>
            {retired && <span className="hint">保留此前版本，不再用于新委托。已经发送的内容无法撤回。</span>}
            <details className="record-history" onToggle={e => toggle(e.currentTarget.open)}>
              <summary><History size={15} />修改记录 · 第 {existing.version} 版</summary>
              {showVersions && (versions.isError ? (
                <ErrorNote message={versions.error.message}>
                  <button type="button" className="link" onClick={() => void versions.refetch()}>重试</button>
                </ErrorNote>
              ) : versions.data?.map(m => <div key={m.version}>
                <span className="hint">第 {m.version} 版 · {showTime(m.created_at, true)}{m.retired && " · 已停用"}</span>
                <p className="pre">{m.body}</p>
              </div>) || <Busy />)}
            </details>
          </>}
          <ErrorNote message={stale ? "课题已更新，请核对新范围后再保存。" : action.error} />
        </div>
        <div className="actions">
          <button type="button" className="secondary" onClick={close} disabled={action.busy}>取消</button>
          <button type="submit" className="primary" disabled={!!blocked}>
            {action.busy && <Busy />}{retired ? "保存并停用" : existing?.retired ? "恢复使用" : existing?.outdated ? "按当前范围保存" : "保存记忆"}
          </button>
        </div>
      </form>
    </Dialog>
  )
}

type Page = { items: MemoryNote[]; next: number | null }
function Notes({ room, question, root, desk, close, select }: Scope & { close: () => void; select?: SelectNotes }) {
  const [edit, setEdit] = useState<MemoryNote | "add">()
  const [query, search] = useState("")
  const [retired, showRetired] = useState(false)
  const [tab, setTab] = useState<"saved" | "pending" | "dismissed">("saved")
  const drafts = desk && !select ? draftsIn(room, question, root) : []
  const pending = drafts.filter(p => p.draft?.state === "pending")
  const dismissed = drafts.filter(p => p.draft?.state === "dismissed")
  const saved = tab === "saved"
  const [offset, go] = useState(0)
  const [picked, pick] = useState(select?.chosen || [])
  const specific = !!(question || root)
  const scope = {
    room_id: room?.id, question_id: question?.id, root_id: root?.id,
    view: select ? "available" : retired ? "retired" : "all", query: query.trim(), offset,
    local_only: !select && specific,
  }
  const data = useQuery({
    queryKey: ["memory-list", scope],
    queryFn: () => api<Page>("/memories/search", "POST", scope),
    enabled: saved,
  })
  const heading = !room ? "团队约定" : question ? "任务记忆" : root ? "委托记忆" : "研究记忆"
  const writable = !select && room?.stage !== "archived"
  const add = !room ? "团队约定" : specific ? heading : "课题记忆"
  const [pages, setPages] = useState<number[]>([])
  function reset() { setPages([]); go(0) }
  function remove(id: string) { pick(picked.filter(n => n.id !== id)) }
  return (
    <Dialog title={select ? "选择记忆" : heading} className="memory-list" close={close}>
      <div className="dialog-body">
        {drafts.length > 0 && <div className="segments memory-tabs" role="group" aria-label="记忆状态">
          {(["saved", "pending", "dismissed"] as const).map(value => (
            <button key={value} type="button" aria-pressed={value === tab}
              onClick={() => { setTab(value); reset(); search(""); showRetired(false) }}>
              {value === "saved" ? "已保存" : value === "pending" ? "待确认 " + pending.length : "已搁置 " + dismissed.length}
            </button>
          ))}
        </div>}
        <div className="memory-filter">
          <label className="memory-search">
            <Search size={16} />
            <input type="search" placeholder={saved ? "搜索记忆原文" : "搜索草稿或成员"} aria-label={saved ? "搜索记忆原文" : "搜索草稿或成员"} data-focus value={query} maxLength={100}
              onChange={e => { reset(); search(e.target.value) }} />
          </label>
          {saved && !select && <button type="button" className="quiet" aria-pressed={retired}
            onClick={() => { reset(); showRetired(!retired) }}>{retired ? "查看使用中的记忆" : "查看已停用的记忆"}</button>}
        </div>
        {select && <p className="hint">仅把勾选的文字和版本交给这次的接收人。</p>}
        {!saved && room && desk ? <DraftRows room={room} desk={desk} query={query}
          items={tab === "pending" ? pending : dismissed} /> : data.isPending ? <Busy>读取记忆…</Busy> : data.isError ? (
          <ErrorNote message={data.error.message}>
            <button type="button" className="link" onClick={() => void data.refetch()}>重试</button>
          </ErrorNote>
        ) : (
          <>
            {!data.data.items.length && <p className="empty">
              {query.trim() ? "没有匹配的记录，试试更短的原词。" : retired ? "没有停用的记录。" :
                select ? "当前范围没有可用记忆。" : "还没有" + heading + "。"}
            </p>}
            {data.data.items.map(m => {
              const previous = picked.find(n => n.id === m.id)
              const origin = room?.questions.find(q => q.id === m.question_id)
              return (
                <article key={m.id} className="memory-row">
                  <div className="line">
                    <span className="hint grow">{labelOf(m)} · 第 {m.version} 版 · {showTime(m.created_at, true)}</span>
                    {!select && <Origin room={room} note={m} close={close} />}
                    {writable && <button type="button" className="link small" onClick={() => setEdit(m)}>编辑</button>}
                  </div>
                  {origin && !question && <div className="hint">{origin.title}</div>}
                  {select ? <label>
                    <input type="checkbox" checked={!!previous} disabled={!previous && picked.length >= 6}
                      onChange={() => previous ? remove(m.id) : pick([...picked, m])} />
                    <span className="pre">{m.body}</span>
                  </label> : <p className="pre">{m.body}</p>}
                  {previous && previous.version !== m.version && <span className="warn-text">所选版本已变化，请取消后重新选择。</span>}
                  {m.outdated && <span className="warn-text">授权已变，待重新确认</span>}
                </article>
              )
            })}
          </>
        )}
        {saved && (!!offset || data.data?.next != null) && <div className="memory-paging">
          <button type="button" className="quiet" disabled={!pages.length} onClick={() => {
            go(pages.at(-1) || 0); setPages(pages.slice(0, -1))
          }}><ChevronLeft size={15} />上一页</button>
          <button type="button" className="quiet" disabled={data.data?.next == null}
            onClick={() => { setPages([...pages, offset]); go(data.data!.next!) }}>下一页<ChevronRight size={15} /></button>
        </div>}
      </div>
      <div className="actions">
        {select ? <>
          <span className="grow hint">已选 {picked.length} / 6</span>
          <button type="button" className="secondary" onClick={close}>取消</button>
          <button type="button" className="primary" onClick={() => { select.update(picked); close() }}>确认选择</button>
        </> : <>
          <button type="button" className="secondary" onClick={close}>返回</button>
          {saved && writable && !retired && <button type="button" className="primary" onClick={() => setEdit("add")}>
            <Plus size={16} />添加{add}
          </button>}
        </>}
      </div>
      {edit && <EditNote room={room} question={question} root={root} existing={edit === "add" ? undefined : edit}
        close={() => setEdit(undefined)} />}
    </Dialog>
  )
}

export function MemoryButton({ label, ...scope }: Scope & { label: string }) {
  const [open, show] = useState(false)
  const count = scope.desk && draftsIn(scope.room, scope.question, scope.root).filter(p => p.draft?.state === "pending").length
  const close = () => show(false)
  return <>
    <button type="button" className="link memory-link" aria-label={label}
      aria-description={count ? count + " 条草稿待确认" : undefined} onClick={() => show(true)}>
      <Bookmark size={15} />{label}{!!count && <span className="draft-count">{count} 待确认</span>}
    </button>
    {open && createPortal(scope.source
      ? <EditNote {...scope} close={close} />
      : <Notes {...scope} close={close} />, document.body)}
  </>
}

export function ChooseMemory({ chosen, update, locked, recipient, ...scope }: Scope & SelectNotes & {
  locked: boolean; recipient: string
}) {
  const [open, show] = useState(false)
  return <div className="memory-choice">
    <button type="button" className="link" disabled={locked} onClick={() => show(true)}>
      <Bookmark size={15} />{chosen.length ? "调整记忆" : "选择记忆"}
    </button>
    {!!chosen.length && <span className="hint">本次交给 {recipient} · {chosen.length} 条</span>}
    {chosen.map(note => <div className="memory-selected" key={note.id}>
      <span className="grow"><span className="hint">{labelOf(note)} · 第 {note.version} 版</span>
        <span className="pre">{note.body}</span></span>
      <Icon label="移除这条记忆" disabled={locked} onClick={() => update(chosen.filter(m => m.id !== note.id))}><X size={15} /></Icon>
    </div>)}
    {open && createPortal(<Notes {...scope} select={{ chosen, update }} close={() => show(false)} />, document.body)}
  </div>
}

type Selected = NonNullable<RoomPost["memories"]>[number]

function sentNote(root: RoomPost, note: Selected) {
  return root.deliveries.some(t => t.attempts?.some(a =>
    a.sent_at && a.scope.memories?.some(m => m.id === note.id && m.version === note.version)
  ))
}

export function memoryChanged(root?: RoomPost) {
  return root?.memories?.some(m => m.latest_version > m.version && sentNote(root, m))
}

function NewVersion({ note }: { note: Selected }) {
  const [open, toggle] = useState(false)
  const versions = useQuery({
    queryKey: ["memory-versions", note.room_id, note.id, note.latest_version],
    queryFn: () => api<MemoryNote[]>("/memories/" + note.id + (note.room_id ? "?room_id=" + note.room_id : "")),
    enabled: open,
  })
  const newest = versions.data?.[0]
  return <details className="record-history" onToggle={e => toggle(e.currentTarget.open)}>
    <summary>{note.now_retired ? "已停用" : "查看新版"} · 第 {note.latest_version} 版</summary>
    {open && (versions.isError ? <ErrorNote message={versions.error.message}>
      <button type="button" className="link" onClick={() => void versions.refetch()}>重试</button>
    </ErrorNote> : newest ? <>
      <span className="hint">第 {newest.version} 版 · {showTime(newest.created_at, true)}</span>
      <p className="pre">{newest.body}</p>
    </> : <Busy />)}
  </details>
}

export function SelectedMemory({ root }: { root: RoomPost }) {
  if (!root.memories?.length) return null
  const sent = root.deliveries.some(t => t.attempts?.some(a => a.sent_at))
  return <details className="record-history">
    <summary>委托选用的记忆 · {root.memories.length} 条
      {memoryChanged(root) && <span className="warn-text">　所用记忆有变化</span>}
    </summary>
    {root.memories.map(note => {
      const status = sentNote(root, note) ? "已发出" : sent ? "未随本次委托发出" : "尚未确认是否发出"
      return <div key={note.id}>
        <span className="hint">{labelOf(note)} · 第 {note.version} 版 · {status}</span>
        <p className="pre">{note.body}</p>
        {note.latest_version > note.version && <NewVersion note={note} />}
      </div>
    })}
  </details>
}
