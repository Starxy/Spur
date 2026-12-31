import { useState } from "react"
import { api, goRoom, historical, recordId, useAction, type Room, type RoomPost, type SciencePreview } from "./api"
import { Busy, Dialog, ErrorNote, type Desk } from "./shared"
import { RunHistory } from "./Turn"

const status = { open: "待验证", strengthened: "支持增强", weakened: "支持减弱", rejected: "已排除", revised: "已修订" }
const relation = { supports: "支持", partial: "部分支持", contradicts: "反驳", context: "背景", insufficient: "证据不足" }
type Props = { room: Room; post: RoomPost; desk: Desk }

export function ScientificRecord({ room, post, desk }: Props) {
  const info = post.evidence?.science
  const origin = room.posts.find(p => p.id === post.root_id)?.research_goal?.selection.claim_review
  const reviews = room.posts.filter(p => p.research_goal?.selection.claim_review?.source_report_id === post.id)
  if (!info && !reviews.length && !origin) return null
  const checks = info?.claims?.filter(c => c.needs_review) ?? []
  const gaps = checks.filter(c => !c.basis.some(b => b.relation === "supports") ||
    c.basis.some(b => b.relation === "contradicts")).length
  return <>
    {origin && <details className="numeric-check">
      <summary>独立科学复核{info?.assessment && " · " + relation[info.assessment]} · {origin.materials.length} 份原件</summary>
      <p className="pre">{origin.statement}</p>
      <button className="link small" onClick={() => goRoom(room.id, "reports", origin.source_report_id)}>查看原判断</button>
      {desk.data.materials.filter(m => origin.materials.includes(m.id)).map(m => <div key={m.id}>
        <button className="link small" onClick={() => desk.preview(m.id)}>{m.name} · {m.sha256.slice(0, 10)}</button>
      </div>)}
      <p className="hint">所列版本为本次授权范围。{origin.python ? "已开放受控 Python 复算。" : "未开放计算工具。"}实际读取和计算见工作记录。</p>
    </details>}
    {info?.pending?.map(c => <p key={c.report + "/" + c.label} className="warn-text evidence-limit">
      有新材料，仍需复查　{c.statement}
      {c.report && <button className="link small" onClick={() => goRoom(room.id, "reports", c.report)}>查看当时依据</button>}
    </p>)}
    {(!!info?.hypotheses?.length || !!info?.claims?.length) &&
      <details className="numeric-check">
        <summary>研究假设与主张依据
          {!!post.affected_claims?.length && <span className="warn-text"> · 有新材料，{post.affected_claims.length} 项结论需要复查</span>}
          {gaps > 0 && " · " + gaps + " 项有反例或缺口"}
          {checks.length > gaps && " · " + (checks.length - gaps) + " 项条件待比对"}</summary>
        <p className="hint">原文位置由系统核对。支持程度和假设状态由成员判断。</p>
        {info.hypotheses?.map(h => <div className="measurement" key={h.label}>
          <strong>{h.label} · {status[h.status]}</strong>
          <div>{h.statement}</div>
          <div>竞争解释　{h.alternative}</div>
          <div>判别条件　{h.test}</div>
          {h.reason && <div>{h.reason}</div>}
        </div>)}
        {info.claims?.map(c => <div className="measurement" key={c.label}>
          <strong>{c.statement}</strong>
          {post.affected_claims?.includes(c.label) && <div className="warn-text">有新的相关材料，请复查这条结论。</div>}
          <div>{c.hypothesis && "假设 " + c.hypothesis + " · "}{c.population} · {c.comparison}</div>
          {c.basis.map(({ source, ...b }, i) => {
            const parent = source.kind === "material" ? undefined : room.posts.find(p => source.kind === "post" ?
              p.id === source.id : p.deliveries.some(d => d.id === source.turn_id))
            const turn = source.kind === "experiment" && parent?.deliveries.find(d => d.id === source.turn_id)
            const run = turn && turn.experiments.find(r => r.id === source.id && r.sha256 === source.script_sha256)
            return <details className="numeric-check" key={i}>
              <summary>{relation[b.relation]} · {b.study} · {b.version}</summary>
              {b.doi && <div>DOI　{b.doi}</div>}
              <div>{b.population} · {b.comparison}</div>
              {!!b.differences.length && <div className="warn-text">{b.differences.join("、")}表述不同，请对照原文。</div>}
              <div>{b.reason}</div>
              <p className="pre">“{b.quote}”</p>
              {source.kind === "experiment" && (turn && run
                ? <RunHistory turn={{ ...turn, experiments: [run] }} />
                : <p className="warn-text">未找到对应的实验记录，请核对工作记录。</p>)}
              {source.kind === "material"
                ? <button className="link small" onClick={() => desk.preview(source.id, {
                    sha256: source.sha256, start: source.start, excerpt: b.quote,
                  })}>{source.name} · 第 {source.line} 行 · {source.sha256.slice(0, 10)}</button>
                : parent && <button className="link small" onClick={() => goRoom(room.id, "tasks", parent.root_id, parent.id)}>
                    {source.kind === "experiment" ? "实验记录 · " + source.name : "查看成员的结果"} · {source.id.slice(0, 10)}
                  </button>}
            </details>
          })}
          {c.depends_on.map(m => <div key={m.id}>依赖　<button className="link small" onClick={() => desk.preview(m.id)}>
            {m.name} · {m.sha256.slice(0, 10)}
          </button></div>)}
          {c.limits && <div>仍有限制　{c.limits}</div>}
          {c.change && <div>本次判断　{c.change}</div>}
          {c.previous_report && <button className="link small" onClick={() => goRoom(room.id, "reports", c.previous_report)}>对照上次报告</button>}
        </div>)}
      </details>}
    {reviews.map(r => {
      const result = room.posts.find(p => p.reply_to === r.id && p.evidence?.science?.assessment)
      const assessment = result?.evidence?.science?.assessment
      const label = assessment ? relation[assessment] : r.stopped_at || r.epoch !== room.epoch ? "已结束" : "查看委托"
      return <button className="link small" key={r.id} onClick={() =>
        result ? goRoom(room.id, "reports", result.id) : goRoom(room.id, "tasks", r.id)}>
        {historical(room, r, r.recipients[0])?.name} 的独立复核 · {label}
      </button>
    })}
  </>
}

