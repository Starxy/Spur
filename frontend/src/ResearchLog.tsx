import { useEffect, useRef, useState } from "react"
import { useQuery } from "@tanstack/react-query"
import { BookOpenText, ChevronRight, FileSearch, NotebookPen, Table2 } from "lucide-react"
import { api, goPost, goRoom, showTime, type Conversation, type Finding, type ResearchRun, type Room, type Turn } from "./api"
import { Avatar } from "./Avatar"
import { SearchBox } from "./Members"
import { Busy, Dialog, ErrorNote, type Desk, type SourceLocation } from "./shared"
import "./research.css"

type Original = { id: string; name: string; sha256: string }
type Hit = {
  id: string
  title?: string
  author?: string
  journal?: string
  year?: string
  doi?: string
  same_doi_hits?: number
  kind: "text" | "bibliography"
  record?: number
  record_start?: number
  record_end?: number
  start?: number
  line?: number
  page?: number
  field: string
  matched: string[]
  matched_fields?: Record<string, string[]>
  has_abstract?: boolean
  abstract_excerpt?: string
  excerpt: string
}
type Literature = {
  tool: "search_literature"
  query: { terms: string[]; match: "any" | "all"; offset: number }
  result: {
    scope: (Original & { skipped?: string; searched?: number; matched?: number })[]
    total_hits: number
    distinct_dois: number
    bibliography_hits?: { total: number; with_abstract: number; without_doi: number }
    results: Hit[]
    next_offset: number | null
    limits: string
  }
}
const issueNames = { unmatched: "未在各表同时出现", repeated: "重复", missing: "结果缺失", nonnumeric: "非有效数值" }
type Profile = Original & {
  rows: number
  column_count: number
  columns: { name: string; missing: number; numeric: number }[]
  next_column_offset: number | null
  key_summary?: {
    keys: string[]
    missing_rows: number
    padded_rows: number
    distinct: number
    repeated_keys: number
    extra_rows: number
    outside_intersection?: number
  }
  examples?: Partial<Record<keyof typeof issueNames, { row: number; line: number; offset?: number; length?: number }[]>>
}
type Tables = {
  tool: "inspect_tables"
  query: { column_offset: number }
  result: {
    alignment?: { common_keys: number; one_to_one_keys: number; repeated_common_keys: number; same_nonempty_key_set: boolean }
    measurements?: { columns: string[]; nonmissing_keys: number; missing_keys: number; finite_keys: number; nonnumeric_keys: number }
    missing: string[]
    scope: Profile[]
    limits: string
  }
}
type Library = {
  tool: "search_library"
  query: Literature["query"]
  result: {
    scope: Original[]
    total_hits: number
    results: (Original & {
      field: "name" | "catalog" | "text"
      matched: string[]
      line?: number
      page?: number
      start?: number
      excerpt?: string
    })[]
    next_offset: number | null
    limits: string
  }
}
type Log = ResearchRun & (Literature | Tables | Library)
type Reference = Pick<ResearchRun, "id" | "turn_id" | "tool" | "summary" | "sha256"> & { hit?: number }

function OriginalLink({ desk, file, location }: { desk: Desk; file: Original; location?: SourceLocation }) {
  return (
    <button type="button" className="link original" onClick={() => desk.preview(file.id, location)} title={file.sha256}>
      <FileSearch size={15} />
      <span>{file.name} <small>· {file.sha256.slice(0, 8)}</small></span>
    </button>
  )
}

function hitLocation(hit: Hit, sha256: string): SourceLocation | undefined {
  if (hit.record_start !== undefined && hit.record_end !== undefined)
    return { sha256, start: hit.record_start, end: hit.record_end }
  if (hit.start !== undefined) return { sha256, start: hit.start, excerpt: hit.excerpt }
}

const fields: Record<string, string> = {
  title: "标题", abstract: "摘要", year: "年份", journal: "期刊", author: "作者", doi: "DOI", text: "原文",
}

