import { useLayoutEffect, useRef, useState, type FormEvent } from "react"
import { Archive, ArrowUpRight, FileChartColumn, MessageCircle, RotateCcw } from "lucide-react"
import { Dialog } from "../shared"
import { Avatar } from "./Avatar"
import { AgentTools, ToolLibrary } from "./Toolbox.tsx"
import { allowedTools } from "./toolbox.mts"
import { colors, stages, stageNames, type Agent, type Card, type Navigate, type Save, type Study } from "./model.mts"

export type Editor =
  | { type: "create" | "goal" }
  | { type: "agent"; value?: Agent; tools?: boolean }
  | { type: "tools" }
  | { type: "card"; value: Card }

export function makeCard(data: Partial<Card> = {}): Card {
  return {
    id: crypto.randomUUID(), title: "", detail: "", kind: "研究任务", stage: "todo", owner: "human", ...data,
  }
}

type Base = { study: Study; save: Save; close: () => void; error: string; saving: boolean }

function Foot({ name, close, error, saving }: Pick<Base, "close" | "error" | "saving"> & { name: string }) {
  return <>
    {error && <p className="error" role="alert">{error}</p>}
    <div className="actions"><button type="button" className="secondary" disabled={saving} onClick={close}>取消</button>
      <button className="primary" disabled={saving}>{saving ? "正在保存" : name}</button></div>
  </>
}

function GoalEditor({ study, save, isNew, ...base }: Base & { isNew: boolean }) {
  const [title, setTitle] = useState(isNew ? "" : study.title)
  const [goal, setGoal] = useState(isNew ? "" : study.goal)
  const nameInput = useRef<HTMLInputElement>(null)
  useLayoutEffect(() => { nameInput.current?.focus() }, [])
  return <Dialog title={isNew ? "新建课题" : "编辑课题"} close={base.close} className="rs-form">
    <form onSubmit={e => {
      e.preventDefault()
      void save({ type: isNew ? "create" : "goal", title: title.trim(), goal: goal.trim() })
    }}>
      <label>课题名称<input required maxLength={120} ref={nameInput} value={title} onChange={e => setTitle(e.target.value)}
        placeholder="例如，分子调控网络构建" /></label>
      <label>研究问题<textarea rows={4} maxLength={2000} required value={goal} onChange={e => setGoal(e.target.value)}
        placeholder="这项研究最终要回答什么问题？" /></label>
      {isNew && <p className="note">创建后可把材料交给团队研究，或先在看板上分工。预置五位可调整的智能体。仅供本机合成课题使用。</p>}
      <Foot {...base} name={isNew ? "创建课题" : "保存课题"} />
    </form>
  </Dialog>
}

function AgentEditor({ study, save, original, talk, open, tools, ...base }: Base & {
  original?: Agent; talk: (id: string) => void; open: Navigate; tools?: boolean
}) {
  const [item, update] = useState<Agent>(() => original ?? {
    id: crypto.randomUUID(), name: "", role: "", instructions: "", avatar: colors[study.agents.length % colors.length],
  })
  const [warning, setWarning] = useState("")
  function submit(e: FormEvent) {
    e.preventDefault()
    const name = item.name.trim()
    if (!/^[\p{L}\p{N}_-]+$/u.test(name)) return setWarning("名字请使用中英文、数字、下划线或短横线。")
    if (study.agents.some(a => a.id !== item.id && a.name.toLowerCase() === name.toLowerCase())) {
      return setWarning("已有同名智能体，请换一个名字。")
    }
    void save({ type: "agent", agent: { ...item, name, role: item.role.trim(), instructions: item.instructions.trim(),
      tools: item.tools == null ? item.tools : allowedTools(study.toolbox, item) } })
  }
  const assigned = study.cards.filter(c => c.owner === item.id && !c.archived && c.stage !== "done")
  const judgments = original?.id === "data" ? study.reports.filter(r => r.judgmentId) : []
  return <Dialog title={original ? "智能体资料" : "添加智能体"} close={base.close} className="rs-form">
    <form onSubmit={submit}>
      <div className="rs-swatches" role="group" aria-label="选择头像">
        {colors.map((color, index) => <button key={color} type="button" aria-pressed={item.avatar === color}
          aria-label={"头像 " + (index + 1)} onClick={() => update({ ...item, avatar: color })}><Avatar color={color} /></button>)}
      </div>
      <div className="rs-fields">
        <label>名字<input required autoFocus={!original} maxLength={14} value={item.name}
          placeholder="用于 @ 点名" onChange={e => update({ ...item, name: e.target.value })} /></label>
        <label>研究角色<input required maxLength={32} value={item.role} placeholder="例如，图表审阅"
          onChange={e => update({ ...item, role: e.target.value })} /></label>
      </div>
      <label>职责与回答方式<textarea required maxLength={700} rows={4} value={item.instructions}
        placeholder="说明这个角色擅长什么、回答要有什么依据、哪些结论需要保留。"
        onChange={e => update({ ...item, instructions: e.target.value })} /></label>
      <p className="note">模型 {study.model} · {item.id === "lead" ? "主持讨论，可直接研究或委派问题" : "参与讨论，受托后自主选择工具"}</p>
      <AgentTools study={study} agent={item} expanded={tools} change={tools => update({ ...item, tools })}/>
      {original && <div className="rs-assigned">
        <button type="button" className="link" onClick={() => talk(original.id)}><MessageCircle size={15}/>单独对话</button>
        <span>负责 {assigned.length} 项未完成任务</span></div>}
      {!!assigned.length && <div className="rs-member-records">
        {assigned.map(c => <button key={c.id} type="button" onClick={() => open({
          card: c.id, report: undefined, view: "board",
        })}><small>{stageNames[c.stage]}</small><span>{c.title}</span><ArrowUpRight size={14}/></button>)}
      </div>}
      {!!judgments.length && <div className="rs-member-records">
        <b>数据角色的正式判断</b>
        {judgments.map(r => <button key={r.taskId} type="button" onClick={() => open({
          report: r.taskId, card: undefined, direct: "data", view: "reports",
        })}><FileChartColumn size={15}/><span>{r.covered}/{r.expected} · {r.question}</span><ArrowUpRight size={14}/></button>)}
      </div>}
      <Foot {...base} error={warning || base.error} name={original ? "保存资料" : "加入课题"} />
    </form>
  </Dialog>
}

