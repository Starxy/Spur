import { useEffect, useRef, useState, type ReactNode } from "react"
import { ArrowUp, Braces, ChevronDown, Download } from "lucide-react"
import { CopyButton, saveFile } from "../shared"
import { Avatar } from "./Avatar"
import { citedLines, deliveryLinks, isTeamResult, operations, products, reasons, states, type Distribution, type Inquiry, type ResultRow, type Selection,
  type TeamObservation, type Turn } from "./inquiry.mts"
import "./team.css"

type View = { run: Inquiry; show: (selection: Selection) => void; jump: (id: string) => void }

const origins: Record<string, string> = {
  source: "原始材料", measurement: "工具核算", guidance: "方法说明，不能作为研究依据",
  annotation: "模型标注", record_bound: "依赖指定编号", derived: "基于标注的计算",
  exploratory: "探索性计算", conditional: "基于候选关系", extension: "扩展返回", unlinked: "未观察到读入数据",
  tested: "通过换号与换序检验", inconclusive: "规则检验依据不足",
}

const trials: Record<string, string> = { renamed: "换号", reordered: "倒序", rotated: "位置轮换", repeated: "原件复跑" }

function origin(data: TeamObservation) {
  if ((data.originalQuery ?? data.query).tool === "inspect") return "各列概况"
  return data.provenance && origins[data.provenance.kind]
}

export function Delivery({ run, jump }: Pick<View, "run" | "jump">) {
  const result = run.delivery
  if (!result) return null
  if (!result.requested.length && !result.planned.length && !result.artifacts.length) return null
  const pending = run.state === "running" ? [] : result.unproduced ?? []
  const planned = result.planned.filter(key => !result.requested.includes(key) && !pending.includes(key))
  return <section className="tm-delivery" aria-label="本轮成果">
    {!!result.requested.length && <p className="iq-small">已指定　{result.requested.map(key => products[key]).join("、")}</p>}
    {!!planned.length && <p className="iq-small">团队计划　{planned.map(key => products[key]).join("、")}</p>}
    {!!result.missing.length && <p className={run.state === "running" ? "iq-small" : "iq-warning"}>
      尚未交付　{result.missing.map(key => products[key]).join("、")}</p>}
    {!!pending.length && <p className="iq-small">团队计划中未生成的成果　{pending.map(key => products[key]).join("、")}</p>}
    {result.differences?.map((d, idx) => <details key={idx} className="tm-review">
      <summary>{d.refs.join(" 与 ")} 按“{d.key}”核对有 {d.count} 条取值不同</summary>
      {d.refs.map((ref, i) => <button key={ref} className="link" onClick={() => jump(ref)}>
        {ref} · {d.files[i]} · {d.columns[i]}
      </button>)}
      {d.examples.map(row => <div key={row.id}>{row.id}　{row.values.map((value, i) =>
        d.refs[i] + " 为“" + value + "”").join("，")}</div>)}
      {d.examples.length < d.count && <div>这里只列出其中 {d.examples.length} 条。</div>}
    </details>)}
    {deliveryLinks(result.artifacts).map(p => <div key={[p.evidence, p.type, p.file].join("/")}>
      <button className="link" onClick={() => jump(p.evidence)}>{p.evidence} · {p.file ?? products[p.type]}
        {p.rows != null && " · " + p.rows + " 条"}{origins[p.kind] && " · " + origins[p.kind]}</button>
      {!!p.columns?.length && <p className="iq-small tm-columns">实际列名　{p.columns.join("、")}</p>}
    </div>)}
  </section>
}