function LiteratureDetail({ desk, log, hit }: { desk: Desk; log: Literature; hit?: number }) {
  const { query, result: r } = log
  const bibliography = r.bibliography_hits
  const target = useRef<HTMLElement>(null)
  useEffect(() => {
    target.current?.scrollIntoView({ block: "center" })
  }, [hit])
  return (
    <>
      <h3>{query.terms.join(query.match === "all" ? " 且 " : " 或 ")}</h3>
      <p className="scope-summary">
        命中 {r.total_hits} 项{r.distinct_dois > 0 && " · " + r.distinct_dois + " 个不同 DOI"}
        {(!!query.offset || r.next_offset !== null) && (
          r.results.length
            ? " · 本次返回第 " + (query.offset + 1) + "–" + (query.offset + r.results.length) + " 项"
            : " · 本次没有返回片段"
        )}
      </p>
      {!!bibliography?.total && (
        <p>命中题录 {bibliography.total} 条，其中 {bibliography.with_abstract} 条含摘要
          {bibliography.without_doi > 0 && "，" + bibliography.without_doi + " 条无可识别 DOI"}。</p>
      )}
      <p className="hint">{r.limits}</p>
      {r.scope.some((s) => s.skipped) && <p className="warn-text">有 {r.scope.filter((s) => s.skipped).length} 份材料未检索，见下方范围。</p>}
      {!r.total_hits && <p>当前检索没有命中，仍可能有其他先例。</p>}
      {r.results.map((item, i) => {
        const file = r.scope.find((s) => s.id === item.id)!
        const selected = hit === i + 1
        return (
          <article className="literature-hit" key={i} ref={selected ? target : undefined} aria-current={selected || undefined}>
            <div className="hint">
              {selected && "记录所引 · "}第 {query.offset + i + 1} 项 ·{" "}
              {file.name.toLowerCase().endsWith(".bib") ? "BibTeX 原文" : item.kind === "bibliography" ? "题录" : "文献文本"}
              {item.record && "第 " + item.record + " 条"}{item.page && " · 第 " + item.page + " 页"}
              {item.line && " · 第 " + item.line + " 行"}
              {item.has_abstract !== undefined && (item.has_abstract ? " · 含摘要" : " · 无摘要")}
            </div>
            {item.title && <h4>{item.title}</h4>}
            {(item.author || item.year || item.journal) && (
              <p className="hint">{[item.author, item.year, item.journal].filter(Boolean).join(" · ")}</p>
            )}
            {item.doi && <p className="hint">DOI　{item.doi}{(item.same_doi_hits ?? 0) > 1 && " · 同一 DOI 命中 " + item.same_doi_hits + " 项"}</p>}
            <p className="hit-terms">
              {fields[item.field] || item.field}摘录 · 该项命中词　
              {item.matched_fields
                ? Object.entries(item.matched_fields).map(([field, words]) =>
                    (fields[field] || field) + "「" + words.join("、") + "」"
                  ).join("、")
                : item.matched.join("、")}
            </p>
            {item.field !== "title" || item.title !== item.excerpt ? <blockquote>{item.excerpt}</blockquote> : null}
            {item.abstract_excerpt && (
              <>
                <p className="hit-terms">摘要摘录</p>
                <blockquote>{item.abstract_excerpt}</blockquote>
              </>
            )}
            <OriginalLink desk={desk} file={file} location={hitLocation(item, file.sha256)} />
          </article>
        )
      })}
      <section className="run-scope">
        <h4>检索范围</h4>
        {r.scope.map((s) => (
          <div className="scope-file" key={s.id}>
            <OriginalLink desk={desk} file={s} />
            {s.skipped ? <p className="warn-text">已跳过 · {s.skipped}</p> : <p>检查 {s.searched} 项，命中 {s.matched} 项</p>}
          </div>
        ))}
      </section>
    </>
  )
}

