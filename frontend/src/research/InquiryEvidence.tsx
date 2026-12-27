import { FileText } from "lucide-react"
import { Avatar } from "./Avatar"
import { assignments, number, tools, type Inquiry, type Observation, type Original, type Selection } from "./inquiry.mts"

type Show = (selection: Selection) => void

export function focusEvidence(id: string) {
  const target = document.getElementById("evidence-" + id)
  const details = target?.closest("details")
  if (details) details.open = true
  target?.focus({ preventScroll: true })
  target?.scrollIntoView({ block: "start" })
}

function Results({ data, source, show, selected }: { data: Observation; source: Original; show: Show; selected?: number[] }) {
  const { query, facts, rows } = data
  const link = (line: number) => <button key={line} className="iq-line" aria-label={source.name + " 第 " + line + " 行"}
    onClick={() => show({ source, line })}>第 {line} 行</button>
  const text = query.tool === "search" || query.tool === "read"
  return <div className="iq-evidence">
    <div className="iq-origin"><FileText size={15}/><button className="link" onClick={() => show({ source })}>{source.name}</button>
      <span>{tools[query.tool]}{query.term && "“" + query.term + "”"}{query.column && " · " + query.column}
        {query.tool === "ratio" && " · " + query.numerator + " 合计 ÷ " + query.denominator + " 合计"}
        {query.groupBy && "（按" + query.groupBy + "）"}</span></div>
    {text ? <>
      {query.tool === "search" && !facts.matches && <p>没有找到“{query.term}”。</p>}
      {rows.map(row => <div key={row.line} className="iq-quote" data-selected={selected?.includes(row.line!)}>
        {link(row.line!)}
        <code>{row.text}{row.truncated && <small>（节选）</small>}</code></div>)}
    </> : query.tool === "compare" ? <>
      <p className="iq-facts"><strong>{facts.pairs}</strong> 对有效记录中，{facts.decreased} 对减少，{facts.increased} 对增加，{facts.unchanged} 对不变。</p>
      {!!facts.pairs && <dl className="iq-means">
        <div><dt>{query.columns?.[0] ?? "前列"}均值</dt><dd>{number(facts.meanBefore)}</dd></div>
        <div><dt>{query.columns?.[1] ?? "后列"}均值</dt><dd>{number(facts.meanAfter)}</dd></div>
        <div><dt>平均变化</dt><dd>{number(facts.meanChange)}</dd></div>
      </dl>}
      <details className="iq-values">
        <summary>查看逐行差值</summary>
        <table><thead><tr><th>原行</th><th>{query.columns?.[0] ?? "前列"}</th><th>{query.columns?.[1] ?? "后列"}</th><th>后减前</th></tr></thead>
          <tbody>{rows.map(row => <tr key={row.line}>
            <td>{link(row.line!)}<small>{row.label}</small></td>
            <td>{row.before}</td><td>{row.after}</td><td>{row.change && row.change > 0 ? "+" : ""}{number(row.change)}</td>
          </tr>)}</tbody></table>
      </details>
    </> : <>
      <p className="iq-facts">共 {facts.total} 条记录，{query.tool !== "count" && !query.groupBy
        ? "整表汇总，未分组。" : "分为 " + facts.groups + " 组。"}{facts.blank !== undefined && "其中 " + facts.blank + " 条为空白。"}</p>
      {rows.map((row, index) => <div key={index} className="iq-aggregate">
        <strong>{row.group === null ? "全部" : row.group || "空白"}{row.truncated && "…"}</strong>
        <span>{row.count} 条{query.tool === "summarize" && "有效，平均 " + number(row.mean) + "，合计 " + number(row.sum) +
          "，最小 " + number(row.min) + "，最大 " + number(row.max)}
          {query.tool === "ratio" && (row.percent == null ? "有效，无法计算占比" :
            "有效，" + query.numerator + "平均 " + number(row.mean) + "。占比 " +
            number(row.numeratorSum) + " ÷ " + number(row.denominatorSum) + " = " + number(row.percent) + "%")}</span>
        {!!row.lines?.length && <details><summary>查看来源</summary>{row.lines.map(link)}
          {row.count! > row.lines.length && <small>仅列前 {row.lines.length} 行</small>}</details>}
      </div>)}
    </>}
    {!!facts.skipped && <div className="iq-skipped">{facts.skipped} 行{query.tool === "ratio" ?
      "有无效数值或分母不大于零" : "没有可用数值"}，未计入。{facts.skippedLines?.map(link)}
      {facts.skipped > (facts.skippedLines?.length ?? 0) && "等"}</div>}
    {!!data.omitted && <p className="iq-small">还有 {data.omitted} 项未展开。可点文件名查看原件。</p>}
  </div>
}

export function Evidence({ run, show }: { run: Inquiry; show: Show }) {
  const items = assignments(run)
  if (!items.length) return null
  return <section className="iq-work">
    <h2>团队查了什么</h2>
    {items.map(({ member, evidence, question, source, why, revision }, i) =>
      <article key={evidence.id} tabIndex={-1} id={"evidence-" + evidence.id}>
        {revision && <p className="iq-revised">{revision}，{run.turns[0].name}调整了查询。</p>}
        {why && <p className="iq-why">{why}</p>}
        <div className="iq-task">
          <span>{i + 1}</span><h3>{question}</h3>
        </div>
        <Results data={evidence} source={source} show={show} selected={member?.answer?.lines}/>
        {member && <div className="iq-member">
          <Avatar color={member.avatar} size={26} working={["running", "queued"].includes(member.status)}/>
            <div><b>{member.name}</b><span>{member.role} · 成员意见</span>
            {member.answer?.limit ? <>
              <p>{member.answer.finding ?? "选取了第 " + member.answer.lines!.join("、") + " 行作为依据。"}</p>
              <p className="iq-small">{member.answer.limit}</p>
            </> : <p className="iq-small">{["running", "queued"].includes(member.status) ? "正在查看工具结果…" : "本项尚未交回意见。"}</p>}
          </div>
        </div>}
      </article>)}
  </section>
}

export function References({ run, show }: { run: Inquiry; show: Show }) {
  const cited = run.turns.at(-1)?.answer?.cites ?? []
  const items = assignments(run).filter(item => cited.includes(item.evidence.id))
  const selected = items.flatMap(({ source, member, evidence }) =>
    evidence.rows.filter(row => member?.answer?.lines?.includes(row.line!))
      .map(row => ({ source, row })))
  return <>
    {selected.slice(0, 3).map(({ source, row }, index) =>
      <button key={index} className="iq-proof" onClick={() => show({ source, line: row.line })}>
        <small>{source.name} · 第 {row.line} 行</small>
        <span>{row.text}{row.truncated && "…"}</span>
      </button>)}
    <div className="iq-cites">依据
    {items.map(({ assignee, evidence, source }) =>
      <button className="link" key={evidence.id} onClick={() => focusEvidence(evidence.id)}>
        {assignee} · {source.name} · {tools[evidence.query.tool]}</button>)}
    </div>
  </>
}
