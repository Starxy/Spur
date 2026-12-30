import { useState } from "react"
import { useQuery } from "@tanstack/react-query"
import { ArrowRight, History, Save } from "lucide-react"
import { api, goRoom, recordId, showTime, useAction, type ProjectQuestion, type Room, type RoomPost } from "./api"
import { Busy, Dialog, ErrorNote, type Desk } from "./shared"
import { finished } from "./taskProgress"
import { MemoryButton } from "./Memory"

function Versions({ room, item }: { room: Room; item: ProjectQuestion }) {
  const [open, toggle] = useState(false)
  const versions = useQuery({
    queryKey: ["question-history", room.id, item.id, item.version],
    queryFn: () => api<ProjectQuestion[]>("/rooms/" + room.id + "/questions/" + item.id),
    enabled: open,
  })
  return (
    <details className="record-history" onToggle={e => toggle(e.currentTarget.open)}>
      <summary><History size={15} />修改记录 · 第 {item.version} 版</summary>
      {open && (versions.isError ? (
        <ErrorNote message={versions.error.message}>
          <button type="button" className="link" onClick={() => void versions.refetch()}>重试</button>
        </ErrorNote>
      ) : versions.data?.map(v => {
        const owner = room.versions.flatMap(s => s.settings.members).find(m => m.member_id === v.owner_id)
        return <div key={v.version}>
          <span className="hint">第 {v.version} 版 · {showTime(v.updated_at, true)} · {owner?.name || "未分派"}</span>
          <strong>{v.phase && v.phase + " · "}{v.title}</strong>
          {v.prompt && <p className="pre">{v.prompt}</p>}
          {v.resolution && <p className="pre">结论　{v.resolution}</p>}
        </div>
      }) || <Busy />)}
    </details>
  )
}

export type DraftQuestion = Pick<ProjectQuestion, "id" | "version" | "title" | "phase" | "owner_id" | "prompt" | "resolution">

function saveQuestion(room: Room, revision: number, draft: DraftQuestion) {
  return api("/rooms/" + room.id + "/questions", "POST", { ...draft, revision })
}

export function Conclusion({ room, question, close }: {
  room: Room; question: ProjectQuestion; close: () => void
}) {
  const [revision] = useState(room.revision)
  const [initial] = useState(question)
  const [resolution, write] = useState("")
  const action = useAction()
  const { id, version, title, phase, owner_id, prompt } = initial
  const stale = room.revision !== revision || room.stage !== "active" ||
    room.questions.find(q => q.id === id)?.version !== version ||
    room.posts.some(p => p.project_question?.id === id && !finished(room, p))
  const disabled = stale || !resolution.trim() || action.busy
  return (
    <Dialog title="记录结论" close={close} busy={action.busy}>
      <form onSubmit={e => {
        e.preventDefault()
        if (!disabled) void action.run(() => saveQuestion(room, revision, { id, version, title, phase, owner_id, prompt, resolution }), close)
      }}>
        <div className="dialog-body form-body">
          <strong className="pre">{title}</strong>
          <label>我的结论
            <textarea data-focus required rows={5} value={resolution} maxLength={1500} disabled={action.busy}
              onChange={e => write(e.target.value)} placeholder="保存后，这个问题将标记为已解决。" />
          </label>
          <ErrorNote message={stale ? "问题或分工已更新，请核对后再记录结论。当前输入已保留。" : action.error} />
        </div>
        <div className="actions">
          <button type="button" className="secondary" onClick={close} disabled={action.busy}>取消</button>
          <button className="primary" disabled={disabled}>{action.busy && <Busy />}保存结论</button>
        </div>
      </form>
    </Dialog>
  )
}

