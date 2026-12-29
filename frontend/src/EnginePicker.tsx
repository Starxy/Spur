import { names, type Engine, type Runtime } from "./api"
import type { Desk } from "./shared"

export type Engines = Record<string, Engine>

export function changeEngine(choices: Engines, name: string, engine?: Engine) {
  const next = { ...choices }
  if (engine) next[name] = engine
  else delete next[name]
  return next
}

function key(engine: Engine) {
  return engine.runtime + "/" + engine.model
}

export function EnginePicker({ desk, name, defaultEngine, value, onChange, terminal = false, example = false, locked = false }: {
  desk: Desk
  name: string
  defaultEngine: Engine
  value?: Engine | null
  onChange: (value?: Engine) => void
  terminal?: boolean
  example?: boolean
  locked?: boolean
}) {
  const { runtimes } = desk.data
  const active = value ?? defaultEngine
  const check = runtimes[active.runtime]
  const verified = check.models.some(o => o.id === active.model)
  const label = (engine: Engine) => {
    const option = runtimes[engine.runtime].models.find(o => o.id === engine.model)
    const effort = option?.effort || (option && engine.runtime === "codex" ? "low" : "")
    return names[engine.runtime] + " · " + engine.model + (effort ? " · " + effort : "")
  }
  const engines = (["codex", "agy"] as Runtime[]).flatMap(runtime =>
    runtimes[runtime].models.map(m => ({ runtime, model: m.id })))
  return <div className="engine-picker">
    <label>
      模型
      <select aria-label={name + " 的模型"} title={label(active)} value={value ? key(value) : ""}
        disabled={locked} onChange={e => onChange(engines.find(m => key(m) === e.target.value))}>
        <option value="">{example ? "预设" : "跟随成员设置"}{(example || value) && " · " + label(defaultEngine)}</option>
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
    {example && <span className="hint engine-selected">{label(active)}</span>}
    {terminal && <p className="hint">切换到 agy 前请先关闭这位成员的课题终端。</p>}
    {!verified && <p className="hint warn-text">
      {check.checking ? "正在核对模型…" : "未确认此模型可用。"}
      {!check.checking && <button type="button" className="link" onClick={desk.connections}>检查运行连接</button>}
    </p>}
  </div>
}
