import { useState } from "react"
import { createPortal } from "react-dom"
import { FlaskConical } from "lucide-react"
import { Avatar } from "./Avatar"
import { api, emptyPlan, goRoom, names, unavailable, useAction, type Color, type Runtime } from "./api"
import { Busy, Dialog, ErrorNote, type Desk } from "./shared"
import { toolLabels } from "./WorkFields"

type Plan = {
  version: string
  title: string
  goal: string
  brief: string
  models: Record<Runtime, string>
  sources: Record<string, string>
  members: {
    name: string
    role: string
    color: Color
    runtime: Runtime | null
    tools: string[]
    files: string[]
    skill: { name: string; description: string; body: string }
  }[]
}
type Created = { room_id: string }

export function Example({ desk }: { desk: Desk }) {
  const [preview, show] = useState<Plan>()
  const action = useAction()
  function open() {
    void action.run(
      () => api<Plan | Created>("/example"),
      (value) => {
        if ("room_id" in value) goRoom(value.room_id)
        else show(value)
      }
    )
  }
  return (
    <>
      <button className="link" aria-busy={action.busy} onClick={open}>
        {action.busy ? <Busy /> : <FlaskConical size={16} />}组会示例
      </button>
      <ErrorNote message={action.error} />
      {preview && createPortal(<Setup desk={desk} plan={preview} close={() => show(undefined)} />, document.body)}
    </>
  )
}

function Setup({ desk, plan, close }: { desk: Desk; plan: Plan; close: () => void }) {
  function issue(runtime: Runtime) {
    return unavailable({ ...emptyPlan, model: plan.models[runtime] }, desk.data.runtimes[runtime])
  }
  const [lead, choose] = useState<Runtime>(() => issue("codex") && !issue("agy") ? "agy" : "codex")
  const [mixed, mix] = useState(() => !issue("codex") && !issue("agy"))
  const action = useAction()
  const missing = (["codex", "agy"] as Runtime[]).filter((r) => (mixed || lead === r) && issue(r))
  function create() {
    void action.run(
      () => api<Created>("/example", "POST", { version: plan.version, lead, mixed }),
      (result) => {
        close()
        goRoom(result.room_id)
      }
    )
  }
  return (
    <Dialog className="example" title={plan.title} busy={action.busy} close={close}>
      <div className="dialog-body">
        <p>{plan.goal}</p>
        <p className="hint">将保存 3 位成员、3 项技能和 6 份合成材料。不开终端和外部工具。发起委托后，成员可向模型服务发送获准内容并转述发现。</p>
        <div className="line example-models">
          <label>
            负责人使用
            <select value={lead} onChange={(e) => choose(e.target.value as Runtime)} disabled={action.busy}>
              <option value="codex">Codex</option>
              <option value="agy">Antigravity</option>
            </select>
          </label>
          <label>
            <input type="checkbox" checked={mixed} onChange={(e) => mix(e.target.checked)} disabled={action.busy} />
            两位同伴使用不同模型
          </label>
        </div>
        {missing.length > 0 && (
          <div className="warning note">
            {missing.map((r) => <p key={r}>{names[r]} · {issue(r)}</p>)}
            <button className="link" onClick={desk.connections}>检查运行连接</button>
          </div>
        )}
        {plan.members.map((p) => {
          const runtime = mixed && p.runtime ? p.runtime : lead
          return (
            <section className="example-member" key={p.name}>
              <Avatar color={p.color} size={36} />
              <div className="grow">
                <div className="line">
                  <strong>{p.name}</strong>
                  <span className="hint">{names[runtime]} · {plan.models[runtime]}</span>
                </div>
                <p>{p.role}</p>
                <p className="hint">{p.skill.name}　{toolLabels({ ...emptyPlan, tools: p.tools }, desk.data).join("、")}</p>
                <details>
                  <summary>查看方法{p.files.length ? "与 " + p.files.length + " 份材料" : " · 无原件"}</summary>
                  {p.files.map((name) => (
                    <details key={name}>
                      <summary>{name}</summary>
                      <pre tabIndex={0}>{plan.sources[name]}</pre>
                    </details>
                  ))}
                  <p className="pre">{p.skill.body}</p>
                </details>
              </div>
            </section>
          )
        })}
        <details className="example-brief">
          <summary>预览委托内容</summary>
          <p className="pre">{plan.brief}</p>
        </details>
      </div>
      <ErrorNote message={action.error} />
      <div className="actions">
        <button className="secondary" disabled={action.busy} onClick={close}>取消</button>
        <button className="primary" onClick={create} disabled={action.busy || missing.length > 0}>
          {action.busy && <Busy />}创建示例，暂不发送
        </button>
      </div>
    </Dialog>
  )
}
