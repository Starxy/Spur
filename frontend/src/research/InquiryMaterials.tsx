import { useEffect, useLayoutEffect, useRef, useState } from "react"
import { useQuery } from "@tanstack/react-query"
import { ArrowRight, FileText, Files, FileUp, Replace, TextCursorInput, Trash2 } from "lucide-react"
import { Busy, Dialog, errorText } from "../shared"
import { Avatar } from "./Avatar"
import { agentFor, type Study } from "./model.mts"
import {
  asMaterial, linesOf, materialList, validateMaterial, type Desk, type Inquiry, type Material, type Original, type Selection,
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
  preview: (target: Selection) => void; start: (files: ReturnType<typeof materialList>) => void
}

export function Intake({ study, previous, busy, problem, cancel, preview, start }: Props) {
  const [items, setItems] = useState<(Original | Material)[]>(previous?.sources ?? [])
  const [reading, setReading] = useState(false)
  const [paste, setPaste] = useState(false)
  const [issue, setIssue] = useState("")
  const leader = agentFor(study, "lead")!
  const disabled = busy || reading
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
      <h2><Files size={18}/>{previous ? "调整本轮材料" : "提供研究材料"}</h2>
      {previous && <p>可以沿用、替换或补充材料。团队会用新的组合重新研究，原记录保留。</p>}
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
      <div className="iq-permission">
        <p>开始后，团队可读取所选材料。研究问题、成员职责、查到的内容和意见只发给本机模型，最多请求 9 次。</p>
        <small>仅使用合成材料。{study.model}</small>
      </div>
      {(issue || problem) && <p className="iq-error" role="alert">{issue || problem}</p>}
      <div className="iq-actions">
        <button className="primary" disabled={disabled || !items.length}
          onClick={() => { setIssue(""); start(materialList(items)) }}>
          {reading ? "正在读取" : busy ? "正在提交" : "开始研究"}<ArrowRight size={16}/></button>
        {cancel && <button className="rs-plain" disabled={busy} onClick={cancel}>取消</button>}
      </div>
    </section>
    <aside className="iq-aside">
      <div className="iq-who"><Avatar color={leader.avatar} size={36}/><span>{leader.name}<small>{leader.role}</small></span></div>
      <p>{leader.name}会把问题拆开，选一位成员先查。拿到结果后，再决定继续查、给出判断，还是请你补充材料。</p>
      <h2>能查什么？</h2>
      <p>读原文、查找字词、统计出现次数、分组汇总数值、计算占比，或逐行比较两列数据。</p>
      <p className="iq-small">表格首行写列名，一条记录占一行。请在列名或研究问题中写清单位。</p>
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