export function ReviewFlags({ turn, jump }: { turn: Turn; jump: (id: string) => void }) {
  return <>
    {turn.profileOnly && <div className="tm-review">
      <strong>所引依据只有各列概况</strong>
      <div>可以核对行数、缺失和频次。涉及同一行的多个字段或两表的逐项差异时，需要另查明细。</div>
    </div>}
    {turn.causalityReview && <div className="tm-review">
      <strong>请核对理由和依据</strong>
      <div>如果这段话解释了现象的原因，请查看所引材料是否支持这种解释。</div>
    </div>}
    {!!turn.codeChecks?.length && <div className="tm-review">
      <strong>{turn.codeChecks.some(item => item.copied) ? "代码中直接写入了原表记录" : "代码中出现逐条指定的编号"}</strong>
      <div>请检查判断依据是否来自输入。写在代码里的数据不会随原件改变。</div>
      {turn.codeChecks.map(item => <div key={item.evidence}>
        {turn.observation ? <span>{item.evidence}</span>
          : <button className="link" onClick={() => jump(item.evidence)}>查看 {item.evidence}</button>}
        {" · "}{item.keys.slice(0, 4).join("、")}{item.keys.length > 4 ? " 等" : ""}
      </div>)}
    </div>}
    {!!turn.attributeChecks?.length && <div className="tm-review">
      <strong>请核对中间对象的属性</strong>
      {turn.attributeChecks.map(({ node, incoming, outgoing, edges }) => <div key={edges.join("-")}>
        {node} 在前一条关系中标为
        <button className="link" onClick={() => jump(edges[0])}>{incoming}（{edges[0]}）</button>，
        在后一条标为
        <button className="link" onClick={() => jump(edges[1])}>{outgoing}（{edges[1]}）</button>。
      </div>)}
      仅凭同名不能连接。请对照原文确认两处测量能否衔接。
    </div>}
    {!!turn.reviewFlags?.length && <div className="tm-review">
      <strong>请复核达标判断</strong>
      {turn.reviewFlags.map((item, i) => <div key={i}>
        {item.values.join("、")} 不满足“{item.criterion}”。请核对指标和组别。
        <button className="link" onClick={() => jump(item.evidence)}>查看 {item.evidence}</button>
      </div>)}
    </div>}
  </>
}

function Counts({ items, jump }: { items: (Distribution & { evidence?: string })[]; jump: View["jump"] }) {
  return <OutputTable headers={["材料", "列名", "各取值的条数", "空白", "总计"]} rows={items.map(d => [
    d.evidence ? <button className="iq-line" onClick={() => jump(d.evidence!)}>{d.source} · {d.evidence}</button> : d.source,
    d.column, <div className="tm-values">{d.groups.map(g =>
      <span key={g.value}>{g.value} × <b>{g.count}</b></span>)}</div>, d.blank, d.rows,
  ])}/>
}

export function Findings({ turn, run, jump }: Pick<View, "run" | "jump"> & { turn: Turn }) {
  const move = turn.answer?.move
  const answer = move && "summary" in move ? move : undefined
  const findings = answer?.findings ?? turn.draftFindings
  if (!findings?.length) return answer ? <p>{answer.summary}</p> : null
  const results = new Map(run.turns.flatMap(t =>
    isTeamResult(t.observation) ? [[t.observation.id, t.observation] as const] : []))
  return <ol className="tm-findings" aria-label="分项结果">
    {findings.map((item, i) => <li key={i}>
      <p>{item.result}</p>
      <div className="iq-cites">{item.cites.map(id => {
        const data = results.get(id)
        return data && <button key={id} className="link" onClick={() => jump(id)}>
          {id} · {data.provenance?.kind === "extension" ? data.label : origin(data) || data.label}</button>
      })}</div>
    </li>)}
  </ol>
}

