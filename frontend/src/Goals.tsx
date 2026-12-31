import { useEffect, useState } from "react"
import { Reassessment } from "./ScientificRecord"
import { CornerUpLeft } from "lucide-react"
import {
  api,
  goPost,
  goRoom,
  showTime,
  type Carry,
  type Preview,
  type ResearchGoal,
  type Room,
  type RoomPost,
} from "./api"
import { Busy, ErrorNote, type Desk } from "./shared"
import { Markdown } from "./Turn"

export const blankGoal: ResearchGoal = { question: "", criteria: "", scope: "", stop_when: "" }

export function goalFields(version: ResearchGoal): ResearchGoal {
  const { question, criteria, scope, stop_when } = version
  return { question, criteria, scope, stop_when }
}

export function GoalFields({ goal, set, locked, focus = false, hideQuestion = false }: {
  goal: ResearchGoal
  set: (goal: ResearchGoal) => void
  locked: boolean
  focus?: boolean
  hideQuestion?: boolean
}) {
  return (
    <div className="goal-fields">
      {!hideQuestion && (
        <label>
          研究问题
          <textarea required maxLength={16000} rows={4} data-focus={focus || undefined} disabled={locked}
            value={goal.question} onChange={(e) => set({ ...goal, question: e.target.value })} />
        </label>
      )}
      <label>
        判断标准
        <textarea rows={2} maxLength={3000} disabled={locked} value={goal.criteria}
          placeholder="哪些证据足以支持或改变判断？" onChange={(e) => set({ ...goal, criteria: e.target.value })} />
      </label>
      <label>
        研究范围
        <textarea rows={2} maxLength={3000} disabled={locked} value={goal.scope}
          placeholder="限定对象、方法或不做的工作" onChange={(e) => set({ ...goal, scope: e.target.value })} />
      </label>
      <label>
        停止条件
        <textarea rows={2} maxLength={2000} disabled={locked} value={goal.stop_when}
          placeholder="何时停下并请你决定？" onChange={(e) => set({ ...goal, stop_when: e.target.value })} />
      </label>
    </div>
  )
}

type Handoff = { view: Preview; goal: ResearchGoal; carry: Carry; key: string }

export function useContinuation(room: Room, report: RoomPost | undefined, recipient: string | undefined, team: boolean) {
  const [draft, set] = useState<Handoff>()
  const [error, fail] = useState("")
  const [nonce, retry] = useState(0)
  const key = report && recipient
    ? "/rooms/" + room.id + "/posts/" + report.id + "/continuation?revision=" + room.revision +
      "&recipient=" + recipient + "&team=" + team
    : ""
  useEffect(() => {
    let stale = false
    set(undefined)
    fail("")
    if (key) api<Preview>(key).then((view) => {
      if (!stale) set({
        view, key, goal: view.goal || blankGoal,
        carry: {
          report: !!view.report,
          notes: view.notes.filter((n) => !["finding", "claim_review"].includes(n.kind)).slice(0, 16).map((n) => n.id),
          files: [],
          material_refs: [],
        },
      })
    }).catch((e) => { if (!stale) fail(e.message) })
    return () => { stale = true }
  }, [key, nonce])
  return { draft: draft?.key === key ? draft : undefined, set, error, retry: () => retry(nonce + 1) }
}

const verdicts: Record<string, string> = { verified: "复核通过", changes: "建议修改", uncertain: "尚未核实" }
const noteKinds: Record<string, string> = {
  claim_review: "独立科学复核",
  finding: "本人研究记录",
  decision: "研究决定", follow_up: "补充要求", message: "原委托引用的消息", note: "原委托引用的公告",
}

