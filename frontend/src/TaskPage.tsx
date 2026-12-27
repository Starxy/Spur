import { useCallback, useEffect, useMemo, useState, useSyncExternalStore } from "react"
import { useQueryClient } from "@tanstack/react-query"
import { AlertCircle, ArrowUpRight, ChevronRight, FileSearch, MessagesSquare, RotateCw } from "lucide-react"
import { createTaskReader, type View } from "../task-reader.mts"
import { labels, projectId, HttpError, type Api } from "./api.mts"
import { Busy, Dialog, errorText, saveFile, states } from "./shared"
import { reportText } from "./report-text.mts"
import { Original, useOriginal, type Selection } from "./Sources"
import { CoverageSection, Delivery, RoleJudgment } from "./Report"

const waiting: Record<string, string> = {
  authorization: "当前权限不足，请联系授权人恢复材料的读取与分析权限。",
  artifact_integrity: "原件校验失败，请联系材料负责人恢复登记时的原件。",
  diagnosis_executor: "没有可用的本机模型。请检查 Ollama 和指定模型后，沿用原行范围重试。",
  diagnosis_inputs: "材料与核查依据不符，请核实登记版本。",
  diagnosis_authorization: "数据角色尚无有效授权，请核实当前权限。",
  diagnosis_fragment: "获准的片段没有可用原文，请检查空行和超长行，另行提交材料。",
  diagnosis_context: "必要输入超出诊断容量，请缩小核查范围后另行提交。",
  invalid_log_line_ending: "日志换行不受支持，请使用 LF 或 CRLF 后另行提交。",
  diagnosis_invalid: "模型返回的内容未通过校验。请先核对原始材料，不会自动重发。",
  diagnosis_rejected: "本机模型未受理该请求。请核对执行端记录，不会自动重发。",
  diagnosis_withheld: "权限或输入已改变，本次诊断已隔离。请核实原授权和材料。",
}
const invalid: Record<string, string> = {
  invalid_header: "表头格式不符", empty_expected: "预期清单没有数据", invalid_row: "行格式错误",
  invalid_id: "ID 为空或含无效字符", duplicate_id: "预期 ID 重复",
}
const rejected: Record<string, string> = {
  invalid_citation: "引文与日志原文不符", authorization: "授权已变更或到期", inputs_changed: "登记材料已改变",
  coverage_mismatch: "复算结果与原记录不符", candidate_mismatch: "候选内容已改变",
  packet_mismatch: "诊断片段与派发记录不符", invalid_receipt: "执行回执不符合要求",
  missing_evidence: "诊断遗漏明确记录", finding_ids: "诊断的缺项集合不符",
}

function Approval({ api, task, close, confirm, onDenied }: {
  api: Api; task: View; close: () => void; confirm: (start: number, end: number) => void
  onDenied: (err: unknown) => void
}) {
  const { data, error } = useOriginal(api, task.inputs.log)
  const [first, setFirst] = useState("1")
  const [last, setLast] = useState<string>()
  const end = last ?? String(Math.min(data?.length ?? 1, 32))
  const a = Number(first), b = Number(end)
  const valid = data && Number.isInteger(a) && Number.isInteger(b) && a > 0 && b >= a
    && b <= data.length && b - a < 32
  const lines = valid ? data.slice(a - 1, b) : []
  useEffect(() => { if (error) onDenied(error) }, [error, onDenied])
  return <Dialog title="确认本机诊断范围" close={close} className="approval">
    <p>数据角色将获得覆盖统计、版本号、前 32 个缺项和下方选中的日志行。只向本机 Ollama 的
      <code> qwen3.5:9b-q4_K_M </code>发送一次请求，不提交计算作业。</p>
    {error ? <p className="error">{errorText(error)}</p> : !data ? <Busy>正在读取日志</Busy> : <>
      <div className="range">
        <label>起始行<input type="number" min={1} max={data.length} value={first}
          onChange={e => setFirst(e.target.value)} /></label>
        <label>结束行<input type="number" min={1} max={data.length} value={end}
          onChange={e => setLast(e.target.value)} /></label>
        <small>共 {data.length} 行，最多选 32 行</small>
      </div>
      {!valid ? <p className="error">请指定连续的有效行号。</p> :
        <div className="approval-lines">{lines.map((line, i) => <div className="line" key={a + i}>
          <span>{a + i}</span><code>{[...line].length > 512 ? "超长，已省略" : line || " "}</code>
        </div>)}</div>}
      <p className="note">超过 512 字的整行或超出容量的尾行会被省略。授权有效期为一小时，确认后不能扩大范围。</p>
      <div className="actions"><button className="secondary" onClick={close}>取消</button>
        <button className="primary" disabled={!valid || !lines.some(line => line.trim() && [...line].length <= 512)}
          onClick={() => confirm(a, b)}>授权并诊断一次</button></div>
    </>}
  </Dialog>
}