export function Reassessment({ info, desk }: { info: SciencePreview; desk: Desk }) {
  const affected = [...(info.pending || []), ...info.claims.filter(c => c.changes.length)]
  return <>
    {affected.map(c => <p className="warn-text" key={c.report + "/" + c.label}>
      需重新评价　{c.statement}（{[...new Set(c.changes.map(m => m.reason))].join("、")}）
      {desk.data.materials.filter(m => c.changes.some(change => change.id === m.id)).map(m =>
        <button type="button" key={m.id} className="link small" onClick={() => desk.preview(m.id)}>
          {m.name} · {m.sha256.slice(0, 8)}
        </button>)}
    </p>)}
    {(info.hypotheses.length > 0 || info.claims.length > 0) &&
      <details className="numeric-check">
        <summary>随报告带入的研究假设与主张</summary>
        {info.hypotheses.map(h => <div key={h.label} className="measurement">
          <strong>{h.label} · {status[h.status]}</strong>　{h.statement}
          <div>竞争解释　{h.alternative}</div><div>判别条件　{h.test}</div>{h.reason}
        </div>)}
        {info.claims.map(c => <div key={c.label} className="measurement">
          <strong>{c.label}　{c.statement}</strong>
          <div>{c.population} · {c.comparison}</div>
          {c.limits && <div>仍有限制　{c.limits}</div>}
        </div>)}
      </details>}
  </>
}

export function ReviewAction({ room, post, desk }: Props) {
  const [initial, open] = useState<Room>()
  if (room.stage !== "active" || !room.members.some(m => !m.disabled && m.member_id !== post.sender_id)) return null
  return <>
    <button className="link small" onClick={() => open(room)}>独立科学复核</button>
    {initial && <ReviewDialog room={initial} post={post} desk={desk} close={() => open(undefined)} />}
  </>
}

