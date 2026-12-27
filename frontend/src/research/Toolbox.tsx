import { useState } from "react"
import { Boxes, Check, Globe2, LockKeyhole, RotateCcw, Search, Settings2 } from "lucide-react"
import { Dialog } from "../shared"
import { Avatar } from "./Avatar"
import { products, type Product } from "./inquiry.mts"
import { agentFor, type Agent, type Study } from "./model.mts"
import { allowedTools, matchingTools, roundTools, type Scopes, type Toolbox } from "./toolbox.mts"
import "./toolbox.css"

function categories(box: Toolbox) {
  return [...new Set(box.tools.map(t => t.category))]
}

export function ToolLibrary({ study, close, edit }: {
  study: Study; close: () => void; edit: (agent: Agent) => void
}) {
  const [search, setSearch] = useState("")
  const [category, setCategory] = useState("")
  const [member, setMember] = useState("")
  const box = study.toolbox
  const person = agentFor(study, member)
  const filtered = matchingTools(box, search, category)
  return <Dialog title="工具仓库" close={close} className="tb-library">
    <div className="tb-toolbar">
      <label><Search size={16}/><input type="search" aria-label="搜索工具" value={search}
        placeholder="按工具名或用途搜索" onChange={e => setSearch(e.target.value)}/></label>
      <select aria-label="查看智能体的工具范围" value={member} onChange={e => setMember(e.target.value)}>
        <option value="">全部智能体</option>
        {study.agents.map(a => <option value={a.id} key={a.id}>{a.name} · {a.role}</option>)}
      </select>
    </div>
    <div className="tb-filters" role="group" aria-label="工具分类">
      {["", ...categories(box)].map(key => <button key={key} aria-pressed={category === key}
        onClick={() => setCategory(key)}>{key || "全部"} <span>{matchingTools(box, search, key).length}</span></button>)}
    </div>
    {person ? <div className="tb-member">
      <Avatar color={person.avatar} size={28}/>
      <b>{person.name}</b>
      <span>{person.tools == null ? "预设" : "自定"} · {allowedTools(box, person).length} 项</span>
      <button className="link" onClick={() => edit(person)}><Settings2 size={15}/>配置工具</button>
    </div> : <p className="tb-tip">点成员名可调整工具范围。联网查询还需在开始研究时单独开启。</p>}
    <div className="tb-items" role="region" aria-label="工具列表" tabIndex={0}>
      {filtered.map(tool => {
        const available = study.agents.filter(a => allowedTools(box, a).includes(tool.id))
        return <article key={tool.id}>
          <section>
            <h3>{tool.label}<small data-online={tool.online}>{tool.access}</small></h3>
            <p>{tool.description}</p>
            {tool.id === "read_skill" && !!box.skills?.length && <details className="tb-methods">
              <summary>可查阅的方法 · {box.skills.length} 项</summary>
              {box.skills.map(skill => <p key={skill.name}>
                <b>{skill.name}</b>　{skill.description}
              </p>)}
            </details>}
          </section>
          <div className="tb-grants">
            {person ? available.includes(person)
              ? <span><Check size={15}/>已允许</span> : <small><LockKeyhole size={14}/>未允许</small>
              : available.length ? available.map(a => <button className="link" key={a.id}
                onClick={() => edit(a)}>{a.name}</button>) : <small>暂未分配</small>}
          </div>
        </article>
      })}
      {!filtered.length && <div className="tb-empty">
        <p>当前分类没有匹配的工具。</p>
        <button className="link" onClick={() => { setSearch(""); setCategory("") }}>清除筛选</button>
      </div>}
    </div>
  </Dialog>
}

type ChoiceProps = {
  box: Toolbox; value: string[]; permitted?: string[]; change: (selection: string[] | null) => void
}

function ToolChoices({ box, value, permitted, change }: ChoiceProps) {
  return <div className="tb-choices">
    <div className="tb-choice-actions">
      <b>已选 {value.length} 项</b>
      <button type="button" className="link" onClick={() => change([])}>清空</button>
      <button type="button" className="link" onClick={() => change(null)}>
        <RotateCcw size={14}/>{permitted ? "沿用课题设置" : "恢复预设"}</button>
    </div>
    {!value.length && <p className="tb-tip">这位成员将无法调用工具，仍可接收委派和给出意见。</p>}
    {categories(box).map(category => <fieldset key={category}>
      <legend>{category}</legend>
      {box.tools.filter(t => t.category === category).map(tool => {
        const locked = !!permitted && !permitted.includes(tool.id)
        return <label key={tool.id}>
          <input type="checkbox" checked={value.includes(tool.id)} disabled={locked} aria-label={tool.label}
            onChange={e => change(e.target.checked ? [...value, tool.id] : value.filter(n => n !== tool.id))}/>
          <span>{tool.label}<small>{locked ? "课题未授权" : tool.access}</small></span>
        </label>
      })}
    </fieldset>)}
    <p className="tb-tip">公开文献检索需单独授权。Python 分析需要本机离线容器。</p>
  </div>
}

export function AgentTools({ study, agent, expanded, change }: {
  study: Study; agent: Agent; expanded?: boolean; change: (tools: Agent["tools"]) => void
}) {
  const names = allowedTools(study.toolbox, agent)
  return <details className="tb-advanced" open={expanded}>
    <summary>高级选项 · 工具范围 <small>{agent.tools == null ? "预设" : "自定"} {names.length} 项</small></summary>
    <p className="tb-tip">保存后用于本课题新开的团队研究，进行中的研究沿用原授权。</p>
    {agent.tools && names.length < agent.tools.length &&
      <p className="tb-tip">有扩展未加载。保存后只保留下方勾选的工具。</p>}
    <ToolChoices box={study.toolbox} value={names} change={change}/>
  </details>
}

