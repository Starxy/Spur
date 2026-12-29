import { useState } from "react"
import { createPortal } from "react-dom"
import { BookOpenCheck, FlaskConical } from "lucide-react"
import { Avatar } from "./Avatar"
import { changeEngine, EnginePicker, type Engines } from "./EnginePicker"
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

type ReadingPlan = Pick<Plan, "version" | "title" | "goal" | "brief" | "sources"> & {
  questions?: { title: string; phase: string; owner: string; resolution?: string; prompt: string }[]
  notes?: string[]
  install: string[]
  members: {
    name: string; color: Color; runtime: Runtime; model: string; duty: string
    skills: string[]; personal: string[]; files: string[]; tools: string[]
  }[]
}

export function ReadingExample({ desk, design = false }: { desk: Desk; design?: boolean }) {
  const path = design ? "/design-example" : "/reading-example"
  const [preview, show] = useState<ReadingPlan>()
  const [engines, choose] = useState<Engines>({})
  const action = useAction()
  function open() {
    void action.run(
      () => api<ReadingPlan | Created>(path),
      result => {
        if ("room_id" in result) goRoom(result.room_id)
        else {
          choose({})
          show(result)
        }
      }
    )
  }
  const close = () => {
    show(undefined)
    action.setError("")
  }
  return (
    <>
      <button type="button" className="link" disabled={action.busy} onClick={open}>
        {action.busy && !preview ? <Busy /> : <BookOpenCheck size={16} />}{design ? "调研与方案示例" : "SciKG 示例"}
      </button>
      {!preview && <ErrorNote message={action.error} />}
      {preview && (
        <Dialog title={preview.title} className="example reading-example" close={close} busy={action.busy}>
          <div className="dialog-body">
            <p>{preview.goal}</p>
            <p className="hint">
              {design ? "另建三位成员，使用公开题录和合成数据。创建课题不会发送委托。" :
                "另建三位成员和六份合成材料，保留已有分工。确认发送委托后才调用模型。"}
              {preview.members.some(p => p.tools.includes("run_python"))
                ? "课题中仅数据分析员可按授权运行脚本。" : "本机未启用脚本运行，按原表核对。"}
            </p>
            {preview.questions && <details className="plan-preview" open>
              <summary>研究计划 · {preview.questions.length} 个问题</summary>
              {preview.questions.map(q => <details key={q.title}>
                <summary>{q.owner} · {q.title}</summary>
                <p className="pre">{q.resolution || q.prompt}</p>
              </details>)}
              <details>
                <summary>示例记忆</summary>
                {preview.notes?.map(n => <p key={n}>{n}</p>)}
              </details>
            </details>}
            {preview.members.map(person => (
              <section className="example-member" key={person.name}>
                <Avatar color={person.color} size={36} />
                <div className="grow">
                  <strong>{person.name}</strong>
                  <p>{person.duty}</p>
                  <EnginePicker example desk={desk} name={person.name} defaultEngine={person}
                    value={engines[person.name]} locked={action.busy}
                    onChange={engine => choose(changeEngine(engines, person.name, engine))} />
                  <p className="hint">课题技能　{person.skills.join("、") || "无"}</p>
                  <details>
                    <summary>查看权限和 {person.files.length} 份原件</summary>
                    <p>工具　{toolLabels({ ...emptyPlan, tools: person.tools }, desk.data).join("、")}</p>
                    {!!person.personal.length && <p>仅单聊增加　{person.personal.join("、")}</p>}
                    {person.files.map(file => (
                      <details key={file}>
                        <summary>{file}</summary>
                        <pre tabIndex={0}>{preview.sources[file]}</pre>
                      </details>
                    ))}
                  </details>
                </div>
              </section>
            ))}
            {!!preview.install.length && (
              <details>
                <summary>补充 {preview.install.length} 个内置技能包</summary>
                <p className="hint">{preview.install.join("、")}</p>
              </details>
            )}
            <details className="example-brief">
              <summary>预览首条委托</summary>
              <p className="pre">{preview.brief}</p>
            </details>
            <ErrorNote message={action.error}>
              <button type="button" className="link" disabled={action.busy} onClick={open}>重新预览</button>
            </ErrorNote>
          </div>
          <div className="actions">
            <button type="button" className="secondary" disabled={action.busy} onClick={close}>取消</button>
            <button type="button" className="primary" disabled={action.busy} onClick={() => action.run(
              () => api<Created>(path, "POST", { version: preview.version, engines }),
              result => { close(); goRoom(result.room_id) }
            )}>
              {action.busy && <Busy />}创建课题，暂不发送
            </button>
          </div>
        </Dialog>
      )}
    </>
  )
}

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
  function issue(runtime: Runtime, model = plan.models[runtime]) {
    return unavailable({ ...emptyPlan, model }, desk.data.runtimes[runtime])
  }
  const [engines, update] = useState<Engines>({})
  const [lead, choose] = useState<Runtime>(() => issue("codex") && !issue("agy") ? "agy" : "codex")
  const [mixed, mix] = useState(() => !issue("codex") && !issue("agy"))
  const action = useAction()
  function defaultEngine(p: Plan["members"][number]) {
    const runtime = mixed && p.runtime ? p.runtime : lead
    return { runtime, model: plan.models[runtime] }
  }
  const missing = plan.members.flatMap(p => {
    const {runtime, model} = engines[p.name] ?? defaultEngine(p)
    const warning = issue(runtime, model)
    return warning ? [p.name + " · " + names[runtime] + " · " + warning] : []
  })
  function create() {
    void action.run(
      () => api<Created>("/example", "POST", { version: plan.version, lead, mixed, engines }),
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
        <p className="hint">上方设置决定预设模型。下方可为每位成员单独选择。</p>
        {missing.length > 0 && (
          <div className="warning note">
            {missing.map((r) => <p key={r}>{r}</p>)}
            <button className="link" onClick={desk.connections}>检查运行连接</button>
          </div>
        )}
        {plan.members.map((p) => {
          const active = engines[p.name] ?? defaultEngine(p)
          return (
            <section className="example-member" key={p.name}>
              <Avatar color={p.color} size={36} />
              <div className="grow">
                <div className="line">
                  <strong>{p.name}</strong>
                  <span className="hint">{names[active.runtime]} · {active.model}</span>
                </div>
                <p>{p.role}</p>
                <EnginePicker example desk={desk} name={p.name} defaultEngine={defaultEngine(p)}
                  value={engines[p.name]} locked={action.busy}
                  onChange={engine => update(changeEngine(engines, p.name, engine))} />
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
