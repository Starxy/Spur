import { useState } from "react"
import { BookOpen, Search } from "lucide-react"
import { api, showTime, upload, useAction } from "./api"
import { Busy, Dialog, ErrorNote } from "./shared"
import { ZoteroLookup } from "./ZoteroLookup"
import "./discovery.css"

type Source = "Europe PMC" | "Crossref"
type Record = {
  title: string
  id: string
  source_type: string
  source_rank: number
  DOI?: string
  "container-title"?: string
  author?: { literal: string }[]
  issued?: { "date-parts": number[][] }
}
type Preview = {
  search: { source: Source; query: string; total: number; returned: number; retrieved_at: string; limit: number }
  items: Record[]
}

function Lookup({ close, added }: { close: () => void; added: (name: string) => void }) {
  const [source, choose] = useState<Source | "Zotero">("Europe PMC")
  const [query, type] = useState("")
  const [preview, show] = useState<Preview>()
  const [picked, pick] = useState<number[]>([])
  const [loading, wait] = useState(false)
  const [error, fail] = useState("")
  const save = useAction()
  const busy = loading || save.busy
  const clear = () => { show(undefined); pick([]); fail(""); save.setError("") }
  async function search() {
    if (busy || query.trim().length < 2) return
    clear()
    wait(true)
    try {
      show(await api<Preview>("/discovery", "POST", { source, query: query.trim() }))
    } catch (e) {
      fail(e instanceof Error ? e.message : "题录检索未完成，请重试。")
    } finally {
      wait(false)
    }
  }
  function store() {
    if (!preview || !picked.length || busy) return
    const { search } = preview
    const items = preview.items.filter(r => picked.includes(r.source_rank))
    const name = search.source + " " + search.retrieved_at.slice(0,19).replaceAll(":", "-") + "Z.json"
    const file = new File([JSON.stringify({ search, items }, null, 2)], name, { type: "application/json" })
    void save.run(() => upload(file), material => { close(); added(material.name) })
  }
  if (source === "Zotero") return <ZoteroLookup close={close} added={added} switchTo={choose} />
  return (
    <Dialog title="检索公开题录" className="discovery" close={close} busy={save.busy}>
      <div className="dialog-body">
        <form className="lookup-fields" onSubmit={e => { e.preventDefault(); void search() }}>
          <label>题录库
            <select value={source} onChange={e => { clear(); choose(e.target.value as Source | "Zotero") }} disabled={busy}>
              <option>Europe PMC</option><option>Crossref</option><option>Zotero</option>
            </select>
          </label>
          <label className="grow">检索式
            <input data-focus type="search" maxLength={400} placeholder="如 proteomic aging clock" value={query}
              onChange={e => { clear(); type(e.target.value) }} disabled={busy} />
          </label>
          <button type="submit" className="primary" disabled={busy || query.trim().length < 2}>
            {loading ? <Busy /> : <Search size={16} />}检索
          </button>
        </form>
        <p className="hint">只把检索式发给 {source}。保存的题录含检索式和时间。</p>
        <ErrorNote message={error}>
          <button type="button" className="link" onClick={() => void search()}>重试</button>
        </ErrorNote>
        {preview && !preview.items.length && <p role="status" className="empty">没有匹配的题录，试试其他关键词。</p>}
        {preview && !!preview.items.length && <>
          <div role="status" className="lookup-summary">
            <span>命中 {preview.search.total.toLocaleString()} 条 · 前 {preview.search.returned} 条中可选 {preview.items.length} 条</span>
            <time>{showTime(preview.search.retrieved_at, true)}</time>
          </div>
          {preview.items.map(r => (
            <label className="lookup-item" key={r.source_rank}>
              <input type="checkbox" disabled={busy} checked={picked.includes(r.source_rank)}
                onChange={e => pick(e.target.checked ? [...picked, r.source_rank] : picked.filter(k => k !== r.source_rank))} />
              <span className="grow">
                <strong>{r.title}</strong>
                <span>{[r["container-title"], r.issued?.["date-parts"][0][0], r.source_type].filter(Boolean).join(" · ")}</span>
                {r.author && <span className="ellipsis">{r.author[0].literal}</span>}
                <span>{r.DOI ? "DOI " + r.DOI : r.id}</span>
              </span>
            </label>
          ))}
        </>}
        <ErrorNote message={save.error} />
      </div>
      <div className="actions">
        <span className="grow hint">已选 {picked.length} 条</span>
        <button className="secondary" type="button" onClick={close} disabled={save.busy}>取消</button>
        <button className="primary" type="button" onClick={store} disabled={busy || !picked.length}>
          {save.busy && <Busy />}存入材料库
        </button>
      </div>
    </Dialog>
  )
}

export function Discovery({ added }: { added: (name: string) => void }) {
  const [open, set] = useState(false)
  return <>
    <button type="button" className="secondary" onClick={() => set(true)}><BookOpen size={16} />检索题录</button>
    {open && <Lookup close={() => set(false)} added={added} />}
  </>
}