function CardEditor({ original, study, save, ...base }: Base & { original: Card }) {
  const [card, set] = useState(original)
  const existing = study.cards.some(c => c.id === original.id)
  const source = study.messages.find(m => m.id === original.source)
  function apply<K extends keyof Card>(field: K, value: Card[K]) {
    set(current => ({ ...current, [field]: value }))
  }
  return <Dialog title={existing ? "编辑任务" : "新建任务"} close={base.close} className="rs-form">
    <form onSubmit={e => {
      e.preventDefault()
      const { archived, ...data } = card
      void save({ type: "card", card: { ...data, title: data.title.trim(), kind: data.kind.trim() } })
    }}>
      <label>任务名称<input required maxLength={120} autoFocus value={card.title}
        onChange={e => apply("title", e.target.value)} placeholder="需要团队解决什么问题？" /></label>
      <label>任务说明<textarea rows={4} maxLength={3500} value={card.detail}
        placeholder="写下需要的材料、步骤或验收条件。" onChange={e => apply("detail", e.target.value)} /></label>
      <div className="rs-fields">
        <label>负责人<select value={card.owner} onChange={e => apply("owner", e.target.value)}>
          <option value="human">我 · 研究者</option>
          {study.agents.map(a => <option value={a.id} key={a.id}>{a.name} · {a.role}</option>)}
        </select></label>
        <label>任务状态<select value={card.stage} onChange={e => apply("stage", e.target.value as Card["stage"])}>
          {stages.map(s => <option key={s} value={s}>{stageNames[s]}</option>)}
        </select></label>
        <label>类别<input value={card.kind} required maxLength={16} list="kinds" onChange={e => apply("kind", e.target.value)} />
          <datalist id="kinds">{["文献研究", "数据核查", "研究设计", "方法评审", "待决问题", "统计分析", "论文写作"].map(k => <option key={k}>{k}</option>)}</datalist>
        </label>
        <label>截止日期<input type="date" value={card.due ?? ""} onChange={e => apply("due", e.target.value || null)} /></label>
      </div>
      {!!study.reports.length && <label>关联报告<select value={card.taskId ?? ""} disabled={!!source?.taskId || !!card.runId}
        onChange={e => apply("taskId", e.target.value || null)}>
        <option value="">无</option>
        {study.reports.map(r => <option key={r.taskId} value={r.taskId}>{r.covered}/{r.expected} · {r.question} · #{r.reportId.slice(-4)}</option>)}
      </select></label>}
      <p className="note">保存分工不会调用模型。打开卡片后可以请负责人给出建议。</p>
      {source && source.channel !== "team" && <p className="note">这条答复来自单聊。创建后，任务标题和说明会出现在本课题看板。</p>}
      {existing && <button type="button" className="rs-archive" disabled={base.saving}
        onClick={() => save({ type: card.archived ? "restore" : "archive", id: card.id })}>
        {card.archived ? <><RotateCcw size={15}/>恢复任务</> : <><Archive size={15}/>归档任务</>}</button>}
      <Foot {...base} name={existing ? "保存任务" : "创建任务"}/>
    </form>
  </Dialog>
}

export function EditorDialog({ editor, talk, open, edit, ...base }: Base & {
  editor: Editor; talk: (id: string) => void; open: Navigate; edit: (item: Editor) => void
}) {
  if (editor.type === "tools") return <ToolLibrary study={base.study} close={base.close}
    edit={value => edit({ type: "agent", value, tools: true })}/>
  if (editor.type === "card") return <CardEditor {...base} original={editor.value}/>
  if (editor.type === "agent") return <AgentEditor {...base} original={editor.value} talk={talk} open={open} tools={editor.tools}/>
  return <GoalEditor {...base} isNew={editor.type === "create"}/>
}