export function HandoffPreview({ selection, locked, desk }: {
  selection: ReturnType<typeof useContinuation>
  locked: boolean
  desk: Desk
}) {
  const { draft, set, error } = selection
  if (error) return <ErrorNote message={error}>
    <button type="button" className="link" disabled={locked} onClick={selection.retry}>重新核对</button>
  </ErrorNote>
  if (!draft) return <Busy>正在核对接收人和来源…</Busy>
  const { view, carry } = draft
  const check = view.report?.delivery_check
  const limits = check?.limited_posts?.filter(id => id !== view.source_report_id).length ?? 0
  const gaps = check?.incomplete ? [
    ...check.missing_files.map(n => "缺少 " + n),
    ...check.unreviewed_files.map(n => "未复核 " + n),
    ...check.changes_requested.map(n => "建议修改 " + n),
    ...check.uncertain_files.map(n => "未核实 " + n),
    ...check.replay_issues.map(n => "重新运行后待核对的文件　" + n.name),
    ...(check.require_review && !check.review_count && !check.unreviewed_files.length ? ["未收到复核意见"] : []),
    ...(limits ? [limits + " 份结果仍有局限"] : []),
  ] : []
  function toggle(type: "notes" | "files" | "material_refs", id: string) {
    if (!draft) return
    const values = carry[type]
    set({ ...draft, carry: { ...carry, [type]: values.includes(id) ? values.filter((v) => v !== id) : [...values, id] } })
  }
  return (
    <div className="handoff-preview">
      <div className="line">
        <strong className="grow">这次要附上哪些内容</strong>
        <span className="hint">目标第 {Math.max(view.goal_revision, 1) + 1} 版 · 新会话</span>
      </div>
      {view.restriction && <p className="note warning">{view.restriction}</p>}
      {view.report && (
        <div className="source-choice">
          <label>
            <input type="checkbox" checked={carry.report} disabled={locked}
              onChange={(e) => set({ ...draft, carry: { ...carry, report: e.target.checked } })} />
            附上上次的结果和待核对事项
          </label>
          <p className="hint">{showTime(view.report.created_at, true)} · 正文 {view.report.sha256.slice(0, 8)}</p>
          <div className="source-text" tabIndex={0}><Markdown text={view.report.body} /></div>
          {view.report.science && <Reassessment info={view.report.science} desk={desk} />}
          {view.report.limitations && <p className="warn-text">上次报告的限制　{view.report.limitations}</p>}
          {!!view.report.needs_recheck?.length && (
            <p className="warn-text">上次结果中需要复查的数值　{view.report.needs_recheck.join("、")}</p>
          )}
          {view.report.values?.map(v => (
            <p key={v.label} className={v.needs_recheck ? "warn-text" : "hint"}>
              {v.label} = {v.value} {v.unit} · {v.needs_recheck ? "同名原件有新版，需重新核对" : "上次核对的数字"}
            </p>
          ))}
          {!!gaps.length && <p className="warn-text">上次尚未核对的事项
            {gaps.map((s, i) => <span className="hint" key={i}>{s}</span>)}
          </p>}
        </div>
      )}
      {view.notes.some(n => n.kind === "finding") && (
        <p className="hint">原接收人最近 16 条研究记录可选。只带入勾选的文字和来源说明。</p>
      )}
      {view.notes.some(n => n.kind === "claim_review") && (
        <p className="hint">勾选后才把复核意见发给原接收人。复核人所用原件、附件和会话不会带入。</p>
      )}
      {carry.notes.length >= 16 && <p className="warn-text">已选 16 条记录。可取消一条再选择其他记录。</p>}
      {view.notes.map((n) => (
        <label className="source-choice" key={n.id}>
          <input type="checkbox" checked={carry.notes.includes(n.id)}
            disabled={locked || (carry.notes.length >= 16 && !carry.notes.includes(n.id))}
            onChange={() => toggle("notes", n.id)} />
          <span className="grow">{n.verdict ? verdicts[n.verdict] : noteKinds[n.kind]} · {showTime(n.created_at, true)}
            <span className="hint pre">{n.body}</span>
          </span>
        </label>
      ))}
      {!!view.material_refs.length && (
        <details className="expected">
          <summary>
            标注要核对的原件 · 新增 {view.material_refs.filter((m) => m.added).length} 份 · 已选 {carry.material_refs.length} 份
          </summary>
          <p className="hint">标注会附上文件名和版本。未标注的已授权原件仍可读取，收回权限请编辑课题。</p>
          {view.material_refs.map((m) => (
            <label className="source-choice" key={m.id}>
              <input type="checkbox" checked={carry.material_refs.includes(m.id)} disabled={locked}
                onChange={() => toggle("material_refs", m.id)} />
              <span className="grow">{m.added ? "新增" : "沿用"}　{m.name} · {m.sha256.slice(0, 8)}</span>
            </label>
          ))}
        </details>
      )}
      {view.files.map((f) => (
        <label className="source-choice" key={f.id}>
          <input type="checkbox" checked={carry.files.includes(f.id)}
            disabled={locked || (carry.files.length >= 12 && !carry.files.includes(f.id))}
            onChange={() => toggle("files", f.id)} />
          <span className="grow">已提交的文件（只读）　{f.name} · {f.sha256.slice(0, 8)}</span>
        </label>
      ))}
      <p className="hint">只有接收委托的成员会收到目标和选中的内容。材料仍按当前授权提供。独立复核时不会附上这些内容。</p>
      <details className="expected" open={!view.goal || undefined}>
        <summary>研究问题与判据 · 可修改</summary>
        <GoalFields goal={draft.goal} set={(goal) => set({ ...draft, goal })} locked={locked} />
      </details>
      {view.goal && <div className="goal-preview" tabIndex={0}><GoalText goal={draft.goal} /></div>}
    </div>
  )
}