function Status({ task, select, approve, requesting }: {
  task: View; select: (pos: Selection) => void; approve: () => void; requesting: boolean
}) {
  const reason = task.waitingFor[0]
  if (task.report) return null
  const error = task.inputError
  if (error) return <section className="notice warn">
    <h2>材料需要更正</h2>
    <p>{invalid[error.code] ?? "输入有误"}{error.firstLine && "，首次出现在第 " + error.firstLine + " 行"}。请更换材料后新建核查。</p>
    <button className="link" onClick={() => select({ slot: error.slot, line: error.line })}>
      {labels[error.slot]}第 {error.line} 行<ArrowUpRight size={14} /></button>
  </section>
  if (task.state === "Reconcile") return <section className="notice warn">
    <h2>诊断回执待核实</h2>
    <p>{task.trace?.status === "in_flight" ? "请求已发出，等待本机模型返回。若长时间没有回执，请核对原操作。" :
      "尚不能确认原调用结果，请核对本机执行记录。"}刷新只读取当前状态，不会再次发送。</p>
    {task.trace && <p className="note">操作号 {task.trace.operationId}</p>}
  </section>
  if (task.acceptanceFailure) return <section className="notice warn">
    <h2>验收已退回</h2>
    <p>{rejected[task.acceptanceFailure] ?? "候选未通过证据核对"}。请核实原件、授权与执行记录，尚未签发正式报告。</p>
  </section>
  if (requesting && reason === "diagnosis") return <Busy>正在核对授权与本机模型</Busy>
  if (["diagnosis", "diagnosis_executor", "diagnosis_authorization"].includes(reason)) {
    return <section className="notice">
      <h2><FileSearch size={19} />查阅日志</h2>
      <p>{waiting[reason] ?? "可选择日志行交给数据角色，核对本次运行是否有相应记录。"}</p>
      <button className="primary" onClick={approve}>选择日志范围<ChevronRight size={16} /></button>
    </section>
  }
  if (waiting[reason]) return <section className="notice warn"><h2>等待处理</h2><p>{waiting[reason]}</p></section>
  const label = task.state === "Ready" ? "已受理，等待工作进程领取" : task.state === "Active" ?
    "正在核对预期清单和结果导出" : "正在复算原件并验收报告"
  return <section className="notice"><Busy>{label}</Busy>
    <p>可凭任务号稍后重开。如状态长时间不变，请确认核查工作进程仍在运行。</p></section>
}

function TaskContent({ api, task, requested, approve, save, onDenied, discussURL }: {
  api: Api; task: View; requested: boolean; approve: (a: number, b: number) => void
  onDenied: (error: unknown) => void; save: () => Promise<void>; discussURL?: string
}) {
  const judgment = task.report?.judgment
  const cite = judgment?.diagnosis.findings.find(item => item.citation)?.citation
  const [selection, setSelection] = useState<Selection>(() => {
    if (cite) return { slot: "log", line: cite.line }
    if (task.inputError) return { slot: task.inputError.slot, line: task.inputError.line }
    if (task.coverage?.missing.length) return { slot: "log" }
    return { slot: "predictions" }
  })
  const [confirm, setConfirm] = useState(false)
  function focus(pos: Selection) {
    setSelection(pos)
    document.getElementById("original")?.scrollIntoView({ block: "nearest" })
  }
  return <>
    <header className="page-title task-title"><h1>{task.question}</h1>
      <span className="badge" data-state={task.state}><i data-state={task.state} />{states[task.state]}</span>
    </header>
    <div className="split">
      <div className="result">
        {task.coverage && <CoverageSection coverage={task.coverage} focus={focus} />}
        <Status task={task} select={focus} approve={() => setConfirm(true)} requesting={requested} />
        {judgment && <RoleJudgment judgment={judgment} focus={focus} />}
        {task.report && <Delivery report={task.report} save={save} />}
        {task.report && discussURL && <a className="discuss-link" href={discussURL}>
          <MessagesSquare size={16}/>与团队讨论
        </a>}
      </div>
      <Original api={api} inputs={task.inputs} target={selection} select={setSelection} onDenied={onDenied} />
    </div>
    {confirm && <Approval api={api} task={task} close={() => setConfirm(false)} onDenied={onDenied}
      confirm={(a, b) => { setConfirm(false); approve(a, b) }} />}
  </>
}