export function QuestionEditor({ room, desk, item, tasks, close, phase, owner }: {
  room: Room
  desk: Desk
  item?: ProjectQuestion
  tasks: RoomPost[]
  phase?: string
  owner?: string
  close: () => void
}) {
  const [revision] = useState(room.revision)
  const [version] = useState(item?.version || 0)
  const [record, set] = useState<DraftQuestion>(() => ({
    id: item?.id || recordId(), version,
    title: item?.title || "", phase: item?.phase ?? phase ?? "",
    owner_id: item ? item.owner_id : owner || null,
    prompt: item?.prompt || "", resolution: item?.resolution || "",
  }))
  const action = useAction()
  const owners = room.members.filter(m => !m.disabled)
  const ownerGone = record.owner_id && !owners.some(m => m.member_id === record.owner_id)
  const phaseNames = [...new Set(room.questions.map(q => q.phase).filter(Boolean))]
  const running = tasks.find(t => !finished(room, t))
  const stale = room.revision !== revision || (item && version !== item.version)
  const readOnly = room.stage === "archived" || !!running
  const publish = () => action.run(() => saveQuestion(room, revision, record), close)
  return (
    <Dialog title={readOnly ? "研究问题" : item ? "编辑研究问题" : "添加研究问题"}
      close={close} busy={action.busy} className="question-editor">
      <form onSubmit={e => {
        e.preventDefault()
        if (!readOnly && !stale && !ownerGone && record.title.trim()) void publish()
      }}>
        <div className="dialog-body form-body">
          {running && <p className="hint">委托结束后可修改问题和分工。</p>}
          <label>研究问题
            <input required data-focus={!readOnly || undefined} value={record.title} maxLength={140}
              disabled={readOnly || action.busy} onChange={e => set({ ...record, title: e.target.value })} />
          </label>
          <div className="form-grid">
            <label>阶段
              <input list="phase-options" maxLength={32} value={record.phase}
                disabled={readOnly || action.busy} placeholder="如文献调研"
                onChange={e => set({ ...record, phase: e.target.value })} />
              <datalist id="phase-options">{phaseNames.map(p => <option key={p}>{p}</option>)}</datalist>
            </label>
            <label>接手人
              <select disabled={readOnly || action.busy} value={record.owner_id || ""}
                onChange={e => set({ ...record, owner_id: e.target.value || null })}>
                <option value="">待分派</option>
                {ownerGone && <option disabled value={record.owner_id!}>原成员已离开</option>}
                {owners.map(p => <option key={p.member_id} value={p.member_id}>{p.name} · {p.role}</option>)}
              </select>
            </label>
          </div>
          <label>委托草稿
            <textarea rows={4} value={record.prompt} disabled={readOnly || action.busy} maxLength={4000}
              placeholder="希望对方查什么，交回哪些依据？" onChange={e => set({ ...record, prompt: e.target.value })} />
          </label>
          <label>我的结论
            <textarea rows={3} value={record.resolution} disabled={readOnly || action.busy} maxLength={1500}
              placeholder="写下结论后，这个问题会归入已解决" onChange={e => set({ ...record, resolution: e.target.value })} />
          </label>
          {item?.resolution && !readOnly && <button type="button" className="link reopen"
            onClick={() => set({ ...record, resolution: record.resolution ? "" : item.resolution })}>
            {record.resolution ? "重新打开问题" : "还原上次结论"}
          </button>}
          {item && <>
            {tasks.map(t =>
              <button type="button" className="history-jump" key={t.id} onClick={() => goRoom(room.id, "tasks", t.id)}>
                <span className="grow ellipsis">{t.body}</span>
                <time>{showTime(t.created_at, true)}</time><ArrowRight size={15} />
              </button>
            )}
            <MemoryButton room={room} desk={desk} question={item} label="问题记忆" />
            {item.version > 1 && <Versions room={room} item={item} />}
          </>}
          <ErrorNote message={stale ? "问题或课题已更新。草稿仍在本页，请核对新版本。" : action.error} />
        </div>
        <div className="actions">
          {!readOnly && <span className="grow hint">只保存计划，不发送</span>}
          <button type="button" className="secondary" disabled={action.busy} onClick={close}>{readOnly ? "返回" : "取消"}</button>
          {!readOnly && <button type="submit" className="primary"
            disabled={action.busy || !!stale || !!ownerGone || !record.title.trim()}>
            {action.busy ? <Busy /> : <Save size={15} />}
            {record.resolution.trim() ? "保存结论" : item?.resolution ? "确认重开" : "保存问题"}
          </button>}
        </div>
      </form>
    </Dialog>
  )
}
