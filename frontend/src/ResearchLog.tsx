import { useEffect, useRef, useState } from "react"
import { useQuery } from "@tanstack/react-query"
import { BookOpenText, ChevronRight, FileSearch, Table2 } from "lucide-react"
import { api, showTime, type ResearchRun, type Turn } from "./api"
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
  excerpt: string
}
type Literature = {
  tool: "search_literature"
  query: { terms: string[]; match: "any" | "all"; offset: number }
  result: {
    scope: (Original & { skipped?: string; searched?: number; matched?: number })[]
    total_hits: number
    distinct_dois: number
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
  examples?: Partial<Record<keyof typeof issueNames, { row: number; line: number }[]>>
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
type Log = ResearchRun & (Literature | Tables)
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
      <p className="hint">{r.limits}</p>
      {r.scope.some((s) => s.skipped) && <p className="warn-text">有 {r.scope.filter((s) => s.skipped).length} 份材料未检索，见下方范围。</p>}
      {!r.total_hits && <p>当前检索没有命中，仍可能有其他先例。</p>}
      {r.results.map((item, i) => {
        const file = r.scope.find((s) => s.id === item.id)!
        const selected = hit === i + 1
        return (
          <article className="literature-hit" key={i} ref={selected ? target : undefined} aria-current={selected || undefined}>
            <div className="hint">
              {selected && "记录所引 · "}第 {query.offset + i + 1} 项 · {item.kind === "bibliography" ? "题录" : "文献文本"}
              {item.record && "第 " + item.record + " 条"}{item.page && " · 第 " + item.page + " 页"}
              {item.line && " · 第 " + item.line + " 行"}
            </div>
            {item.title && <h4>{item.title}</h4>}
            {(item.author || item.year || item.journal) && (
              <p className="hint">{[item.author, item.year, item.journal].filter(Boolean).join(" · ")}</p>
            )}
            {item.doi && <p className="hint">DOI　{item.doi}{(item.same_doi_hits ?? 0) > 1 && " · 同一 DOI 命中 " + item.same_doi_hits + " 项"}</p>}
            <p className="hit-terms">{fields[item.field] || item.field}摘录 · 命中词　{item.matched.join("、")}</p>
            {item.field !== "title" || item.title !== item.excerpt ? <blockquote>{item.excerpt}</blockquote> : null}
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
                {samples.map(({ line, row }) => (
                  <button type="button" className="link small" key={row} title={"第 " + row + " 条数据"}
                    onClick={() => desk.preview(s.id, { line, sha256: s.sha256 })}>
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

function RunDetail({ desk, run, close }: { desk: Desk; run: Reference; close: () => void }) {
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
    <Dialog className="drawer research-detail" title={run.tool === "search_literature" ? "文献检索" : "核对数据表"} close={close}>
      <div className="dialog-body">
        {q.isPending ? <Busy>读取当次记录…</Busy> : q.isError ? (
          <ErrorNote message={q.error.message}><button className="link" onClick={() => q.refetch()}>重新读取记录</button></ErrorNote>
        ) : (
          <>
            {q.data.tool === "search_literature" ? <LiteratureDetail desk={desk} log={q.data} hit={run.hit} /> : <TableDetail desk={desk} log={q.data} />}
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
        {literature ? <BookOpenText size={16} /> : <Table2 size={16} />}
        <span>{run.summary}{run.hit && " · 引用本页第 " + run.hit + " 项"}</span>
        <ChevronRight size={14} />
      </button>
      {open && <RunDetail desk={desk} run={run} close={() => show(false)} />}
    </>
  )
}

export function ResearchRecords({ desk, turn }: { desk: Desk; turn: Turn }) {
  if (!turn.research?.length) return null
  return (
    <div className="research-records">
      {turn.research.map((run) => <RunLink key={run.id} run={run} desk={desk} />)}
    </div>
  )
}
