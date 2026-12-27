import { useEffect, useLayoutEffect, useRef, useState } from "react"
import { useQuery } from "@tanstack/react-query"
import { ArrowRight, FileText, Files, FileUp, Replace, TextCursorInput, Trash2 } from "lucide-react"
import { Busy, Dialog, errorText, modelDestination } from "../shared"
import { Avatar } from "./Avatar"
import { agentFor, type Study } from "./model.mts"
import { RoundSettings, ToolboxLink, type Options } from "./Toolbox.tsx"
import { roundTools } from "./toolbox.mts"
import {
  asMaterial, linesOf, materialList, products, validateMaterial, type Desk, type Inquiry, type Material, type Original, type Selection,
} from "./inquiry.mts"

function Paste({ close, submit }: { close: () => void; submit: (file: Material) => void }) {
  const [name, setName] = useState("笔记.txt")
  const [text, setText] = useState("")
  const [error, setError] = useState("")
  const content = useRef<HTMLTextAreaElement>(null)
  useLayoutEffect(() => { content.current?.focus() }, [])
  return <Dialog title="粘贴材料" close={close} className="rs-form">
    <form onSubmit={e => {
      e.preventDefault()
      try {
        const file = { name: name.trim(), text }
        validateMaterial(file)
        submit(file)
        close()
      } catch (e) { setError((e as Error).message) }
    }}>
      <label>材料名称<input value={name} onChange={e => setName(e.target.value)} maxLength={120} required/></label>
      <label>材料内容<textarea rows={7} ref={content} required value={text} onChange={e => setText(e.target.value)}/></label>
      <p className="note">如果粘贴的是表格，请在名称后加 .csv 或 .tsv，第一行写列名。</p>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="actions"><button type="button" className="secondary" onClick={close}>取消</button>
        <button className="primary">添加材料</button></div>
    </form>
  </Dialog>
}

function PickFiles({ replace, disabled, select }: {
  replace?: string; disabled: boolean; select: (files: File[]) => void
}) {
  return <label className={replace ? "iq-swap" : "secondary iq-pick"}>
    {replace ? <><Replace size={14}/>替换</> : <><FileUp size={17}/>选择文件</>}
    <input type="file" multiple={!replace} disabled={disabled} accept=".csv,.tsv,.txt,.md,text/plain,text/csv"
      aria-label={replace ? "替换" + replace : "选择材料文件"}
      onChange={e => {
        const files = Array.from(e.target.files ?? [])
        e.target.value = ""
        if (files.length) select(files)
      }}/>
  </label>
}

type Props = {
  study: Study; previous?: Inquiry; busy: boolean; problem: string; cancel?: () => void
  preview: (target: Selection) => void; openTools: () => void
  start: (files: ReturnType<typeof materialList>, options: Options) => void
}