export function TaskPage({ taskId, api, bearer, refresh, discussURL, onAccess }: {
  taskId: string; api: Api; bearer: string; refresh: () => void; discussURL?: string
  onAccess?: (taskId: string, visible: boolean) => void
}) {
  const reader = useMemo(() => createTaskReader(api.read), [api])
  const scope = useMemo(() => ({ taskId, projectId, bearer }), [taskId, bearer])
  const current = useSyncExternalStore(reader.subscribe, reader.getSnapshot)
  const task = current.status === "loaded" ? current.task : null
  const queries = useQueryClient()
  const [requesting, setRequesting] = useState(false)
  const [start, setStart] = useState(Date.now)
  const [problem, setProblem] = useState("")
  const [denied, setDenied] = useState(false)
  const signal = useMemo(() => new AbortController(), [])
  useEffect(() => {
    void reader.load(scope)
    return () => { signal.abort(); reader.clear() }
  }, [reader, scope, signal])
  const onDenied = useCallback((err: unknown) => {
    if (err instanceof HttpError && [401, 403, 404].includes(err.status)) {
      reader.clear()
      setDenied(true)
    }
  }, [reader])
  const forbidden = denied || current.status === "denied"
  useEffect(() => {
    if (forbidden) {
      queries.removeQueries({ queryKey: ["original"] })
      void queries.resetQueries({ queryKey: ["recent"] })
      onAccess?.(taskId, false)
      void queries.invalidateQueries({ queryKey: ["research", api.study] })
    } else if (task) {
      onAccess?.(taskId, task.reportAvailable)
      void queries.invalidateQueries({ queryKey: ["recent"] })
    }
  }, [forbidden, task?.state, taskId, api.study, onAccess, queries])
  useEffect(() => {
    if (!task || Date.now() - start > 135000) return
    const poll = ["Ready", "Active", "Review"].includes(task.state)
      || task.waitingFor[0] === "acceptance" || (requesting && task.waitingFor[0] === "diagnosis")
      || (task.state === "Reconcile" && task.trace?.status === "in_flight")
    if (!poll) return
    const timer = setTimeout(() => reader.refresh(scope), task.state === "Reconcile" ? 2500 : 1050)
    return () => clearTimeout(timer)
  }, [task, reader, scope, start, requesting])

  async function save() {
    // Re-read authorized data on the user's click. Never export an old screen snapshot.
    const result = await reader.refresh(scope)
    if (signal.signal.aborted || result?.status !== "loaded") return
    const { report } = result.task
    if (!report || report.reportId !== task?.report?.reportId) {
      setProblem("报告已变化，请核对后再保存。")
      return
    }
    saveFile("Spur-" + api.study + "-" + report.reportId + ".txt",
      new Blob(["\ufeff", reportText(result.task, api.study)], { type: "text/plain;charset=utf-8" }))
  }

  async function approve(a: number, b: number) {
    if (!task) return
    setRequesting(true)
    setStart(Date.now())
    setProblem("")
    try {
      await api.diagnose(task, a, b, signal.signal)
    } catch (error) {
      if (signal.signal.aborted) return
      onDenied(error)
      if (reader.getSnapshot().status === "idle") return
      setRequesting(false)
      setProblem(error instanceof HttpError && error.status === 409
        ? "状态或授权范围已变更，请核对当前任务和原授权行号。" : errorText(error))
    }
    if (!signal.signal.aborted) void reader.refresh(scope)
  }
  if (forbidden || current.status === "error") {
    return <div className="notice warn"><h2><AlertCircle size={18} />无法读取任务</h2>
      <p>{current.status === "error" ? "请检查任务号与本机服务。" : current.status === "denied" && current.httpStatus === 401
        ? "本机身份已失效，请重新加载页面。" : "任务不存在或当前身份已无权查看。请核对任务号与原件权限。"}</p>
      {current.status === "denied" && current.httpStatus === 401
        ? <button className="secondary" onClick={() => location.reload()}><RotateCw size={15} />重新连接</button>
        : <button className="secondary" onClick={refresh}><RotateCw size={15} />重新读取</button>}</div>
  }
  if (!task) return <div className="fetching"><Busy>正在读取任务</Busy></div>
  return <>
    {problem && <p className="error" role="alert">{problem}</p>}
    <TaskContent key={task.revision} api={api} task={task} requested={requesting}
      approve={approve} save={save} onDenied={onDenied} discussURL={discussURL}/>
  </>
}