function TableDetail({ desk, log }: { desk: Desk; log: Tables }) {
  const { result, query } = log
  const { alignment: a, measurements: m } = result
  return (
    <>
      <h3>{result.scope.length} 张表{a ? "的样本对齐情况" : "的数据概况"}</h3>
      {a && (
        <div className="table-summary">
          <p>各表共有 <strong>{a.common_keys}</strong> 组编号，其中 <strong>{a.one_to_one_keys}</strong> 组一一对应。</p>
          {a.repeated_common_keys > 0 && <p className="warn-text">{a.repeated_common_keys} 组有重复，未计入一一对应。</p>}
          {m ? (
            <p>在一一对应的记录里，{m.missing_keys} 组缺结果，{m.nonnumeric_keys} 组含非数值。<strong>{m.finite_keys} 组数值齐全。</strong></p>
          ) : <p>未指定结果列，尚未核对配对后的数值是否齐全。</p>}
        </div>
      )}
      <p className="hint">缺失标记　{["空白", ...result.missing].join("、")}</p>
      {result.scope.map((s, i) => {
        const keys = s.key_summary
        return (
          <section className="table-profile" key={s.id}>
            <OriginalLink desk={desk} file={s} />
            <p>{s.rows} 行 · {s.column_count} 列{m && " · 结果列　" + m.columns[i]}</p>
            {keys && (
              <>
                <p>按 {keys.keys.join(" + ")} 识别。{keys.distinct} 个不同编号，{keys.missing_rows} 行缺编号。</p>
                {keys.outside_intersection !== undefined && <p>{keys.outside_intersection} 个编号未在各表同时出现。</p>}
                {!!keys.repeated_keys && <p>{keys.repeated_keys} 个编号重复，共多出 {keys.extra_rows} 行。</p>}
                {!!keys.padded_rows && <p>{keys.padded_rows} 行的编号首尾有空格，已按原文保留。</p>}
              </>
            )}
            {Object.entries(s.examples ?? {}).map(([kind, samples]) => (
              <div className="line sample-lines" key={kind}>
                <span>{issueNames[kind as keyof typeof issueNames]}示例</span>
                {samples.map(({ line, row, offset, length }) => (
                  <button type="button" className="link small" key={row} title={"第 " + row + " 条数据"}
                    onClick={() => desk.preview(s.id, offset !== undefined && length
                      ? { start: offset, end: offset + length, sha256: s.sha256 }
                      : { line, sha256: s.sha256 })}>
                    原文第 {line} 行
                  </button>
                ))}
              </div>
            ))}
            {s.columns.length > 0 && (
              <table aria-label={s.name + "列概况"}>
                <thead><tr><th>列名</th><th>缺失</th><th>数值</th></tr></thead>
                <tbody>
                  {s.columns.map((col) => (
                    <tr key={col.name}><td>{col.name}</td><td className={col.missing ? "warn-text" : undefined}>{col.missing}</td><td>{col.numeric}</td></tr>
                  ))}
                </tbody>
              </table>
            )}
            {(query.column_offset > 0 || s.next_column_offset !== null) && (
              <p className="hint">只返回第 {query.column_offset + 1} 列起的 {s.columns.length} 列摘要。编号匹配覆盖全部数据行。</p>
            )}
          </section>
        )
      })}
      <p className="hint">{result.limits}</p>
    </>
  )
}

function LibraryDetail({ desk, log, hit }: { desk: Desk; log: Library; hit?: number }) {
  const { query, result } = log
  const target = useRef<HTMLElement>(null)
  useEffect(() => target.current?.scrollIntoView({ block: "center" }), [hit])
  return <>
    <h3>{query.terms.join(query.match === "all" ? " 且 " : " 或 ") || "授权目录"}</h3>
    <p className="scope-summary">
      {query.terms.length ? "命中 " + result.total_hits + " 份" : "共 " + result.total_hits + " 份"}
      {!!result.results.length && " · 本次返回第 " + (query.offset + 1) + "–" + (query.offset + result.results.length) + " 份"}
    </p>
    <p className="hint">{result.limits}</p>
    {result.results.map((item, i) => <article key={item.id} className="literature-hit"
      aria-current={hit === i + 1 || undefined} ref={hit === i + 1 ? target : undefined}>
      <OriginalLink desk={desk} file={item} location={item.start !== undefined && item.excerpt
        ? { sha256: item.sha256, start: item.start, excerpt: item.excerpt } : undefined} />
      <p className="hint">
        {hit === i + 1 && "记录所引 · "}
        {item.field === "catalog" ? "目录项" : item.field === "name" ? "仅文件名命中" :
          (item.page ? "第 " + item.page + " 页 · " : "") + "提取文本第 " + item.line + " 行"}
        {!!item.matched.length && " · " + item.matched.join("、")}
      </p>
      {item.excerpt && <blockquote className="pre">{item.excerpt}</blockquote>}
    </article>)}
    <details className="digest">
      <summary>当次范围 · {result.scope.length} 份</summary>
      {result.scope.map(f => <div key={f.id}><OriginalLink desk={desk} file={f} /></div>)}
    </details>
  </>
}