export function Intake({ study, previous, busy, problem, cancel, preview, openTools, start }: Props) {
  const [items, setItems] = useState<(Original | Material)[]>(previous?.sources ?? [])
  const [options, setOptions] = useState<Options>(() => ({
    focus: previous?.goal && previous.question !== previous.goal ? previous.question : "",
    maxTurns: previous?.maxCalls ? previous.maxTurns : 24, maxCalls: previous?.maxCalls ?? 5,
    maxIdle: previous?.objective?.maxIdle ?? 3,
    online: false, scopes: {}, calling: previous?.calling ?? "structured",
    deliverables: previous?.delivery?.requested ?? [],
  }))
  const [reading, setReading] = useState(false)
  const [paste, setPaste] = useState(false)
  const [issue, setIssue] = useState("")
  const leader = agentFor(study, "lead")!
  const disabled = busy || reading
  const scopes = Object.fromEntries(study.agents.map(a =>
    [a.id, roundTools(study.toolbox, a, options.scopes, options.online)]))
  const available = new Set(Object.values(scopes).flat())
  const producible = new Set(study.toolbox.tools.filter(t => available.has(t.id)).flatMap(t => t.produces ?? []))
  const online = available.has("literature")
  const withinBudget = Number.isInteger(options.maxTurns) && options.maxTurns >= 6 && options.maxTurns <= 48
    && Number.isInteger(options.maxCalls) && options.maxCalls >= 1 && options.maxCalls <= 12
    && Number.isInteger(options.maxIdle) && options.maxIdle >= 2 && options.maxIdle <= 8
  function apply(files: Material[], index?: number) {
    const next = index === undefined ? items.concat(files) : items.map((item, i) => i === index ? files[0] : item)
    materialList(next)
    setItems(next)
    setIssue("")
  }
  async function choose(files: File[], index?: number) {
    setReading(true)
    try {
      if (files.length > 6) throw new Error("每次最多选择 6 份材料。")
      apply(await Promise.all(files.map(asMaterial)), index)
    } catch (error) { setIssue((error as Error).message) }
    finally { setReading(false) }
  }
  return <div className="iq-grid">
    <section className="iq-main">
      <h1>{study.goal}</h1>
      <label className="iq-focus">本轮问题 <small>选填，留空时使用上方的研究问题</small>
        <textarea rows={2} disabled={disabled} maxLength={2000} value={options.focus} aria-label="本轮问题"
          onChange={e => setOptions({ ...options, focus: e.target.value })}
          placeholder="想查清什么？可补充指标含义、材料之间的关系或判断条件。"/>
      </label>
      <h2><Files size={18}/>{previous ? "调整本轮材料" : "提供研究材料"}</h2>
      {previous && <p>原记录保留。新一轮使用当前课题的工具范围，公开检索需重新开启。</p>}
      <div className="iq-files">
        {items.map((file, i) => <div key={i}>
          <button className="iq-file-name" onClick={() => preview({ source: file })}>
            <FileText size={16}/><span>{file.name}</span>
            <small>{"rev" in file ? "沿用" : linesOf(file.text).length + " 行"}</small>
          </button>
          <PickFiles replace={file.name} disabled={disabled} select={files => choose(files, i)}/>
          <button className="rs-icon" aria-label={"移除" + file.name} disabled={disabled}
            onClick={() => { setIssue(""); setItems(items.filter((_, at) => i !== at)) }}><Trash2 size={15}/></button>
        </div>)}
      </div>
      <div className="iq-actions">
        <PickFiles disabled={disabled || items.length >= 6} select={choose}/>
        <button className="rs-plain" disabled={disabled || items.length >= 6} onClick={() => setPaste(true)}>
          <TextCursorInput size={16}/>粘贴文字</button>
      </div>
      <p className="iq-small">支持 UTF-8 文本、Markdown、CSV 和 TSV 表格。最多 6 份，每份 64 KiB 以内，合计不超过 256 KiB。</p>
      <RoundSettings study={study} options={options} disabled={disabled} change={setOptions}/>
      <div className="iq-permission">
        <p>{online && !items.length ? "可直接从公开文献开始研究。" : "团队可读取所选材料并自行选用工具。"}
          {withinBudget && <>最多请求模型 <b>{options.maxTurns}</b> 次，含成员报告和最终答复的逐项核对。</>}</p>
        <p>接收问题、材料片段和工具结果的模型</p>
        <p>{modelDestination(study)}</p>
        {online && <p className="iq-warning">本轮允许向 Europe PMC 发送模型生成的检索词或论文编号。</p>}
        {study.toolbox.tools.some(t => t.produces) && options.deliverables.map(p => !producible.has(p) &&
          <p key={p} className="iq-warning">按本轮授权，没有成员能交付{products[p]}。</p>)}
        {options.deliverables.includes("checked_rule") && !items.length &&
          <p className="iq-warning">检验逐条规则需要上传带标识的原件。</p>}
        {!available.size && <p className="iq-warning">全员都没有可用工具，本轮无法查证材料。</p>}
        {!withinBudget && <p role="alert" className="iq-error">请在高级选项中填写范围内的整数。</p>}
        <small>仅使用合成材料 · {online ? "允许公开检索" : "不做公开检索"}
          {(available.has("python") || available.has("analysis_job") || available.has("test_rule")) && " · Python 在离线容器运行"}</small>
      </div>
      {(issue || problem) && <p className="iq-error" role="alert">{issue || problem}</p>}
      <div className="iq-actions">
        <button className="primary" disabled={disabled || (!items.length && !online) || !withinBudget}
          onClick={() => {
            setIssue("")
            start(items.length ? materialList(items) : [], { ...options, scopes, online, focus: options.focus?.trim() || undefined })
          }}>
          {reading ? "正在读取" : busy ? "正在提交" : "开始研究"}<ArrowRight size={16}/></button>
        {cancel && <button className="rs-plain" disabled={busy} onClick={cancel}>取消</button>}
      </div>
    </section>
    <aside className="iq-aside">
      <div className="iq-who"><Avatar color={leader.avatar} size={36}/><span>{leader.name}<small>{leader.role}</small></span></div>
      <p>{leader.name}可以自己查证，也可以把问题委派给成员。每位成员根据结果决定继续查、换方法或交回意见。</p>
      <h2>本轮授权 <small>共 {available.size} 种工具</small></h2>
      <div className="iq-grants">{study.agents.map(a => <details key={a.id}>
        <summary><b>{a.name}</b> · {a.role}<small>{scopes[a.id].length} 项</small></summary>
        <p>{study.toolbox.tools.filter(t => scopes[a.id].includes(t.id)).map(t => t.label).join("、") || "不调用工具"}</p>
      </details>)}</div>
      <ToolboxLink open={openTools}/>
      <p className="iq-small">工具需有相应材料或前序证据才能使用。成员意见供你判断，研究不会自动建卡或批准比较。</p>
    </aside>
    {paste && <Paste close={() => setPaste(false)} submit={file => apply([file])}/>}
  </div>
}

