import { useState } from "react"
import { names, providers, type Engine, type EngineChoices, type Participant, type Runtime, type TurnEngine } from "./api"
import { Avatar } from "./Avatar"
import { Dialog, type Desk } from "./shared"

function key(engine: Engine) {
  return engine.runtime + "/" + engine.model
}

type Speaker = Engine & { name: string }

export function TurnPicker({ desk, person, value, onChange, locked, previous, panel }: {
  desk: Desk; person: Speaker; value?: TurnEngine | null; locked: boolean
  onChange: (choice: TurnEngine | null) => void; previous?: Runtime; panel?: boolean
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
    {levels.some(level => level !== effort) ? <select aria-label={person.name + " 的推理强度"} title="推理强度" disabled={locked}
      value={effort} onChange={e => onChange({runtime:current.runtime,model:current.model,effort:e.target.value})}>
      {!levels.includes(effort) && <option disabled value={effort}>{effort || "自动"}</option>}
      {levels.map(level => <option key={level}>{level}</option>)}
    </select> : effort && <span className="hint">{effort}</span>}
    {(previous || person.runtime) !== current.runtime &&
      <span className="hint provider-switch">将向 {names[current.runtime]} 发送{panel ? "问题和共同材料" : "近期对话和获准内容"}</span>}
  </>
}

export function RoomModels({ desk, people, choices, saved, panel, close, apply }: {
  desk: Desk; people: Participant[]; choices: EngineChoices; saved?: EngineChoices; panel: boolean
  close: () => void; apply: (changes: EngineChoices) => void
}) {
  const [changes, set] = useState<EngineChoices>({})
  return <Dialog title="模型与推理强度" close={close} className="room-models">
    <div className="dialog-body">
      {people.map(person => {
        const id = person.member_id
        const value = id in changes ? changes[id] : choices[id]
        return <section key={id}>
          <div className="line">
            <Avatar color={person.color} size={24} />
            <strong className="grow">{person.name}</strong>
            {value && <span className="hint">{names[value.runtime]}</span>}
            {value && <button type="button" className="link small"
              aria-label={person.name + " 跟随默认"} onClick={() => set({ ...changes, [id]: null })}>跟随默认</button>}
          </div>
          <div className="turn-picker">
            <TurnPicker desk={desk} person={person} value={value} locked={false} panel={panel}
              previous={saved?.[id]?.runtime} onChange={choice => set({ ...changes, [id]: choice })} />
          </div>
        </section>
      })}
    </div>
    <div className="actions">
      <button type="button" className="secondary" onClick={close}>取消</button>
      <button type="button" className="primary" onClick={() => apply(changes)}>确定</button>
    </div>
  </Dialog>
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
    {terminal && <p className="hint">切换到 agy 前请先关闭这位成员的复核终端。</p>}
    {!verified && <p className="hint warn-text">
      {check.checking ? "正在核对模型…" : "未确认此模型可用。"}
      {!check.checking && <button type="button" className="link" onClick={desk.connections}>检查运行连接</button>}
    </p>}
  </div>
}
