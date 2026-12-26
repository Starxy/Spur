import { useEffect, useRef, useState, type FormEvent } from "react"
import {
  ArrowRight, BookOpen, Check, ChevronDown, CircleCheckBig, FileSpreadsheet, FileText,
  Files, FileWarning, ListChecks, Table2, TriangleAlert, Upload, X,
} from "lucide-react"
import { labels, prepare, slots, type Api, type Materials } from "./api.mts"
import { Busy, Dialog, errorText } from "./shared"
import { FilePreview, SlotTabs, type Selection } from "./Sources"
import type { Slot } from "../task-reader.mts"
import expected from "../../docs/examples/r17/inputs/E1.csv?raw"
import missing from "../../docs/examples/r17/inputs/P1.csv?raw"
import complete from "../../docs/examples/r17/inputs/P2.csv?raw"
import repeated from "../../docs/examples/r17/inputs/P3.csv?raw"
import log1 from "../../docs/examples/r17/inputs/L1.txt?raw"
import log2 from "../../docs/examples/r17/inputs/L2.txt?raw"

const samples = [
  { name: "缺少一项", description: "缺 D04，可授权查阅日志", icon: FileWarning, contents: missing },
  { name: "完整导出", description: "4 项齐全，程序直接出报告", icon: CircleCheckBig, contents: complete },
  { name: "重复与额外项", description: "共 4 行，实际覆盖 2 项", icon: TriangleAlert, contents: repeated },
]
const spec = {
  expected: { icon: ListChecks, hint: "CSV · 表头为 id", ext: ".csv", example: expected },
  predictions: { icon: Table2, hint: "CSV · 表头为 id,score", ext: ".csv", example: missing },
  log: { icon: FileText, hint: "TXT 或 LOG · 按行记录", ext: ".txt,.log", example: log1 },
}
const prompt = "方法 B 的预测结果齐了吗？有缺项先查哪里？"
function readPending(pendingKey: string) {
  try { return sessionStorage.getItem(pendingKey) || undefined }
  catch { return undefined }
}

function remember(pendingKey: string, key?: string) {
  try {
    if (key) sessionStorage.setItem(pendingKey, key)
    else sessionStorage.removeItem(pendingKey)
  } catch { /* In a restricted tab the in-memory key still supports a manual retry. */ }
}

function Material({ slot, file, active, change, select, locked }: {
  slot: Slot; file?: File; active: boolean; change: (file?: File) => void; select: () => void; locked: boolean
}) {
  const input = useRef<HTMLInputElement>(null)
  const [drag, setDrag] = useState(false)
  const { icon: Icon, hint, ext } = spec[slot]
  return <div className={"material " + slot + (active ? " selected" : "") + (drag ? " dragging" : "")}
    onDragOver={e => { e.preventDefault(); if (!locked) setDrag(true) }}
    onDragLeave={() => setDrag(false)}
    onDrop={e => {
      e.preventDefault()
      setDrag(false)
      if (!locked && e.dataTransfer.files[0]) change(e.dataTransfer.files[0])
    }}>
    <button type="button" className="material-info" onClick={select} aria-label={"预览" + labels[slot]}>
      <span className="file-icon"><Icon size={20} /></span>
      <span><strong>{labels[slot]}</strong><small title={file?.name}>{file?.name ?? hint}</small></span>
    </button>
    <input hidden ref={input} type="file" accept={ext} aria-label={"选择" + labels[slot]}
      onChange={event => {
        const value = event.target.files?.[0]
        if (value) change(value)
        event.target.value = ""
      }} />
    {file ? <>
      <Check className="file-ok" size={17} />
      <button type="button" className="icon" disabled={locked}
        aria-label={"移除" + labels[slot]} onClick={() => change()}><X size={17} /></button>
    </> : <button type="button" className="pick" disabled={locked}
      onClick={() => input.current?.click()}><Upload size={14} />选文件</button>}
  </div>
}