export function TeamCites({ turn, run, show, jump }: View & { turn: Turn }) {
  const move = turn.answer?.move
  if (!move || !("cites" in move) || !move.cites?.length) return null
  const cited = new Set(move.cites)
  const evidence = run.turns.flatMap(({ name, observation }) =>
    isTeamResult(observation) && cited.has(observation.id) ? [{ name, obs: observation }] : [])
  const lines = citedLines(turn.references ?? [], evidence.map(e => e.obs))
  const quotes = lines.filter(r => r.text && !run.sources.find(s => s.id === r.source)?.columns.length)
  const records = lines.filter(r => !quotes.includes(r))
  return <div className="tm-cites">
    {!("findings" in move && move.findings?.length) && <div className="iq-cites">依据
      {evidence.map(({ name, obs }) => <button className="link" key={obs.id} onClick={() => jump(obs.id)}>
        {obs.id} · {name} · {obs.label}{obs.error ? "（未成功）" : origin(obs) && " · " + origin(obs)}</button>)}
    </div>}
    {turn.valueChecks?.map(row => <div className="tm-bound" key={row.criterion}>
      <strong>按“{row.criterion}”核对数值</strong>
      <span>满足 {row.satisfied.join("、") || "无"}　不满足 {row.outside.join("、") || "无"}</span>
      <span>请核对指标和单位。{row.evidence.map(id =>
        <button className="link" key={id} onClick={() => jump(id)}>{id}</button>)}</span>
    </div>)}
    {!!turn.distributions?.length && <details className="tm-source-check"
      open={turn.actor === "lead" && turn.distributions.length <= 4 || undefined}>
      <summary>核对各表计数 · {turn.distributions.length} 列</summary>
      <Counts items={turn.distributions} jump={jump}/>
    </details>}
    {!!quotes.length && <details className="tm-quoted">
      <summary>按编号核对原文 · {quotes.length} 行</summary>
      {quotes.map(ref => {
        const source = run.sources.find(s => s.id === ref.source)
        return source && <div key={source.id + "-" + ref.line}>
          <button className="iq-line" aria-label={source.name + " 第 " + ref.line + " 行"}
            onClick={() => show({ source, line: ref.line })}>{source.id} · 第 {ref.line} 行</button>
          <span>{ref.text}</span>
        </div>
      })}
    </details>}
    {!!turn.sourceCheck?.length && <details className="tm-source-check">
      <summary>按编号核对各表取值 · {turn.sourceCheck.length} 项</summary>
      <p className="iq-small">仅列出所引材料中可配对的编号，最多 24 项。点击取值查看原行。</p>
      <OutputTable headers={["编号", "列", "原表取值"]} rows={turn.sourceCheck.map(item => [
        item.key, item.column, <div className="tm-values">{Object.entries(item.values).map(([id, value]) => {
          const source = run.sources.find(s => s.id === id)
          const ref = turn.references?.find(r => r.key === item.key && r.source === id)
          return source && ref && <button key={id} className="iq-line" onClick={() => show({ source, line: ref.line })}>
            {source.name} · {value || "空值"}
          </button>
        })}</div>,
      ])}/>
    </details>}
    {!!records.length && <details>
      <summary>按编号回查原件 · {records.length} 行</summary>
      {records.map(ref => {
        const source = run.sources.find(s => s.id === ref.source)
        return source && <button className="iq-line" key={source.id + "-" + ref.line}
          onClick={() => show({ source, line: ref.line })}>{ref.keys.join("、")} · {source.name} 第 {ref.line} 行</button>
      })}
    </details>}
  </div>
}

function Plot({ image, id }: { image: string; id: string }) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const [error, setError] = useState(false)
  function png() {
    return new Blob([Uint8Array.from(atob(image), c => c.charCodeAt(0))], { type: "image/png" })
  }
  useEffect(() => {
    let live = true
    createImageBitmap(png()).then(bitmap => {
      const target = canvas.current
      if (target && live) {
        target.width = bitmap.width
        target.height = bitmap.height
        target.getContext("2d")?.drawImage(bitmap, 0, 0)
      }
      bitmap.close()
    }).catch(() => { if (live) setError(true) })
    return () => { live = false }
  }, [image])
  return <figure className="tm-plot">
    {error ? <p className="iq-error">图像未能显示。</p> :
      <canvas ref={canvas} role="img" aria-label={id + " 的 Python 分析图"}/>}
    <figcaption><button className="link" onClick={() => saveFile("Spur-" + id + ".png", png())}>
      <Download size={14}/>保存分析图</button></figcaption>
  </figure>
}

