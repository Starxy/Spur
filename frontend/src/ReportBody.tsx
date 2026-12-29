import { useCallback, useMemo, useState } from "react"
import { CornerUpLeft } from "lucide-react"
import { showTime, type Delivery, type ResearchRun, type Room, type RoomPost } from "./api"
import { ResearchRecords, RunDetail } from "./ResearchLog"
import { Dialog, type Desk } from "./shared"
import { Markdown } from "./Turn"

type Citation = { label: string } & ({ run: ResearchRun } | { reply: RoomPost; work: Delivery })

function citations(room: Room, report: RoomPost) {
  const result = new Map<string, Citation>()
  const prior = room.posts.filter((p) => p.root_id === report.root_id && p.seq < report.seq)
  const turns = prior.flatMap((p) => p.deliveries)
  const author = turns.find((t) => t.id === report.source_turn && t.member_id === report.sender_id)
  if (!author) return result
  function runs(turn: Delivery, source: RoomPost) {
    for (const run of turn.research ?? []) {
      if (run.turn_id !== turn.id || !source.body.includes(run.id) || run.created_at > source.created_at) continue
      const type = run.tool === "search_literature" ? "文献检索" : run.tool === "search_library" ? "资料检索" : "对表记录"
      result.set(run.id, { run, label: turn.session.member.name + " · " + type + " " + run.id.slice(0, 8) })
    }
  }
  for (const t of turns) {
    if (t.session_id === author.session_id && t.seq <= author.seq) runs(t, report)
  }
  // A peer receipt is only a candidate if its author actually cited it in a
  // formal return, delivered to this reporting session before submission.
  for (const p of prior) {
    if (p.kind !== "reply_message" && p.kind !== "submit_result") continue
    const delivery = p.delivered_with ? prior.find((d) => d.id === p.delivered_with) : p
    if (!delivery?.deliveries.some((t) => t.session_id === author.session_id && t.sent_at &&
      (t.id === author.id || (t.seq < author.seq && t.status === "done")))) continue
    const work = turns.find((t) => t.id === p.source_turn && t.member_id === p.sender_id)
    if (!work) continue
    const kind = p.kind === "reply_message" ? "答复" : "交回"
    result.set(p.id, { reply: p, work, label: work.session.member.name + " · " + kind + " #" + p.seq })
    runs(work, p)
  }
  return result
}

export function ReportBody({ room, post, desk }: { room: Room; post: RoomPost; desk: Desk }) {
  const [selected, show] = useState<Citation>()
  const index = useMemo(() => /[a-f0-9]{32}/.test(post.body) ? citations(room, post) : undefined, [room, post])
  const inlineCode = useCallback((value: string) => {
    const source = index?.get(value)
    if (!source) return
    return (
      <button type="button" className="report-citation" title={"原文编号 " + value} onClick={() => show(source)}>
        <CornerUpLeft size={13} />{source.label}
      </button>
    )
  }, [index])
  // Older reports contain bare identifiers. Keep the historical text intact.
  const bare = index && !post.draft ? [...new Set(post.body.match(/(?<![a-f0-9`])[a-f0-9]{32}(?![a-f0-9`])/g))]
    .filter(id => index.has(id)) : []
  return (
    <>
      <Markdown text={post.body} inlineCode={index ? inlineCode : undefined} />
      {!!bare.length && <details className="record-history">
        <summary>正文引用 · {bare.length} 项</summary>
        {bare.map(id => <button type="button" className="link small" key={id} onClick={() => show(index!.get(id))}>
          <CornerUpLeft size={13} />{index!.get(id)!.label}
        </button>)}
      </details>}
      {selected && ("run" in selected ? (
        <RunDetail desk={desk} run={selected.run} close={() => show(undefined)} />
      ) : (
        <Dialog title={selected.label} close={() => show(undefined)} className="drawer research-detail">
          <div className="dialog-body">
            <p className="hint">{showTime(selected.reply.created_at, true)} · 原文编号 {selected.reply.id}</p>
            <ResearchRecords desk={desk} turn={selected.work} />
            <Markdown text={selected.reply.body} />
          </div>
        </Dialog>
      ))}
    </>
  )
}
