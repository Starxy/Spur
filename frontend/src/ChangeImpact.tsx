import { api, emptyPlan, labels, modes, workHref, type Mode, type Stage, type Status } from "./api"
import { skillLabels, toolLabels } from "./WorkFields"
import type { Desk } from "./shared"

type GrantChange = {
  id: string
  name: string
  removed: boolean
  skills: string[]
  tools: string[]
  materials: string[]
  library: string[]
  contact: boolean
  environment: "standard" | "python" | null
  terminal: Mode | null
}
type Impact = {
  token: string
  work: {
    id: string
    root_id: string | null
    room_id: string | null
    kind: string | null
    chat_id?: string
    title: string
    place: string
    name: string
    status: Status | "decision" | "pending"
  }[]
  rooms: {
    id: string
    title: string
    stage: Stage
    lead: string | null
    members: GrantChange[]
    shared: boolean
  }[]
  tasks: { id: string; title: string; room_id: string; owner_id: string }[]
  chats: { id: string; title: string; materials: number; cleared: boolean; restart: boolean }[]
}

export type Change = { url: string; body: unknown; impact: Impact }
export type Transfer = { room: string; task?: string }

export async function previewChange(url: string, body: unknown): Promise<Change> {
  return { url, body, impact: await api<Impact>(url + "/impact", "POST", body) }
}

export function applyChange<T>({ url, body, impact }: Change) {
  return api<T>(url + "?impact=" + impact.token, "PUT", body)
}

function grantDetails(member: GrantChange, desk: Desk) {
  const plan = { ...emptyPlan, tools: member.tools, skills: member.skills }
  const lost = [
    ...skillLabels(plan, desk.data), ...toolLabels(plan, desk.data),
    member.contact && "咨询其他成员",
    member.materials.length && ("随附材料 " + member.materials.length + " 份"),
    member.library.length && ("资料集 " + member.library.length + " 份"),
  ].filter(Boolean)
  return [
    member.removed && "移出名单",
    lost.length && "收回" + lost.join("、"),
    member.terminal && modes[member.terminal],
    member.environment && (member.environment === "python" ? "启用 Python" : "关闭 Python 环境"),
  ].filter(Boolean).join("，")
}

const state = { ...labels, decision: "等待决定", pending: "待提交" }

export function ChangeImpact({ change, desk, transfer }: {
  change: Change
  desk: Desk
  transfer?: (target: Transfer) => void
}) {
  const { rooms, tasks, work, chats } = change.impact
  const restart = chats.filter(c => c.restart)
  const retained = chats.filter(c => !c.restart)
  const materials = retained.reduce((n, c) => n + c.materials, 0)
  const handovers = rooms.filter(r => r.lead)
  return <div className="change-impact">
    {!!handovers.length && <section>
      <h3>负责人变更</h3>
      {handovers.map(r => <div className="line" key={r.id}>
        <strong className="grow">{r.title}</strong>
        {transfer && r.stage !== "archived" && <button className="link" type="button"
          onClick={() => transfer({ room: r.id })}>移交负责人</button>}
      </div>)}
    </section>}
    {!!tasks.length && <section>
      <h3>需要重新分派的任务 · {tasks.length}</h3>
      {tasks.map(t => {
        const room = rooms.find(r => r.id === t.room_id)
        return <div className="line" key={t.id}>
          <span className="grow">{t.title}<span className="hint">{room?.title}</span></span>
          {transfer && room?.stage !== "archived" && <button type="button" className="link"
            onClick={() => transfer({ room: t.room_id, task: t.id })}>移交任务</button>}
        </div>
      })}
    </section>}
    {work.length ? <section>
      <h3>将停止的工作 · {work.length}</h3>
      {work.map(item => <div className="impact-work" key={item.id}>
        <span className="grow">
          {transfer ? <a href={workHref(item)}>{item.title}</a> : item.title}
          <span className="hint">{item.place || "单聊"} · {item.name}</span>
        </span>
        <span>{state[item.status]}</span>
      </div>)}
      <p className="hint">排队消息会取消，正在执行的工作会请求中断。已发出的内容无法撤回，送达情况不明的消息请核对原记录。</p>
    </section> : <p>没有需要停止的工作。</p>}
    {!!rooms.length && <section>
      <h3>课题与群聊</h3>
      {rooms.map(r => <div key={r.id}>
        <strong>{r.title}</strong>
        {r.members.map(m => <span className="hint" key={m.id}>{m.name} · {grantDetails(m, desk)}</span>)}
        {r.shared && <span className="hint">后续讨论使用新会话，旧记录可回看。</span>}
      </div>)}
    </section>}
    {!!restart.length && <section>
      <h3>重新开始的单聊 · {restart.length}</h3>
      {restart.map(c => <div key={c.id}>{c.title || "新单聊"}
        {!!c.materials && <span className="hint">{c.cleared ? "收回" : "保留"} {c.materials} 份材料授权</span>}
      </div>)}
    </section>}
    {!!retained.length && <p>保留 {retained.length} 段单聊和历史记录。{materials > 0 &&
      "新能力可在后续消息中使用现有的 " + materials + " 项材料授权。"}</p>}
  </div>
}