export function RunDetail({ desk, run, close }: { desk: Desk; run: Reference; close: () => void }) {
  const q = useQuery({
    queryKey: ["research", run.id],
    queryFn: async () => {
      const log = await api<Log>("/research/" + run.id)
      if (log.sha256 !== run.sha256 || log.tool !== run.tool || log.turn_id !== run.turn_id || log.id !== run.id)
        throw Error("记录与本轮工作不符，无法打开。")
      return log
    },
    retry: false,
  })
  return (
    <Dialog className="drawer research-detail" title={run.tool === "search_literature" ? "文献检索" : run.tool === "search_library" ? "资料检索" : "核对数据表"} close={close}>
      <div className="dialog-body">
        {q.isPending ? <Busy>读取当次记录…</Busy> : q.isError ? (
          <ErrorNote message={q.error.message}><button className="link" onClick={() => q.refetch()}>重新读取记录</button></ErrorNote>
        ) : (
          <>
            {q.data.tool === "search_literature" ? <LiteratureDetail desk={desk} log={q.data} hit={run.hit} /> :
              q.data.tool === "search_library" ? <LibraryDetail desk={desk} log={q.data} hit={run.hit} /> :
                <TableDetail desk={desk} log={q.data} />}
            <details className="digest">
              <summary>当次记录 · {showTime(q.data.created_at, true)}</summary>
              <p className="hint">SHA-256　{q.data.sha256}</p>
            </details>
          </>
        )}
      </div>
    </Dialog>
  )
}

export function RunLink({ desk, run }: { desk: Desk; run: Reference }) {
  const [open, show] = useState(false)
  const literature = run.tool === "search_literature"
  return (
    <>
      <button type="button" className="research-link" onClick={() => show(true)}>
        {literature ? <BookOpenText size={16} /> : run.tool === "search_library" ? <FileSearch size={16} /> : <Table2 size={16} />}
        <span>{run.summary}{run.hit && " · 引用本页第 " + run.hit + " 项"}</span>
        <ChevronRight size={14} />
      </button>
      {open && <RunDetail desk={desk} run={run} close={() => show(false)} />}
    </>
  )
}

const kinds = { finding: "发现", counterexample: "反例", negative: "未奏效", gap: "待补证据" }

export function FindingEntry({ desk, note }: { desk: Desk; note: Finding }) {
  const { source } = note
  return (
    <article className="notebook-entry">
      <strong className={note.kind === "finding" ? "" : "warn-text"}>{kinds[note.kind]}</strong>
      <p className="pre">{note.body}</p>
      {note.limits && <p className="pre">限制　{note.limits}</p>}
      {note.next_step && <p className="pre">建议　{note.next_step}</p>}
      {source?.type === "material" && (
        <>
          <blockquote className="pre">{source.excerpt}</blockquote>
          <OriginalLink desk={desk} file={source} location={source} />
        </>
      )}
      {source?.type === "research" && <RunLink desk={desk} run={source} />}
      {source?.type === "experiment" && (
        <details>
          <summary>实验　{source.script} · {source.exit_code === null ? "未取得退出码" : "退出码 " + source.exit_code}</summary>
          <p className="hint">运行 {source.id} · 脚本版本 {source.sha256}</p>
          {source.error && <p className="warn-text">{source.error}</p>}
        </details>
      )}
    </article>
  )
}

export function ResearchRecords({ desk, turn }: { desk: Desk; turn: Turn }) {
  if (!turn.research?.length && !turn.findings?.length) return null
  return (
    <div className="research-records">
      {turn.research?.map((run) => <RunLink key={run.id} run={run} desk={desk} />)}
      {!!turn.findings?.length && (
        <details>
          <summary>成员笔记 · {turn.findings.length} 条</summary>
          {turn.findings.map((note) => <FindingEntry key={note.id} desk={desk} note={note} />)}
        </details>
      )}
    </div>
  )
}

type Scope = { chat: Conversation; reveal: (id: string) => void } | { room: Room; root?: string }
const recorded = (turn: Turn) => !!(turn.research?.length || turn.findings?.length)