function OutputTable({ headers, rows }: { headers: string[]; rows: ReactNode[][] }) {
  if (!rows.length) return null
  return <div className="tm-table" role="region" tabIndex={0} aria-label="工具结果表">
    <table>
      <thead><tr>{headers.map((h, i) => <th key={i} scope="col">{h}</th>)}</tr></thead>
      <tbody>{rows.map((row, n) => <tr key={n}>{row.map((cell, i) =>
        <td key={i}>{cell == null ? <small>空值</small> : cell}</td>)}</tr>)}</tbody>
    </table>
  </div>
}

function OutputRows({ data, run, show, jump }: View & { data: TeamObservation }) {
  const query = data.originalQuery ?? data.query
  const { facts } = data
  function line(id?: string, number?: number) {
    const source = run.sources.find(s => s.id === id)
    if (!source || !number) return null
    return <button className="iq-line" aria-label={source.name + " 第 " + number + " 行"}
      onClick={() => show({ source, line: number })}>{source.id} · 第 {number} 行</button>
  }
  if (query.tool === "sql" && Array.isArray(facts.columns)) {
    return <OutputTable headers={facts.columns} rows={data.rows.filter(Array.isArray)}/>
  }
  const rows = data.rows.filter((row): row is ResultRow => !Array.isArray(row))
  if (query.tool === "annotate") return <div className="tm-edges">
    {rows.map((row, i) => <section key={i}>
      {line(row.source, row.line) ?? <span>{row.source} · 第 {row.line} 段</span>}
      {row.basis && <button className="link" onClick={() => jump(row.basis!)}>依据 {row.basis}</button>}
      <p>“{row.excerpt}”</p>
      <p><strong>{row.label}</strong>　{row.note}</p>
    </section>)}
  </div>
  if (query.tool === "test_rule") return <OutputTable headers={["原行", "原标识", data.error ? "出现变化" : "规则输出"]}
    rows={rows.map(row => [line(row.source, row.line), row.key,
      row.changed?.map(k => trials[k] ?? k).join("、") ?? String(row.value)])}/>
  if (query.tool === "sql" && facts.sets) return <div className="tm-edges">
    {rows.map((row, index) => <section key={index}>
      <strong>查询 {index + 1}</strong>
      {row.error ? <p className="iq-error">{row.error}</p> : <>
        <p className="iq-small">{row.tables?.length ? "使用 " + row.tables.join("、") : "没有读取表格"}
          {" · 返回 " + row.values?.length + " 行"}{row.truncated && "（已截断）"}</p>
        <OutputTable headers={row.columns ?? []} rows={row.values ?? []}/>
      </>}
    </section>)}
  </div>
  if (query.tool === "inspect") {
    return <OutputTable headers={["列", "记录", "空白", "不同值", "频次或样例"]} rows={rows.map(row => [
      <>{row.source} · {row.column}{row.uniqueKey && <small>（唯一）</small>}</>, row.rows, row.blank, row.distinct,
      row.frequencies?.length ? row.frequencies.map(f => f.value + " × " + f.count).join("，")
        : "例 " + (row.sample?.join("、") || "无"),
    ])}/>
  }
  if (query.tool === "diff" || query.tool === "align") {
    const side = (row: ResultRow, key: "left" | "right") => <div className="tm-side">
      {line(query[key], key === "left" ? row.leftLine : row.rightLine)}
      <span>{row[key]}</span>
      {(key === "left" ? row.leftLines : row.rightLines)?.map(n => <div key={n}>{line(query[key], n)}</div>)}
    </div>
    const align = query.tool === "align"
    return <OutputTable headers={[...(align ? [query.key!] : []), "状态", query.left!, query.right!]}
      rows={rows.map(r => [...(align ? [r.key] : []), r.status + (r.truncated ? "（节选）" : ""),
        side(r, "left"), side(r, "right")])}/>
  }
  if (query.tool === "relations") return <div className="tm-edges">
    {rows.map((row, i) => <section key={i} id={"evidence-" + data.id + "." + (i + 1)} tabIndex={-1}>
      <strong>{data.id}.{i + 1} · {row.fromNode} {row.fromState} → {row.toNode} {row.toState}</strong>
      <p>模型标注 · {row.stance} · {row.relation} · {row.condition || "未注明适用条件"}</p>
      {row.warning && <p className="iq-warning">{row.warning}</p>}
      <p>原文 {row.paragraph
        ? <button className="iq-line" onClick={() => jump(row.basis + ".p" + row.paragraph)}>
          {row.source} · 正文第 {row.paragraph} 段</button>
        : line(row.source, row.line)} {row.quote}</p>
      {row.requestedLine && <p className="iq-small">
        模型填了第 {row.requestedLine} {row.paragraph ? "段" : "行"}，原句只在已读的第 {row.line} {row.paragraph ? "段" : "行"}匹配。
      </p>}
      {row.basis && <button className="link" onClick={() => jump(row.basis!)}>回看 {row.basis}</button>}
    </section>)}
  </div>
  if (query.tool === "paths") return <div className="tm-edges">
    {rows.map((row, i) => <section key={i}><strong>{row.path}</strong>
      <p className={row.compatible ? "" : "iq-warning"}>{row.compatible ? "待复核" : "暂不连接"} · {row.reason}</p>
      {row.edges?.map(edge => <button key={edge} className="link" onClick={() => jump(edge)}>
        {edge}</button>)}</section>)}
  </div>
  if (query.tool === "literature") return <div className="tm-edges">
    {rows.map((row, i) => <section key={i}>
      <strong>{row.title}</strong>
      <p className="iq-small">{row.authorString} · {row.pubYear} · {row.source} {row.id}{row.doi && " · DOI " + row.doi}</p>
      {row.pmcid && <p className="iq-small">{row.pmcid}{row.open && " · 开放获取"}</p>}
      {row.abstractText && <details><summary>摘要节选</summary><p>{row.abstractText}</p></details>}
    </section>)}
  </div>
  if (query.tool === "paper") return <div className="tm-edges">
    {facts.basis && <button className="link" onClick={() => jump(facts.basis!)}>题录 {facts.basis}</button>}
    {rows.map(row => <section key={row.paragraph} id={"evidence-" + data.id + ".p" + row.paragraph} tabIndex={-1}>
      <strong>{row.pmcid} · 正文第 {row.paragraph} 段</strong>
      <p>{row.text}{row.truncated && "（节选）"}</p>
    </section>)}
    <details><summary>正文版本</summary><small>共 {facts.paragraphs} 段 · SHA-256 {facts.sha256}</small></details>
  </div>
  return <div className="tm-passages">{rows.map((row, i) => <div className="iq-quote" key={i}>
    {line(row.source, row.line)}
    <code>{row.text}{row.truncated && <small>（节选）</small>}</code>
  </div>)}</div>
}

