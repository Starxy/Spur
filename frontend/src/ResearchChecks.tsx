import { useState } from "react"
import { CornerUpLeft } from "lucide-react"
import { api, goRoom, type EvidenceSource, type Room, type RoomPost } from "./api"
import { Confirm, type Desk } from "./shared"

const statusText = {
  receipt: "有消息尚未确认是否送达，系统不会自动重发。",
  decision: "等你决定，暂不提醒。",
  paused: "课题已暂停。",
  budget: "跟进次数已用完，或剩余的发送次数已留给成员答复。",
  no_progress: "提醒后没有新进展。可手动催交、补充要求或结束委托。",
  working: "有工作待完成。",
  ready: "尚未收到结果，等待提醒。",
  manual: "请核对工作记录并手动处理。",
  ended: "委托已结束。",
}

export function FollowUp({ room, root }: { room: Room; root: RoomPost }) {
  const state = root.supervision
  const [change, set] = useState<{ revision: number; version: number; enabled: boolean }>()
  if (!state) return null
  const { status, used, limit, enabled, version } = state
  const owner = room.members.find(m => m.member_id === state.recipient)
  const stalled = state.reason === "missing_return" ? "尚未收到其他成员的结果或答复" : "尚缺正式报告"
  if (!version) return state.reason
    ? <p className="hint supervision">{stalled}。这项委托未开启自动跟进，可手动处理。</p>
    : null
  const label = status === "ended" ? "自动跟进记录" : enabled ? "自动跟进" : "自动跟进已暂停"
  return (
    <div className="supervision">
      <div className="line">
        <strong>{label}</strong>
        <span>已用 {used} / {limit} 次 · 同一目标累计 {state.goal_used} / {state.goal_limit} 次</span>
        {status !== "ended" && room.stage === "active" && (enabled || state.remaining > 0) && (
          <button className="link small" onClick={() => set({ revision: room.revision, version, enabled: !enabled })}>
            {enabled ? "暂停自动跟进" : "恢复自动跟进"}
          </button>
        )}
      </div>
      {status !== "ended" && <p className="hint">{owner
        ? stalled + "，" + (enabled ? "可提醒" : "恢复后可提醒") + owner.name + "。"
        : statusText[status]}</p>}
      {change && (
        <Confirm title={change.enabled ? "恢复自动跟进？" : "暂停自动跟进？"}
          label={change.enabled ? "确认恢复" : "确认暂停"} close={() => set(undefined)}
          onConfirm={async () => {
            await api("/rooms/" + room.id + "/posts/" + root.id + "/supervision", "POST", change)
          }}>
          {change.enabled
            ? <p>如果还没收到任务结果或正式报告，Spur 可能会立即通知提出请求的成员或负责人继续工作。还可提醒或催交 {state.remaining} 次，计入本次委托的发送上限。</p>
            : <p>暂停后，系统不会再自动提醒或催交。已排队和正在进行的工作会继续，你仍可手动催交或结束委托。</p>}
        </Confirm>
      )}
    </div>
  )
}

const operations = { cell: "取值", sum: "求和", mean: "求平均", min: "最小值", max: "最大值", count: "计数" }

function Source({ source, desk }: { source: EvidenceSource; desk: Desk }) {
  const text = source.name + " · " + source.sha256.slice(0, 10)
  return source.kind === "material"
    ? <button className="link small" onClick={() => desk.preview(source.id)}>查看原件　{text}</button>
    : <span>已提交的文件　{text}</span>
}

export function NumericCheck({ room, post, desk, jump }: {
  room: Room
  post: RoomPost
  desk: Desk
  jump: (id: string) => void
}) {
  const info = post.evidence
  if (!info) return null
  const { facts, corrections, resolutions, needs_recheck, limitations } = info
  function link(id: string, title: string) {
    const target = room.posts.find(p => p.id === id)
    if (!target) return null
    return <button className="link small" onClick={() => {
      if (document.getElementById("post-" + id)) jump(id)
      else goRoom(room.id, "tasks", target.root_id, id)
    }}>
      <CornerUpLeft size={13} />{title}
    </button>
  }
  const changes = corrections.filter(c => c.corrected).length
  return (
    <>
      {limitations && <p className="warn-text evidence-limit">适用限制　{limitations}</p>}
      {!!needs_recheck.length && <p className="warn-text evidence-limit">同名原件有新版本，需重新核对　{needs_recheck.join("、")}</p>}
      {facts.length || corrections.length || resolutions.length ? (
        <details className="numeric-check">
          <summary>
            {facts.length ? "核对了 " + facts.length + " 项数字" : "未自动核对数字"}
            {changes > 0 && " · 已更正 " + changes + " 处"}
            {corrections.length > changes && " · 仍有数字冲突"}
            {!!resolutions.length && " · 已处理 " + resolutions.length + " 条异议"}
          </summary>
          <p className="hint">只核对列出的数字与来源。单位、方法和结论仍需判断。</p>
          {corrections.map((c, i) => (
            <div key={i} className={c.corrected ? "" : "warn-text"}>
              {c.label}　{c.corrected ? "已更正 " + c.reported + " → " + c.value
                : "原稿 " + c.reported + " 与来源 " + c.value + " 不符，尚未解决"}
            </div>
          ))}
          {facts.map(f => (
            <div className="measurement" key={f.label}>
              <strong>{f.label} = {f.value} {f.unit}</strong>
              <div>{f.column} 列{operations[f.op]} · {f.rows.length ? "数据行 " + f.rows.join("、") : "全部 " + f.count + " 行"}
                {f.file_lines && " · 原文件第 " + (f.file_lines[0] === f.file_lines[1] ? f.file_lines[0] : f.file_lines.join("–")) + " 行"}
                {f.digits !== undefined && " · 显示至多 " + f.digits + " 位小数"}</div>
              {f.precise_values?.length && <div>正文中另核对了 {f.precise_values.join("、")}</div>}
              <div><Source source={f.source} desk={desk} /></div>
              {f.dependencies.map(dep => <div key={dep.id}>依赖　<Source source={dep} desk={desk} /></div>)}
              {f.version_note && <div>版本说明　{f.version_note}</div>}
              {f.via && link(f.via, "查看成员的结果")}
              {f.choice && <div>选用理由　{f.choice}</div>}
              {f.other_returns?.map(r => (
                <div key={r.via}>其他同名数值　{r.value} {r.unit} {link(r.via, "核对原文")}</div>
              ))}
              {f.inherited_from && link(f.inherited_from, "查看上次报告")}
            </div>
          ))}
          {resolutions.map(r => (
            <div className="measurement" key={r.objection_id}>
              <div>负责人说明　{r.reason}</div>
              {link(r.objection_id, "查看原异议")}{link(r.review_id, "查看后续复核")}
            </div>
          ))}
        </details>
      ) : null}
    </>
  )
}