export function SourceDialog({ selection, desk, study, run, close, onDenied }: {
  selection: Selection; desk: Desk; study: string; run?: string; close: () => void; onDenied: (error: unknown) => void
}) {
  const { source, line } = selection
  const stored = "rev" in source
  const query = useQuery({
    queryKey: ["inquiry", study, run, stored ? source.rev : "local"],
    queryFn: ({ signal }) => {
      if (stored && run) return desk.original(study, run, source.id, signal)
      throw new Error()
    },
    enabled: stored, gcTime: 0, retry: false,
  })
  const selected = useRef<HTMLDivElement>(null)
  const text = stored ? query.data?.rev === source.rev ? query.data.text : undefined : source.text
  const [page, setPage] = useState(Math.floor(((line ?? 1) - 1) / 80))
  const lines = linesOf(text ?? "")
  useEffect(() => {
    if (query.error) onDenied(query.error)
    else selected.current?.scrollIntoView({ block: "center" })
  }, [text, query.error, onDenied])
  return <Dialog title={source.name} close={close} className="iq-source">
    {query.error ? <p className="iq-error" role="alert">{errorText(query.error)}</p> :
      text === undefined ? <Busy>正在核对原件</Busy> : <>
        <div className="iq-lines" tabIndex={0} role="region" aria-label="材料原行" key={page}>
          {lines.slice(page * 80, page * 80 + 80).map((value, index) => {
            const n = page * 80 + index + 1
            return <div key={n} data-selected={n === line} ref={n === line ? selected : undefined}>
              <span>{n}</span><code>{value}</code></div>
          })}
        </div>
        {lines.length > 80 && <div className="iq-actions">
          <button className="link" disabled={!page} onClick={() => setPage(page - 1)}>上一页</button>
          第 {page + 1} / {Math.ceil(lines.length / 80)} 页
          <button className="link" disabled={(page + 1) * 80 >= lines.length} onClick={() => setPage(page + 1)}>下一页</button>
        </div>}
        {stored && <div className="iq-id"><p>版本 {source.rev}</p><p>SHA-256 {source.sha256}</p></div>}
      </>}
  </Dialog>
}
