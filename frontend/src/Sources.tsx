import { useEffect, useMemo, useRef, useState } from "react"
import { useQuery } from "@tanstack/react-query"
import { ChevronLeft, ChevronRight, Download, FileCode2, Files, LocateFixed } from "lucide-react"
import { errorText, Busy, compact, CopyButton, saveFile } from "./shared"
import { physicalLines, labels, slots, type Api } from "./api.mts"
import type { Slot } from "../task-reader.mts"

export type Selection = { slot: Slot; line?: number; end?: number }

export function SlotTabs({ slot, select }: { slot: Slot; select: (target: Selection) => void }) {
  return <div className="tabs" role="group" aria-label="材料类型">
    {slots.map(key => <button key={key} type="button" aria-pressed={key === slot}
      onClick={() => select({ slot: key })}>{labels[key]}</button>)}
  </div>
}

const pageSize = 60

export function Lines({ lines, target }: { lines: string[]; target: Selection }) {
  const [start, setStart] = useState(0)
  const [line, setLine] = useState(target.line)
  const [jump, setJump] = useState("")
  const scroll = useRef<HTMLDivElement>(null)
  useEffect(() => {
    setStart(Math.floor(((target.line ?? 1) - 1) / pageSize) * pageSize)
    setLine(target.line)
    setJump("")
  }, [target])
  useEffect(() => {
    const view = scroll.current
    if (!view) return
    const row = view.querySelector<HTMLElement>(".highlight")
    view.scrollTop = row ? row.offsetTop - view.clientHeight / 3 : 0
  }, [target, start, line, lines])
  const last = Math.min(start + pageSize, lines.length)
  return <>
    <div className="lines" ref={scroll} tabIndex={0} aria-label="原文内容">
      {lines.slice(start, last).map((value, index) => {
        const number = start + index + 1
        const chosen = line !== undefined && number >= line && number <= (line === target.line ? target.end ?? line : line)
        return <div key={number} className={"line" + (chosen ? " highlight" : "")} data-line={number}>
          <span>{number}</span><code>{value || "\u00a0"}</code>
        </div>
      })}
    </div>
    <div className="line-footer">
      <span>{lines.length > pageSize ? start + 1 + "–" + last + " / " : "共 "}{lines.length} 行</span>
      {lines.length > pageSize && <>
        <button type="button" className="icon" aria-label="上一页" disabled={!start}
          onClick={() => { setLine(undefined); setStart(start - pageSize) }}><ChevronLeft size={17} /></button>
        <button type="button" className="icon" aria-label="下一页" disabled={last === lines.length}
          onClick={() => { setLine(undefined); setStart(last) }}><ChevronRight size={17} /></button>
      </>}
      <form onSubmit={event => {
        event.preventDefault()
        const n = Number(jump)
        setStart(Math.floor((n - 1) / pageSize) * pageSize)
        setLine(n)
      }}>
        <input type="number" min="1" max={lines.length} step="1" value={jump} required
          onChange={event => setJump(event.target.value)} placeholder="行号" aria-label="定位行号" />
        <button className="icon" aria-label="跳转到该行" title="跳转到该行"><LocateFixed size={16} /></button>
      </form>
    </div>
  </>
}

export function useOriginal(api: Api, rev: string) {
  return useQuery({
    queryKey: ["original", rev],
    queryFn: async ({ signal }) => physicalLines(await api.original(rev, signal)),
    refetchOnMount: "always",
  })
}

export function Original({ api, inputs, target, select, onDenied }: {
  api: Api; inputs: Record<Slot, string>; target: Selection; select: (t: Selection) => void
  onDenied: (error: unknown) => void
}) {
  const { slot } = target
  const rev = inputs[slot]
  const query = useOriginal(api, rev)
  const [failed, setFailed] = useState(false)
  const [saving, setSaving] = useState(false)
  const live = useRef<AbortController | null>(null)
  useEffect(() => {
    setFailed(false)
    setSaving(false)
    return () => live.current?.abort()
  }, [rev])
  useEffect(() => { if (query.error) onDenied(query.error) }, [onDenied, query.error])

  async function download() {
    const controller = new AbortController()
    live.current = controller
    setSaving(true)
    setFailed(false)
    try {
      const bytes = await api.original(rev, controller.signal)
      if (controller.signal.aborted) return
      saveFile(slot + "-" + rev + (slot === "log" ? ".txt" : ".csv"),
        new Blob([bytes], { type: "application/octet-stream" }))
    } catch (err) {
      if (!controller.signal.aborted) { onDenied(err); setFailed(true) }
    } finally { if (!controller.signal.aborted) setSaving(false) }
  }

  return <section className="sources" id="original" aria-labelledby="source-title">
    <div className="source-heading"><h2 id="source-title"><Files size={18} />原件核对</h2>
      <button className="quiet" onClick={download} disabled={saving || !query.data}>
        <Download size={15} />下载原件</button></div>
    <SlotTabs slot={slot} select={select} />
    <div className="version"><FileCode2 size={15} />版本 <span title={rev}>{compact(rev)}</span>
      <CopyButton name="版本号" value={rev} /></div>
    {failed && <p className="error" role="alert">下载失败，请刷新并核对权限。</p>}
    {query.isError ? <p className="error" role="alert">{errorText(query.error)}</p>
      : query.isPending ? <Busy>正在读取原件</Busy>
      : <Lines lines={query.data} target={target} />}
  </section>
}

export function FilePreview({ file, slot }: { file: File; slot: Slot }) {
  const target = useMemo(() => ({ slot }), [slot, file])
  const [lines, setLines] = useState<string[] | null>(null)
  const [error, setError] = useState(false)
  useEffect(() => {
    let valid = true
    setLines(null)
    setError(false)
    file.arrayBuffer().then(physicalLines).then(value => {
      if (valid) setLines(value)
    }).catch(() => { if (valid) setError(true) })
    return () => { valid = false }
  }, [file])
  return <>
    <div className="version"><FileCode2 size={15} /><span>{file.name}</span></div>
    {error ? <p className="error" role="alert">无法读取，请选择 UTF-8 文本。</p>
      : lines ? <Lines lines={lines} target={target} /> : <Busy>正在读取</Busy>}
  </>
}
