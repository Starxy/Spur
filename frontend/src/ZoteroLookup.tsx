import { useState } from "react"
import { Search } from "lucide-react"
import { api, useAction, type Material } from "./api"
import { Busy, Dialog, ErrorNote } from "./shared"

type Item = { key: string; version: number; title: string; date: string; author: string; doi: string; type: string }
type Results = { library: string; items: Item[]; next_start: number | null }
const labels = { citation: "题录", fulltext: "同步全文", annotations: "文字批注" }
type Part = keyof typeof labels
type FilePreview = { part: Part; summary: string; sha256: string; name: string; excerpt: string }
const version = ({ key, version }: Item) => ({ key, version })

export function ZoteroLookup({ close, added, switchTo }: {
  close: () => void
  added: (name: string) => void
  switchTo: (source: "Europe PMC" | "Crossref") => void
}) {
  const [query, type] = useState("")
  const [results, show] = useState<Results>()
  const [paper, select] = useState<Item>()
  const [files, list] = useState<Item[]>()
  const [attachment, choose] = useState<Item>()
  const [parts, pick] = useState<Part[]>(["citation"])
  const [preview, display] = useState<FilePreview[]>()
  const action = useAction()
  const busy = action.busy
  const reset = () => {
    select(undefined); list(undefined); choose(undefined); pick(["citation"])
    display(undefined); action.setError("")
  }
  function search(start = 0) {
    if (!query.trim() || busy) return
    reset()
    void action.run(() => api<Results>("/zotero/search", "POST", { query: query.trim(), start }),
      hits => show(start && results ? { ...hits, items: [...results.items, ...hits.items] } : hits))
  }
  function inspect(item: Item) {
    if (!results || busy) return
    reset()
    select(item)
    void action.run(() => api<Item[]>("/zotero/attachments", "POST",
      { library: results.library, paper: version(item) }), list)
  }
  const selection = results && paper && {
    library: results.library, paper: version(paper), attachment: attachment && version(attachment), parts,
  }
  function store() {
    if (!selection || busy || !parts.length) return
    if (!preview) {
      void action.run(() => api<FilePreview[]>("/zotero/preview", "POST", selection), display)
      return
    }
    const checksums = Object.fromEntries(preview.map(p => [p.part, p.sha256]))
    void action.run(async () => {
      try {
        return await api<Material[]>("/zotero/import", "POST", { ...selection, checksums })
      } catch (error) {
        display(undefined)
        throw error
      }
    }, saved => { close(); added(saved.map(m => m.name).join("\n")) })
  }
  return (
    <Dialog title="从 Zotero 选择材料" className="discovery" close={close} busy={busy}>
      <div className="dialog-body">
        <form className="lookup-fields" onSubmit={e => { e.preventDefault(); search() }}>
          <label>题录库
            <select value="Zotero" disabled={busy} onChange={e => switchTo(e.target.value as "Europe PMC" | "Crossref")}>
              <option>Europe PMC</option><option>Crossref</option><option>Zotero</option>
            </select>
          </label>
          <label className="grow">标题、作者或年份
            <input data-focus type="search" maxLength={200} value={query} disabled={busy}
              onChange={e => { reset(); show(undefined); type(e.target.value) }} />
          </label>
          <button className="primary" disabled={busy || !query.trim()}><Search size={16} />检索</button>
        </form>
        <p className="hint">检索词会发往 Zotero。只读已同步的资料，存入本机后另行授权。</p>
        {results && !paper && <>
          {!results.items.length && <p role="status">未找到匹配的论文。</p>}
          {results.items.map(item => (
            <button key={item.key} className="lookup-item" type="button" disabled={busy} onClick={() => inspect(item)}>
              <span className="grow">
                <strong>{item.title}</strong>
                <span>{[item.author, item.date, item.doi].filter(Boolean).join(" · ")}</span>
                <span>{item.key} · v{item.version}</span>
              </span>
            </button>
          ))}
          {results.next_start != null && <button className="link" disabled={busy}
            onClick={() => search(results.next_start!)}>更多论文</button>}
        </>}
        {paper && <>
          <div className="lookup-summary">
            <strong>{paper.title} · {paper.key} v{paper.version}</strong>
            <button type="button" className="link" disabled={busy} onClick={reset}>重选论文</button>
          </div>
          {files?.length === 0 && <p className="hint">没有已同步的附件，可以只保存题录。</p>}
          {!!files?.length && <label>附件版本
            <select value={attachment?.key || ""} disabled={busy} onChange={e => {
              choose(files.find(item => item.key === e.target.value))
              pick(["citation"]); display(undefined); action.setError("")
            }}>
              <option value="">仅题录</option>
              {files.map(f => <option key={f.key} value={f.key}>{f.title} · {f.type} · {f.key} v{f.version} · {f.date}</option>)}
            </select>
          </label>}
          <div className="line">
            {(Object.keys(labels) as Part[]).map(part => (
              <label className="line" key={part}>
                <input type="checkbox" checked={parts.includes(part)} disabled={busy || (part !== "citation" && !attachment)}
                  onChange={e => {
                    pick(e.target.checked ? [...parts, part] : parts.filter(k => k !== part))
                    display(undefined); action.setError("")
                  }} />{labels[part]}
              </label>
            ))}
          </div>
          {attachment && <p className="hint">全文来自检索索引，可能缺页。批注含个人评论，各自单独保存。</p>}
          {preview?.map(p => (
            <details key={p.part} className="numeric-check">
              <summary>{labels[p.part]} · {p.summary} · {p.sha256.slice(0, 10)}</summary>
              <p className="pre">{p.name}</p><p className="pre">{p.excerpt}</p>
            </details>
          ))}
        </>}
        {busy && <Busy>正在核对 Zotero…</Busy>}
        <ErrorNote message={action.error} />
      </div>
      <div className="actions">
        <button className="secondary" onClick={close} disabled={busy}>取消</button>
        <button className="primary" onClick={store} disabled={busy || !selection || !parts.length}>
          {preview ? "存入材料库" : "预览所选内容"}
        </button>
      </div>
    </Dialog>
  )
}