function QueryDetails({ data }: { data: TeamObservation }) {
  const { query } = data
  const code = query.sql ?? query.code
  const name = query.sql ? "SQL" : query.code ? "Python" : ""
  return <details className="tm-code">
    <summary><Braces size={15}/>{code ? "查看 " + name + " 代码" : "查看调用参数"}<ChevronDown size={14}/></summary>
    <pre><code>{code ?? JSON.stringify(query, null, 2)}</code></pre>
    {code && <div><CopyButton value={code} name={name + " 代码"}/></div>}
  </details>
}

function ToolOutput({ data, ...view }: View & { data: TeamObservation }) {
  const { facts, query, rows } = data
  const tool = data.originalQuery?.tool ?? query.tool
  const params = query.term || (Array.isArray(query.terms) ? query.terms.join("、") : query.terms)
  return <div className="tm-output">
    <div className="iq-origin">
      {data.sources.map(id => {
        const source = view.run.sources.find(s => s.id === id)
        return source && <button className="link" key={id} onClick={() => view.show({ source })}>
          {source.id} · {source.name}</button>
      })}
      {query.evidence && <button className="link" onClick={() => view.jump(query.evidence!)}>原查询 {query.evidence}</button>}
      {params && <span>检索词 “{params}”</span>}
      {query.key && <span>按 {query.key} 对齐{query.column && " · 比较 " + query.column}</span>}
    </div>
    <QueryDetails data={data}/>
    {tool === "test_rule" && facts.tested != null && <>
      <p>检验 {facts.tested} 条记录 · 换号后 {facts.renamed} 条改变 · 倒序后 {facts.reordered} 条改变</p>
      {facts.rotated != null && <p>轮换位置后 {facts.rotated} 条改变 · 原件复跑 {facts.repeated} 条改变</p>}
      {facts.limit && <p className={data.provenance?.kind === "inconclusive" ? "iq-warning" : "iq-small"}>{facts.limit}</p>}
      {data.error && !!rows.length && <details className="tm-long">
        <summary>查看 {rows.length} 条不一致记录{data.omitted ? "，另有 " + data.omitted + " 条" : ""}</summary>
        <OutputRows data={data} {...view}/>
      </details>}
    </>}
    {data.error ? <p className="iq-error">工具未完成 · {data.error}</p> : <>
      {origin(data) && <p className="iq-small tm-values">{origin(data)}
        {data.provenance?.parents.filter(key => key !== query.evidence).map(key =>
          <button className="link" key={key} onClick={() => view.jump(key)}>来源 {key}</button>)}</p>}
      {tool === "read_skill" && <details className="tm-long">
        <summary>{facts.name} · {facts.description}</summary>
        <p className="tm-instructions">{facts.instructions}</p>
        <small>SHA-256 {facts.digest}</small>
      </details>}
      {facts.kind && <p className="iq-warning">{facts.kind}</p>}
      {facts.rejected?.map((message, i) => <p className="iq-warning" key={i}>未收录 · {message}</p>)}
      {facts.counts && <p>{facts.pairs != null && "匹配 " + facts.pairs + " 对 · "}
        {Object.entries(facts.counts).map(([key, n]) => key + " " + n).join(" · ") || "无差异"}</p>}
      {!!facts.transitions?.length && <p className="tm-values">
        {facts.transitions.map((t, i) => <span key={i}>{t.left} → {t.right} <b>{t.count}</b> 条</span>)}
        {!!facts.otherTransitions && <small>还有 {facts.otherTransitions} 种取值组合</small>}</p>}
      {facts.matches != null && <p>{facts.database && facts.database + " · "}共 {facts.matches} 条{tool === "read" ? "原行" : "匹配"}</p>}
      {["read", "test_rule"].includes(tool) && !!facts.distribution?.length && <Counts items={facts.distribution} jump={view.jump}/>}
      {tool === "paths" && <p>属性和条件文字一致 {facts.compatible} 条 · 暂不连接 {facts.blocked} 条 · 排除 {facts.excluded} 条非支持记录</p>}
      {tool === "sql" && (facts.sets ? <p>共执行 {facts.sets} 条查询</p> : <p>
        {facts.tables && (facts.tables.length ? "使用 " + facts.tables.join("、") : "没有读取表格") + " · "}
        查询返回 {facts.returned} 行</p>)}
      {!!facts.repeatedKeys?.length && <div className="tm-keys">
        <p>结果里重复出现的值，在各表首列分别出现几次？</p>
        {facts.repeatedKeys.map((key, index) => <p key={index}>
          <b>{key.column} = {key.key}</b> · {Object.entries(key.occurrences).map(([id, n]) => id + " " + n + " 次").join("，")}
        </p>)}
      </div>}
      {facts.extension && <>
        <p className="iq-small">离线 {facts.transport === "cli" ? "CLI" : "MCP"} · {facts.extension} · {facts.imageName}</p>
        {facts.structured && <pre className="tm-stdout">{JSON.stringify(facts.structured, null, 2)}</pre>}
        {(facts.stdout || !facts.structured) && <pre className="tm-stdout">{facts.stdout || "没有文本输出。"}</pre>}
      </>}
      {(tool === "python" || tool === "analysis_job") && <>
        <p className="iq-small">{facts.imageName} · 离线容器</p>
        {facts.access && <p className="iq-small">观察到的读取　{[...facts.access.sources, ...facts.access.files].join("、") || "无"}</p>}
        {facts.inputNote && <p className="iq-warning">{facts.inputNote}</p>}
        {facts.stdout ? <pre className="tm-stdout">{facts.stdout}</pre> : !data.image && <p>没有文本输出。</p>}
        {facts.warning && <p className="iq-warning">{facts.warning}</p>}
        {!!data.workspaceInputs?.length && <p className="iq-small">当时可读的分析文件 · {data.workspaceInputs.join("、")}</p>}
        {data.image && <Plot image={data.image} id={data.id}/>}
      </>}
      {Object.entries(data.outputs ?? {}).map(([name, text]) => <details className="tm-result-file" key={name}>
        <summary>{query.evidence ?? data.id}/{name} · 查看生成文件</summary>
        <pre className="tm-stdout">{text}</pre>
        <button className="link" onClick={() => saveFile((query.evidence ?? data.id) + "-" + name,
          new Blob([text], { type: "text/plain;charset=utf-8" }))}>
          <Download size={15}/>保存文件</button>
      </details>)}
      {facts.scope && <p className="iq-small">{facts.scope}</p>}
      {rows.length > 10 || JSON.stringify(rows).length > 2400 ?
        <details className="tm-long">
          <summary>查看 {rows.length} 条结果</summary><OutputRows data={data} {...view}/>
        </details> : !!rows.length && <OutputRows data={data} {...view}/>}
      {facts.comparisons?.map((c, i) => <p key={i} className="iq-small tm-condition">
        按“{c.criterion}”核对结果中的数值 · 满足 {c.satisfied.join("、") || "无"}，不满足 {c.outside.join("、") || "无"}。请对照指标与单位。
      </p>)}
      {!!data.omitted && <p className="iq-small">工具另有 {data.omitted} 项未返回。</p>}
      {facts.truncated && <p className="iq-warning">结果已截断，只能核对已返回的部分。</p>}
    </>}
  </div>
}

