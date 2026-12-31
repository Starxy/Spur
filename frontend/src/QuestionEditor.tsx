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
          <strong>{v.title}</strong>
          {v.prompt && <p className="pre">{v.prompt}</p>}
          {v.blocker && <p className="pre">受阻原因　{v.blocker}</p>}
          {v.resolution && <p className="pre">完成情况　{v.resolution}</p>}
        </div>
      }) || <Busy />)}
    </details>
  )
}

export type DraftQuestion = Pick<ProjectQuestion, "id" | "version" | "title" | "owner_id" | "prompt" | "resolution" | "blocker">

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
  const { id, version, title, owner_id, prompt } = initial
  const stale = room.revision !== revision || room.stage !== "active" ||
    room.questions.find(q => q.id === id)?.version !== version ||
    room.posts.some(p => p.project_question?.id === id && !finished(room, p))
  const disabled = stale || !resolution.trim() || action.busy
  return (
    <Dialog title="确认任务完成" close={close} busy={action.busy}>
      <form onSubmit={e => {
        e.preventDefault()
        if (!disabled) void action.run(() => saveQuestion(room, revision, { id, version, title, owner_id, prompt, resolution, blocker: "" }), close)
      }}>
        <div className="dialog-body form-body">
          <strong className="pre">{title}</strong>
          {initial.blocker && <p className="note">标记完成将清除受阻原因「{initial.blocker}」。</p>}
          <label>完成情况
            <textarea data-focus required rows={5} value={resolution} maxLength={1500} disabled={action.busy}
              onChange={e => write(e.target.value)} placeholder="记录采纳的成果、结论或后续安排" />
          </label>
          <ErrorNote message={stale ? "任务或分工已更新，请核对后再确认。当前输入已保留。" : action.error} />
        </div>
        <div className="actions">
          <button type="button" className="secondary" onClick={close} disabled={action.busy}>取消</button>
          <button className="primary" disabled={disabled}>{action.busy && <Busy />}标记完成</button>
        </div>
      </form>
    </Dialog>
  )
}

export function QuestionEditor({ room, desk, item, tasks, close, owner }: {
  room: Room
  desk: Desk
  item?: ProjectQuestion
  tasks: RoomPost[]
  owner?: string
  close: () => void
}) {
  const [revision] = useState(room.revision)
  const [version] = useState(item?.version || 0)
  const [record, set] = useState<DraftQuestion>(() => ({
    id: item?.id || recordId(), version,
    title: item?.title || "",
    owner_id: item ? item.owner_id : owner || null,
    prompt: item?.prompt ?? "", resolution: item?.resolution || "", blocker: item?.blocker || "",
  }))
  const action = useAction()
  const owners = room.members.filter(m => !m.disabled)
  const ownerGone = record.owner_id && !owners.some(m => m.member_id === record.owner_id)
  const running = tasks.find(t => !finished(room, t))
  const stale = room.revision !== revision || (item && version !== item.version)
  const readOnly = room.stage === "archived" || !!running
  const publish = () => action.run(() => saveQuestion(room, revision, record), close)
  return (
    <Dialog title={readOnly ? "任务详情" : item ? "编辑任务" : "新建任务"}
      close={close} busy={action.busy} className="question-editor">
      <form onSubmit={e => {
        e.preventDefault()
        if (!readOnly && !stale && !ownerGone && record.title.trim()) void publish()
      }}>
        <div className="dialog-body form-body">
          {running && <p className="hint">委托结束后可修改任务和分工。</p>}
          <label>任务名称
            <input required data-focus={!readOnly || undefined} value={record.title} maxLength={140}
              placeholder="例如，核对两次导出中缺失的访视记录"
              disabled={readOnly || action.busy} onChange={e => set({ ...record, title: e.target.value })} />
          </label>
          <label>执行成员
            <select disabled={readOnly || action.busy} value={record.owner_id || ""}
              onChange={e => set({ ...record, owner_id: e.target.value || null })}>
              <option value="">待分派</option>
              {ownerGone && <option disabled value={record.owner_id!}>原成员已离开</option>}
              {owners.map(p => <option key={p.member_id} value={p.member_id}>{p.name} · {p.role}</option>)}
            </select>
          </label>
          <label>任务说明
            <textarea rows={4} value={record.prompt} disabled={readOnly || action.busy} maxLength={4000}
              placeholder="要做什么、需要哪些结果、怎样判断任务完成？发起委托时可再修改。" onChange={e => set({ ...record, prompt: e.target.value })} />
          </label>
          {!record.resolution && <label>受阻原因
            <input value={record.blocker} disabled={readOnly || action.busy} maxLength={500}
              placeholder="如需等待资料或决定，在这里说明" onChange={e => set({ ...record, blocker: e.target.value })} />
          </label>}
          {item && !record.blocker && <label>完成情况
            <textarea rows={3} value={record.resolution} disabled={readOnly || action.busy} maxLength={1500}
              placeholder="完成任务时填写，记录采纳的成果或结论" onChange={e => set({ ...record, resolution: e.target.value })} />
          </label>}
          {item?.resolution && !readOnly && <button type="button" className="link reopen"
            onClick={() => set({ ...record, blocker: "", resolution: record.resolution ? "" : item.resolution })}>
            {record.resolution ? "重新打开任务" : "还原完成情况"}
          </button>}
          {item && <>
            {tasks.map(t =>
              <button type="button" className="history-jump" key={t.id} onClick={() => goRoom(room.id, "tasks", t.id)}>
                <span className="grow ellipsis">{t.body}</span>
                <time>{showTime(t.created_at, true)}</time><ArrowRight size={15} />
              </button>
            )}
            <MemoryButton room={room} desk={desk} question={item} label="任务记忆" />
            {item.version > 1 && <Versions room={room} item={item} />}
          </>}
          <ErrorNote message={stale ? "任务或课题已更新。草稿仍在本页，请核对新版本。" : action.error} />
        </div>
        <div className="actions">
          <button type="button" className="secondary" disabled={action.busy} onClick={close}>{readOnly ? "返回" : "取消"}</button>
          {!readOnly && <button type="submit" className="primary"
            disabled={action.busy || !!stale || !!ownerGone || !record.title.trim()}>
            {action.busy ? <Busy /> : <Save size={15} />}
            {record.resolution.trim() ? item?.resolution ? "保存完成情况" : "标记完成" : item?.resolution ? "确认重开" : "保存任务"}
          </button>}
        </div>
      </form>
    </Dialog>
  )
}