export function NewTask({ api, onSubmitted, setBusy }: {
  api: Api; onSubmitted: (id: string) => void; setBusy: (busy: boolean) => void
}) {
  const [question, setQuestion] = useState(prompt)
  const [files, setFiles] = useState<Partial<Materials>>({})
  const [{ slot }, select] = useState<Selection>({ slot: "expected" })
  const [show, setShow] = useState(false)
  const [error, setError] = useState("")
  const [step, setStep] = useState("")
  const pendingKey = "spur." + api.study + ".unconfirmed"
  const [unknown, setUnknown] = useState(() => readPending(pendingKey))
  const [locked, setLocked] = useState(false)
  const inFlight = useRef<AbortController | null>(null)
  useEffect(() => () => { inFlight.current?.abort(); setBusy(false) }, [setBusy])

  function load(index: number) {
    setFiles({
      expected: new File([expected], "E1.csv"),
      predictions: new File([samples[index].contents], "P" + (index + 1) + ".csv"),
      log: new File([index === 1 ? log2 : log1], index === 1 ? "L2.txt" : "L1.txt"),
    })
    select({ slot: "predictions" })
    setError("")
    setShow(false)
  }

  function change(key: Slot, file?: File) {
    if (file && (!file.size || file.size > 1048576)) {
      setError(labels[key] + "不能为空，且不能超过 1 MiB。")
      return
    }
    setFiles({ ...files, [key]: file })
    setError("")
    select({ slot: key })
  }

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (inFlight.current) return
    if (!question.trim() || [...question].length > 2000) return setError("请输入 1 至 2000 字的问题。")
    if (slots.some(name => !files[name])) return setError("请先选齐三份材料。")
    const plan = prepare(question, files as Materials, unknown)
    const controller = new AbortController()
    inFlight.current = controller
    setBusy(true)
    setError("")
    try {
      for (const key of slots) {
        const text = new TextDecoder("utf-8", { fatal: true }).decode(await plan.files[key].arrayBuffer())
        if (text.includes("\0")) throw new Error()
      }
    } catch {
      setError("材料须为 UTF-8 文本，且不能包含空字符。")
      inFlight.current = null
      setBusy(false)
      return
    }
    if (controller.signal.aborted) return
    remember(pendingKey, plan.key)
    try {
      const taskId = await api.submit(plan, setStep, controller.signal)
      if (controller.signal.aborted) return
      remember(pendingKey)
      onSubmitted(taskId)
    } catch (err) {
      if (controller.signal.aborted) return
      setLocked(true)
      setUnknown(plan.key)
      setError(errorText(err))
    } finally {
      inFlight.current = null
      if (!controller.signal.aborted) { setStep(""); setBusy(false) }
    }
  }

  const file = files[slot]
  const count = slots.filter(name => files[name]).length
  return <>
    <header className="page-title">
      <div><h1>新建核查</h1><p>对照预期清单与预测导出，找出缺项、重复和额外记录。</p></div>
      <button className="secondary sample-button" disabled={!!step || locked} onClick={() => setShow(true)}>
        <BookOpen size={16} />载入样例<ChevronDown size={15} /></button>
    </header>
    <div className="split">
      <form className="input-form" onSubmit={submit}>
        <label className="field">核查问题
          <textarea rows={3} value={question} disabled={!!step || locked}
            placeholder="你想核实什么？" onChange={event => setQuestion(event.target.value)} />
        </label>
        <div className="materials-title"><h2>核查材料</h2><span>{count} / 3</span></div>
        <div className="materials">
          {slots.map(key => <Material key={key} slot={key} file={files[key]} active={key === slot}
            change={file => change(key, file)} select={() => select({ slot: key })} locked={!!step || locked} />)}
        </div>
        <p className="note">可拖放文件。请仅使用合成数据，UTF-8 编码，每份不超过 1 MiB。</p>
        {error && <p role="alert" className="error">{error}</p>}
        {unknown && <div className="warning">上次提交尚未确认。可在最近任务中查找，或用原问题和相同文件重试。
          <button type="button" disabled={!!step} className="link" onClick={() => {
            remember(pendingKey); setUnknown(undefined); setLocked(false); setError("")
          }}>改为新请求</button></div>}
        <div className="submit">
          <button disabled={!!step} className="primary">
            {step ? <Busy>{step}</Busy> : <>{unknown ? "用原请求重试" : "提交核查"}<ArrowRight size={17} /></>}
          </button>
          <span>此步只运行程序，不调用模型</span>
        </div>
      </form>
      <section className="sources preview" aria-label="材料预览">
        <div className="source-heading"><h2><Files size={18} />材料预览</h2>
          <span className="caption">{file ? "本机文件" : "格式示例"}</span></div>
        <SlotTabs slot={slot} select={select} />
        {file ? <FilePreview key={slot} file={file} slot={slot} /> :
          <div className="example">
            <div className="example-heading"><FileSpreadsheet size={17} />{labels[slot]}示例</div>
            <div className="example-sheet">
              {spec[slot].example.trimEnd().split("\n").map((line, index) =>
                <div key={index}><span>{index + 1}</span><code>{line}</code></div>)}
            </div>
            <p>{slot === "expected" ? "每行一个 ID，按原字符匹配，不能留空或重复。"
              : slot === "predictions" ? "首列是 ID。只核对是否齐全，不评估分数。"
              : "保留原始换行，诊断会引用具体的日志行。"}</p>
          </div>}
      </section>
    </div>
    {show && <Dialog title="载入合成样例" close={() => setShow(false)}>
      <p className="dialog-note">选择一组 R17 材料替换当前选择，确认提交后才会登记。</p>
      <div className="samples">{samples.map(({ name, description, icon: Icon }, index) =>
        <button key={name} onClick={() => load(index)}>
          <Icon size={21} /><span><strong>{name}</strong><small>{description}</small></span>
          <ChevronDown size={16} /></button>)}</div>
    </Dialog>}
  </>
}
