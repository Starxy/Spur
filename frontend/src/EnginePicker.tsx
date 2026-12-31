import { useState } from "react"
import { names, providers, type Engine, type EngineChoices, type Participant, type Runtime, type TurnEngine } from "./api"
import type { Desk } from "./shared"

function key(engine: Engine) {
  return engine.runtime + "/" + engine.model
}

type Speaker = Engine & { name: string }

export function TurnPicker({ desk, person, value, onChange, locked, previous }: {
  desk: Desk; person: Speaker; value?: TurnEngine | null; locked: boolean
  onChange: (choice: TurnEngine | null) => void; previous?: Runtime
}) {
  const { runtimes } = desk.data
  const current = value || person
  const option = runtimes[current.runtime].models.find(m => m.id === current.model)
  const levels = option?.efforts || []
  const effort = value?.effort || option?.effort || ""
  const label = current.model + " · " + names[current.runtime]
  // A saved override can still be reset to the member's default.
  const canSwitch = !!value || providers.some(runtime =>
    runtimes[runtime].models.some(m => runtime !== current.runtime || m.id !== current.model))
  return <>
    {canSwitch ? <select className="turn-engine" aria-label={person.name + " 的对话模型"} disabled={locked}
      title={label} value={value ? key(value) : ""} onChange={e => {
        const choice = e.target.value
        if (!choice) return onChange(null)
        const runtime = providers.find(r => choice.startsWith(r + "/"))!
        onChange({runtime, model: choice.slice(runtime.length + 1)})
      }}>
      <option value="">{value ? "跟随默认 · " + person.model : label}</option>
      {value && !option && <option value={key(value)}>{label}（待核实）</option>}
      {providers.map(runtime => <optgroup key={runtime} label={names[runtime]}>
        {runtimes[runtime].models.map(m =>
          <option key={m.id} value={key({runtime,model:m.id})}>{m.id}</option>)}
        {!runtimes[runtime].models.length && <option disabled>暂无可用模型</option>}
      </optgroup>)}
    </select> : <span className="hint">{label}</span>}
    {levels.some(level => level !== effort) && <select aria-label={person.name + " 的推理强度"} title="推理强度" disabled={locked}
      value={effort} onChange={e => onChange({runtime:current.runtime,model:current.model,effort:e.target.value})}>
      {!levels.includes(effort) && <option disabled value={effort}>{effort || "自动"}</option>}
      {levels.map(level => <option key={level}>{level}</option>)}
    </select>}
    {(previous || person.runtime) !== current.runtime &&
      <span className="hint provider-switch">将向 {names[current.runtime]} 发送近期对话和获准内容</span>}
  </>
}

export function RoomPicker({ desk, people, choices, locked, update, saved }: {
  desk: Desk; people: Participant[]; choices: EngineChoices; locked: boolean
  update: (choices: EngineChoices) => void; saved?: EngineChoices
}) {
  const [id, set] = useState("")
  const person = people.find(p => p.member_id === id) || people[0]
  if (!person) return null
  return <>
    {people.length > 1 && <select aria-label="选择要换模型的成员" value={person.member_id}
      disabled={locked} onChange={e => set(e.target.value)}>
      {people.map(p => <option key={p.member_id} value={p.member_id}>{p.name}</option>)}
    </select>}
    <TurnPicker desk={desk} person={person} locked={locked} value={choices[person.member_id]}
      previous={saved?.[person.member_id]?.runtime}
      onChange={choice => update({...choices,[person.member_id]:choice})} />
  </>
}

export function ExecutionPicker({ native, set, locked }: {
  native: boolean; set: (v:boolean) => void; locked: boolean
}) {
  return <select value={native ? "native":"controlled"} disabled={locked} aria-label="工作模式"
    title="原生模式允许联网、读写工作区并使用终端。受限模式遵循单独授予的权限。"
    onChange={e => set(e.target.value === "native")}>
    <option value="native">原生模式</option>
    <option value="controlled">受限模式</option>
  </select>
}

export function EnginePicker({ desk, name, defaultEngine, value, onChange, terminal = false, locked = false }: {
  desk: Desk
  name: string
  defaultEngine: Engine
  value?: Engine | null
  onChange: (value?: Engine) => void
  terminal?: boolean
  locked?: boolean
}) {
  const { runtimes } = desk.data
  const active = value ?? defaultEngine
  const check = runtimes[active.runtime]
  const verified = check.models.some(o => o.id === active.model)
  const label = (engine: Engine) => {
    const option = runtimes[engine.runtime].models.find(o => o.id === engine.model)
    const effort = option?.effort
    return names[engine.runtime] + " · " + engine.model + (effort ? " · " + effort : "")
  }
  const engines = (["codex", "agy"] as Runtime[]).flatMap(runtime =>
    runtimes[runtime].models.map(m => ({ runtime, model: m.id })))
  return <div className="engine-picker">
    <label>
      模型
      <select aria-label={name + " 的模型"} title={label(active)} value={value ? key(value) : ""}
        disabled={locked} onChange={e => onChange(engines.find(m => key(m) === e.target.value))}>
        <option value="">跟随成员设置{value && " · " + label(defaultEngine)}</option>
        {value && !verified && <option value={key(value)}>{label(value)}（未核实）</option>}
        {(["codex", "agy"] as Runtime[]).map(runtime => {
          const choices = engines.filter(m => m.runtime === runtime)
          return <optgroup label={runtime === "agy" ? "Antigravity (agy)" : "Codex"} key={runtime}
            disabled={terminal && runtime === "agy"}>
            {choices.map(m => <option value={key(m)} key={key(m)}>{label(m)}</option>)}
            {!choices.length && <option disabled>{runtimes[runtime].checking ? "正在读取模型…" : "暂无可用模型"}</option>}
          </optgroup>
        })}
      </select>
    </label>
    {terminal && <p className="hint">切换到 agy 前请先关闭这位成员的课题终端。</p>}
    {!verified && <p className="hint warn-text">
      {check.checking ? "正在核对模型…" : "未确认此模型可用。"}
      {!check.checking && <button type="button" className="link" onClick={desk.connections}>检查运行连接</button>}
    </p>}
  </div>
}