function Step({ turn, ...view }: View & { turn: Turn }) {
  const move = turn.answer?.move
  const data = isTeamResult(turn.observation) ? turn.observation : undefined
  const check = turn.answer?.decision
  if (check) {
    const result = check.result === "continue" ? "继续研究" : check.result === "handback" ?
      (check.accepted ? "交回负责人" : "交回未解决的问题") : states[check.result]
    const proposal = view.run.turns.find(t => t.step === check.proposalStep)?.answer?.move
    return <article className="tm-step tm-check" id={"step-" + turn.step}>
      <details><summary>第 {turn.step} 次 · 核对{turn.name}的答复 · <strong>{result}</strong></summary>
        <p>{check.reason}</p>
        {check.items.map(i => <p key={i.id} className="iq-small">{i.text}　{i.reason}
          {i.cites.map(id => <button key={id} className="link" onClick={() => view.jump(id)}>{id}</button>)}</p>)}
        {proposal && "summary" in proposal && check.result === "continue" && <details><summary>第 {check.proposalStep} 次提交的原文</summary>
          <p>{proposal.summary}</p>{proposal.next && <p>{proposal.next}</p>}</details>}
      </details>
    </article>
  }
  if (move && "summary" in move) {
    const reviewed = view.run.turns.some(t => t.answer?.decision?.proposalStep === turn.step)
    if (!view.run.objective || reviewed) return null
    return <article className="tm-step tm-check" id={"step-" + turn.step}>
      <details><summary>第 {turn.step} 次 · 候选答复 · 核对未完成</summary>
        <Findings turn={turn} run={view.run} jump={view.jump}/>
      </details>
    </article>
  }
  const active = turn.status === "running" || turn.status === "queued"
  const label = turn.phase === "review" ? "核对答复 · " + operations[turn.status] :
    move?.action === "delegate" ? "委派给 " + move.member :
    move?.action === "report" ? (view.run.objective ? "提交成员意见" : "交回意见") : data ? data.label : operations[turn.status]
  return <article className="tm-step" data-action={move?.action} id={data ? "evidence-" + data.id : "step-" + turn.step}
    tabIndex={-1}>
    <div className="tm-identity">
      <Avatar color={turn.avatar} size={27} working={active}/>
      <b>{turn.name}</b><span>{label}</span>
      {data && <small>{data.id}</small>}<small>第 {turn.step} 次</small>
    </div>
    {!!turn.job && !data && <details className="tm-code">
      <summary>后台 Python 计算 · {turn.job.state === "queued" ? "已排队" : turn.job.state === "failed" ?
        "计算未完成" : operations[turn.job.state]} · 查看代码</summary>
      <pre><code>{turn.job.code}</code></pre>
    </details>}
    {turn.reason && <p className="iq-revised">{reasons[turn.reason] ?? "答复未通过核对"}
      {!!turn.unverified?.length && "（" + turn.unverified.join("、") + "）"}
      {!!turn.fieldErrors?.length && "（" + turn.fieldErrors.join("、") + "）"}
      {turn.reason === "evidence gap" ? "，已请负责人重新判断下一步。" :
        turn.status === "revise" ? "，已要求修订。" : "，未采纳这次答复。"}
      {turn.duplicateOf && <button className="link" onClick={() => view.jump(turn.duplicateOf!)}>
        查看已有结果 {turn.duplicateOf}</button>}</p>}
    {move?.action === "delegate" && <><h3>{move.task}</h3><p className="iq-small">{move.why}</p></>}
    {move?.action === "call" && (move.why.length > 90
      ? <details className="tm-purpose"><summary>查看成员调用前的说明</summary><p>{move.why}</p></details>
      : <p><span className="iq-small">调用目的　</span><span>{move.why}</span></p>)}
    {data && <>
      <ReviewFlags turn={turn} jump={view.jump}/>
      <ToolOutput data={data} {...view}/>
    </>}
    {move?.action === "report" && <>
      <ReviewFlags turn={turn} jump={view.jump}/>
      <p className="tm-finding">{move.finding}</p><p className="iq-small">{move.limit}</p>
      <TeamCites turn={turn} {...view}/>
    </>}
  </article>
}

export function TeamEvidence({ filter, choose, ...view }: View & {
  filter: string; choose: (id: string) => void
}) {
  const { run } = view
  const actors = run.members?.filter(a => run.turns.some(t => t.actor === a.id))
  const selected = actors?.find(a => a.id === filter)
  return <section className="iq-work tm-work">
    <header>
      <h2>团队查了什么</h2>
      <select aria-label="查看成员行动" value={filter} onChange={e => choose(e.target.value)}>
        <option value="">全部成员</option>
        {actors?.map(a => <option key={a.id} value={a.id}>{a.name} · {a.role}</option>)}
      </select>
    </header>
    {run.turns.map(t => {
      const move = t.answer?.move
      if (selected && t.actor !== selected.id && !(move?.action === "delegate" && move.member === selected.name)) return null
      return <Step key={t.operationId} turn={t} {...view}/>
    })}
    <button className="link" onClick={() => {
      const heading = document.getElementById("team-question")
      heading?.focus({ preventScroll: true })
      heading?.scrollIntoView({ block: "start" })
    }}><ArrowUp size={14}/>回到研究问题</button>
  </section>
}