function GoalText({ goal }: { goal: ResearchGoal }) {
  return (
    <>
      <p className="pre">{goal.question}</p>
      {goal.criteria && <p className="pre">判断标准　{goal.criteria}</p>}
      {goal.scope && <p className="pre">研究范围　{goal.scope}</p>}
      {goal.stop_when && <p className="pre">停止条件　{goal.stop_when}</p>}
    </>
  )
}

export function GoalHistory({ room, root, desk }: { room: Room; root: RoomPost; desk: Desk }) {
  const goal = root.research_goal
  const current = goal?.versions.at(-1)
  if (!goal || !current) return null
  const source = room.posts.find((p) => p.id === goal.source_report_id)
  const selectedNotes = room.posts.filter((p) => goal.selection.notes?.includes(p.id))
  const selectedFindings = room.posts.flatMap(p => p.deliveries.flatMap(t =>
    (t.findings ?? []).filter(f => goal.selection.notes?.includes(f.id)).map(f => ({ p, f }))))
  const selectedFiles = room.posts
    .filter((p) => p.root_id === source?.root_id && p.kind === "submit_result")
    .flatMap((p) => p.files.filter((f) => goal.selection.files?.includes(f.id)).map((f) => ({ p, f })))
  const materials = desk.data.materials.filter((m) => goal.selection.material_refs?.includes(m.id))
  return (
    <div className="goal-history">
      {source && (
        <button className="link small" onClick={() => goRoom(room.id, "tasks", source.root_id, source.id)}>
          <CornerUpLeft size={14} />返回来源报告
        </button>
      )}
      <details>
        <summary>研究目标 · 第 {current.revision} 版</summary>
        {source && <p className="hint">
          {goal.selection.report ? "已选上次结论" : "未选上次结论"} · {goal.selection.notes?.length || 0} 条记录 · {goal.selection.files?.length || 0} 份文件
          {!!goal.selection.material_refs?.length && " · 标注 " + goal.selection.material_refs.length + " 份原件"}
        </p>}
        {selectedNotes.map((p) => (
          <button className="link small" key={p.id}
            onClick={() => p.root_id === p.id ? goPost(room.id, p.id) : goRoom(room.id, "tasks", p.root_id, p.id)}>
            {p.evidence?.science?.assessment ? noteKinds.claim_review :
              p.review ? verdicts[p.review.verdict] : noteKinds[p.kind]} · {showTime(p.created_at, true)}
          </button>
        ))}
        {selectedFindings.map(({ p, f }) => (
          <button className="link small" key={f.id} onClick={() => goRoom(room.id, "tasks", p.root_id, p.id)}>
            本人研究记录　{f.body}
          </button>
        ))}
        {selectedFiles.map(({ p, f }) => (
          <button className="link small" key={f.id} onClick={() => goRoom(room.id, "tasks", p.root_id, p.id)}>
            上次提交的文件　{f.name} · {f.sha256.slice(0, 8)}
          </button>
        ))}
        {materials.map((m) => (
          <button className="link small" key={m.id} onClick={() => desk.preview(m.id)}>
            标注原件　{m.name} · {m.sha256.slice(0, 8)}
          </button>
        ))}
        {goal.versions.slice().reverse().map((v) => (
          <div className="goal-version" key={v.revision}>
            <strong>第 {v.revision} 版 · 研究者</strong>　<time>{showTime(v.created_at, true)}</time>
            <p className="pre">{v.reason}</p>
            <GoalText goal={v} />
          </div>
        ))}
      </details>
    </div>
  )
}