export type Options = {
  maxTurns: number; maxCalls: number; maxIdle: number; scopes: Scopes; online: boolean; focus?: string
  calling: "structured" | "functions"; deliverables: Product[]
}

function TemporaryTools({ study, agent, options, change, close }: {
  study: Study; agent: Agent; options: Options; change: (scopes: Scopes) => void; close: () => void
}) {
  const permitted = allowedTools(study.toolbox, agent)
  const [draft, setDraft] = useState<string[] | null>(() => Object.hasOwn(options.scopes, agent.id)
    ? roundTools(study.toolbox, agent, options.scopes, true) : null)
  return <Dialog title={agent.name + " · 本轮工具范围"} close={close} className="tb-scope">
    <p className="tb-tip">在已授权的范围内选择。要增加权限，请转到工具仓库修改成员资料。</p>
    <ToolChoices box={study.toolbox} permitted={permitted} value={draft ?? permitted} change={setDraft}/>
    <div className="actions">
      <button className="secondary" onClick={close}>取消</button>
      <button className="primary" onClick={() => {
        const next = { ...options.scopes }
        if (draft == null) delete next[agent.id]
        else next[agent.id] = draft
        change(next)
        close()
      }}>应用到本轮</button>
    </div>
  </Dialog>
}

export function RoundSettings({ study, options, change, disabled }: {
  study: Study; options: Options; change: (value: Options) => void; disabled: boolean
}) {
  const [selected, select] = useState("")
  const member = agentFor(study, selected)
  const online = study.agents.some(a => roundTools(study.toolbox, a, options.scopes, true).includes("literature"))
  const count = Object.keys(options.scopes).length
  return <details className="tb-advanced tb-round">
    <summary>高级选项 <small>{count ? count + " 位成员已单独设置" : "工具范围与研究预算"}</small></summary>
    <div className="tb-budget">
      <label>全队模型请求上限
        <input type="number" min={6} max={48} value={options.maxTurns || ""} disabled={disabled}
          onChange={e => change({ ...options, maxTurns: Number(e.target.value) })}/><small>6 至 48 次</small>
      </label>
      <label>成员每次受托的工具上限
        <input type="number" min={1} max={12} value={options.maxCalls || ""} disabled={disabled}
          onChange={e => change({ ...options, maxCalls: Number(e.target.value) })}/><small>1 至 12 次</small>
      </label>
      <label>连续未新增依据的操作上限
        <input type="number" min={2} max={8} value={options.maxIdle || ""} disabled={disabled}
          onChange={e => change({ ...options, maxIdle: Number(e.target.value) })}/><small>2 至 8 次</small>
      </label>
    </div>
    <p className="tb-tip">达到连续未新增依据的上限后，成员交回发现，负责人汇总已有结果并接受核对。</p>
    <fieldset className="tb-products">
      <legend>指定本轮要交付的成果</legend>
      <p className="tb-tip">可留空，由团队根据问题决定。勾选后会检查成果是否已生成，内容仍需复核。</p>
      {(Object.keys(products) as Product[]).map(product => <label key={product}>
        <input type="checkbox" disabled={disabled} checked={options.deliverables.includes(product)}
          onChange={e => change({ ...options, deliverables: e.target.checked ? [...options.deliverables, product]
            : options.deliverables.filter(p => p !== product) })}/>
        {products[product]}
      </label>)}
      {options.deliverables.includes("checked_rule") && <p className="tb-tip">
        适用于编号和顺序不应改变判断的记录。检验通过后，仍需独立样本核查准确性。
      </p>}
    </fieldset>
    <label className="tb-calling">
      <span>模型调用方式</span>
      <select aria-label="模型调用方式" value={options.calling} disabled={disabled}
        onChange={e => change({ ...options, calling: e.target.value === "functions" ? "functions" : "structured" })}>
        <option value="structured">结构化输出</option>
        <option value="functions">原生函数调用</option>
      </select>
      <small className="tb-tip">{options.calling === "functions"
        ? "模型需要支持原生工具调用。每次请求只执行一个通过校验的动作。"
        : "模型按指定格式返回动作，由工作台核对后执行。"}</small>
    </label>
    <label className="tb-online"><input type="checkbox" checked={online && options.online}
      disabled={disabled || !online} onChange={e => change({ ...options, online: e.target.checked })}/>
      <span><Globe2 size={15}/>允许本轮检索公开文献
        <small>{online ? "允许向 Europe PMC 发送检索词或开放论文编号。检索词由模型生成，可能含材料中的词句。仅用可公开的合成内容。"
          : "没有成员获准检索公开文献。"}</small></span>
    </label>
    <h3>本轮工具范围</h3>
    <p className="tb-tip">可逐人收窄权限。开始研究后，这一轮的设置保持不变。</p>
    <div className="tb-roster">
      {study.agents.map(a => <button type="button" key={a.id} disabled={disabled}
        aria-label={"调整" + a.name + "的本轮工具"} onClick={() => select(a.id)}>
        <Avatar color={a.avatar} size={25}/><span>{a.name}<small>{a.role}</small></span>
        <small>{Object.hasOwn(options.scopes, a.id) && "自定 · "}
          {roundTools(study.toolbox, a, options.scopes, options.online).length} 项</small><Settings2 size={15}/>
      </button>)}
    </div>
    {member && <TemporaryTools study={study} agent={member} options={options} close={() => select("")}
      change={scopes => change({ ...options, scopes })}/>}
  </details>
}

export function ToolboxLink({ open }: { open: () => void }) {
  return <button className="link tb-link" onClick={open}><Boxes size={16}/>工具仓库</button>
}