function ReviewDialog({ room, post, desk, close }: Props & { close: () => void }) {
  const [id] = useState(recordId)
  const [reviewer, select] = useState("")
  const [materials, pick] = useState<string[]>([])
  const [python, allow] = useState(false)
  const claims = post.evidence?.science?.claims ?? []
  const [statement, edit] = useState(claims[0]?.statement || "")
  const person = room.members.find(m => m.member_id === reviewer)
  const involved = reviewer && room.posts.some(p => p.root_id === post.root_id &&
    (p.sender_id === reviewer || p.deliveries.some(d => d.member_id === reviewer && d.sent_at)))
  const allowed = new Set([...(person?.materials || []), ...(person?.library || [])])
  const valid = !!statement.trim() && post.body.includes(statement.trim())
  const action = useAction()
  const busy = action.busy
  function send() {
    if (!person || !valid || !materials.length || busy) return
    void action.run(() => api("/rooms/" + room.id + "/posts/" + post.id + "/claim-review", "POST",
      { id, revision: room.revision, reviewer, statement: statement.trim(), materials, python }),
      () => { close(); goRoom(room.id, "tasks", id) })
  }
  return <Dialog title="独立科学复核" close={close} busy={busy} className="discovery">
    <div className="dialog-body">
      <p className="hint">新建独立会话，只发下方判断和勾选的版本。其他段落、成员意见和共享目录不会带入。</p>
      <details className="numeric-check">
        <summary>从原报告摘取一句判断</summary>
        <p className="pre">{post.body}</p>
      </details>
      {claims.length > 1 && <div className="line">
        {claims.map(c => <button className="link small" disabled={busy} key={c.label} onClick={() => edit(c.statement)}>{c.label}</button>)}
      </div>}
      <label>待核查的原句
        <textarea data-focus rows={3} maxLength={480} disabled={busy} value={statement}
          placeholder="从原报告复制一段可分享的连续文字" onChange={e => edit(e.target.value)} />
      </label>
      {statement && !valid && <p className="warn-text">原报告中找不到这段连续文字。</p>}
      <label>复核人
        <select value={reviewer} disabled={busy} onChange={e => {
          select(e.target.value); pick([]); allow(false); action.setError("")
        }}>
          <option value="">选择另一位成员</option>
          {room.members.filter(m => !m.disabled && m.member_id !== post.sender_id).map(m =>
            <option key={m.member_id} value={m.member_id}>{m.name} · {m.runtime} · {m.model}</option>)}
        </select>
      </label>
      {person && <>
        {involved && <p className="warn-text">这位成员参加过原委托。若需要全新的视角，可另选未参与的成员。</p>}
        <p className="hint">{allowed.size ? "从已授权材料中选 1 至 12 份。" : "请先在课题分工中给该成员授权材料。"}</p>
        {desk.data.materials.filter(m => allowed.has(m.id)).map(m => <label className="lookup-item" key={m.id}>
          <input type="checkbox" disabled={busy || (materials.length >= 12 && !materials.includes(m.id))}
            checked={materials.includes(m.id)} onChange={e =>
              pick(e.target.checked ? [...materials, m.id] : materials.filter(k => k !== m.id))} />
          <span className="grow">{m.name} · {m.sha256.slice(0, 10)}
            {person.library?.includes(m.id) && " · 资料集，仅供检索和查阅"}
          </span>
        </label>)}
        {person.tools.includes("run_python") && <label className="line">
          <input type="checkbox" checked={python} disabled={busy} onChange={e => allow(e.target.checked)} />
          允许运行受控 Python 并保存复算文件
        </label>}
      </>}
      <ErrorNote message={action.error} />
    </div>
    <div className="actions">
      <button className="secondary" disabled={busy} onClick={close}>取消</button>
      <button className="primary" disabled={busy || !person || !valid || !materials.length} onClick={send}>
        {busy && <Busy />}确认发送复核
      </button>
    </div>
  </Dialog>
}