function notebook(scope: Scope) {
  if ("chat" in scope) {
    const { chat } = scope
    return chat.turns.filter(recorded).map((turn) => ({
      turn,
      member: chat.sessions.find((s) => s.id === turn.session_id)!.member,
      historical: turn.session_id !== chat.session_id,
      reveal: () => scope.reveal(turn.id),
    })).reverse()
  }
  const { room, root } = scope
  return room.posts.filter((p) => !root || root === p.root_id).flatMap((post) =>
    post.deliveries.filter(recorded).map((turn) => ({
      turn,
      member: turn.session.member,
      historical: post.epoch !== room.epoch,
      reveal() {
        const target = document.getElementById("post-" + post.id)
        if (target) {
          target.focus({ preventScroll: true })
          target.scrollIntoView({ block: "start" })
        } else if (post.kind === "message") goPost(room.id, post.id)
        else goRoom(room.id, "tasks", post.root_id, post.id)
      },
    }))
  ).reverse()
}

function ResearchIndex({ desk, scope, close }: { desk: Desk; scope: Scope; close: () => void }) {
  const [search, setSearch] = useState("")
  const [filter, setFilter] = useState("all")
  const matches = (text: string) => text.toLowerCase().includes(search.trim().toLowerCase())
  const groups = notebook(scope).flatMap(({ turn, member, historical, reveal }) => {
    const notes = filter === "all" || filter === "notes"
      ? turn.findings?.filter((n) => matches([member.name, kinds[n.kind], n.body, n.limits, n.next_step,
          n.source?.type === "material" ? n.source.name : n.source?.type === "research" ? n.source.summary : n.source?.script,
        ].join(" "))) ?? []
      : []
    const runs = turn.research?.filter((r) =>
      (filter === "all" || filter === r.tool) && matches(member.name + " " + r.summary)
      && !notes.some((n) => n.source?.type === "research" && n.source.id === r.id)
    ) ?? []
    if (!notes.length && !runs.length) return []
    return [{ turn, notes, runs, member, historical, reveal }]
  })
  return (
    <Dialog title={"root" in scope && scope.root ? "本次委托的研究记录" : "研究记录"} className="drawer research-detail" close={close}>
      <div className="research-filter">
        <SearchBox value={search} set={setSearch} hint="查找成员、笔记或检索词" />
        <div className="segments">
          {[["all", "全部"], ["notes", "笔记"], ["search_library", "资料"], ["search_literature", "文献"], ["inspect_tables", "数据表"]].map(([key, label]) =>
            <button type="button" key={key} aria-pressed={filter === key} onClick={() => setFilter(key)}>{label}</button>
          )}
        </div>
      </div>
      <div className="dialog-body">
        <p className="hint">供你回看。成员只能查阅本人当前会话的笔记。记录不代表正式交回或研究决定。</p>
        {!groups.length && <p>没有符合条件的记录。</p>}
        {groups.map(({ turn, notes, runs, member, historical, reveal }) => (
          <section className="notebook-group" key={turn.id}>
            <div className="line">
              <Avatar size={26} color={member.color} />
              <strong>{member.name}</strong>
              <time dateTime={turn.created_at}>{showTime(turn.created_at, true)}</time>
              {historical && <span className="hint">历史会话</span>}
              <button className="link small" type="button" onClick={() => { close(); requestAnimationFrame(reveal) }}>
                查看原消息<ChevronRight size={13} />
              </button>
            </div>
            {notes.map((note) => <FindingEntry key={note.id} desk={desk} note={note} />)}
            {runs.map((run) => <RunLink key={run.id} run={run} desk={desk} />)}
          </section>
        ))}
      </div>
    </Dialog>
  )
}

export function Notebook({ desk, ...scope }: { desk: Desk } & Scope) {
  const [open, show] = useState(false)
  const scoped = "room" in scope && !!scope.root
  const hasData = "room" in scope
    ? scope.room.posts.some((p) => (!scope.root || p.root_id === scope.root) && p.deliveries.some(recorded))
    : scope.chat.turns.some(recorded)
  if (!hasData) return null
  const label = scoped ? "本次委托的研究记录" : "研究记录"
  return (
    <>
      <button type="button" className={scoped ? "link notebook-link" : "quiet notebook-button"} title={label} aria-label={label}
        onClick={() => show(true)}>
        <NotebookPen size={17} /><span>{label}</span>
      </button>
      {open && <ResearchIndex desk={desk} scope={scope} close={() => show(false)} />}
    </>
  )
}
