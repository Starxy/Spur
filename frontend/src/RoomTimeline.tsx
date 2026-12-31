import { Fragment, useLayoutEffect, useMemo, useRef, useState } from "react"
import {
  ArrowDown,
  ArrowRight,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  CircleHelp,
  CircleStop,
  CornerUpLeft,
  FileCheck2,
  List,
  ListChecks,
  MessageSquareText,
  Send,
} from "lucide-react"
import { documentFile, ResultFile } from "./Files"
import { Avatar } from "./Avatar"
import { excerpt } from "./excerpt"
import { Conclusion } from "./QuestionEditor"
import { Answer, Controls, Events, Markdown, ResearcherMessage, RunHistory, useTranscript } from "./Turn"
import { Notebook, ResearchRecords } from "./ResearchLog"
import { commonGrants, ReferencedText } from "./MaterialMentions"
import { Discussions } from "./Discussions"
import { ReportBody } from "./ReportBody"
import { taskOutcome } from "./TaskOutcome"
import { ChangedFiles } from "./RoomDirectory"
import { StudyReview, stances } from "./StudyReview"
import {
  active,
  api,
  canRestoreFocus,
  focusPost as jump,
  goRoom,
  goProjectTask,
  goPost,
  historical,
  labels,
  names,
  problem,
  showTime,
  type Delivery,
  type ProjectQuestion,
  type Room,
  type RoomDraft,
  type RoomPost,
  type TaskTopic,
} from "./api"
import { Confirm, Copy, Dialog, Icon, StatusLabel, type Desk } from "./shared"
import { GroupComposer, Proposal, publicPost, ReviseDialog, source, type Assignment, type GroupDrafts } from "./RoomMessages"
import { answered, current, expectedReply, finished, isReturn, isTask, latestQuestion, needsDecision, openProgress, taskSections, type TaskProgress } from "./taskProgress"
import { GoalHistory } from "./Goals"
import { memoryChanged, MemoryButton, SelectedMemory } from "./Memory"
import { DraftButton, Sources } from "./MemoryDrafts"
import { FollowUp, NumericCheck } from "./ResearchChecks"
import { ReviewAction, ScientificRecord } from "./ScientificRecord"

export type View = { room: Room; desk: Desk; assign: (p: Assignment) => void }
const kinds = {
  brief: "自主委托",
  message: "群消息",
  note: "群公告",
  assign_task: "指派任务",
  send_message: "咨询其他成员",
  reply_message: "答复问题",
  submit_result: "提交结果",
  submit_report: "正式报告",
  request_decision: "请你决定",
  decision: "研究决定",
  follow_up: "补充要求",
  delivery_failure: "未收到正式答复",
  task_closed: "结束等待",
  supervision: "自动提醒",
  reminder: "成员催交",
}

function audience(room: Room, post: RoomPost) {
  if (post.panel_lead) {
    const chair = historical(room, post, post.panel_lead)?.name
    return "独立评议 · " + (post.recipients.length - 1) + " 人评议，" + chair + " 综合"
  }
  if (post.discussion_mode === "auto") {
    const opener = historical(room, post, post.recipients[0])?.name
    return "自主讨论 · " + opener + " 先发言" + (post.stopped_at ? " · 已停止" : "")
  }
  return post.kind === "message"
    ? post.recipients.map((mid) => "@" + historical(room, post, mid)?.name).join("　")
    : kinds[post.kind]
}

function usePostAnchor(anchor?: string) {
  useLayoutEffect(() => {
    if (!anchor) return
    const frame = requestAnimationFrame(() => {
      if (canRestoreFocus()) jump(anchor)
    })
    return () => cancelAnimationFrame(frame)
  }, [anchor])
}

function Quotation({ room, post }: { room: Room; post: RoomPost }) {
  const ref = room.posts.find((p) => p.id === post.quote_post || p.deliveries.some((t) => t.id === post.quote_turn))
  if (!ref) return null
  const text = source(room, { post: ref.id, turn: post.quote_turn || undefined })
  return (
    <button
      className="quote"
      title={text}
      onClick={() => {
        const id = post.quote_turn || ref.id
        if (isReturn(ref)) goRoom(room.id, "reports", ref.id)
        else if (document.getElementById("post-" + ref.id)) jump(id)
        else goPost(room.id, id)
      }}
    >
      <CornerUpLeft size={13} />
      <span className="ellipsis">{text}</span>
    </button>
  )
}

export function GroupFeed({
  room,
  desk,
  assign,
  edit,
  drafts,
  anchor,
  topic,
  work,
  canAssign = true,
}: View & {
  edit: () => void; drafts: GroupDrafts; anchor?: string; topic?: TaskTopic
  canAssign?: boolean; work?: TaskProgress
}) {
  const posts = useMemo(() => room.posts.filter(p => publicPost(p) && (p.topic_id ?? undefined) === topic?.id),
    [room.posts, topic?.id])
  const task = topic && room.questions.find(q => q.id === topic.task_id)
  const people = room.members.filter((p) => !p.disabled)
  const project = room.kind === "project"
  const live = room.stage === "active" && !task?.resolution
  const [quote, setQuote] = useState<RoomDraft["quote"]>()
  const tail = posts.at(-1)
  const [expanded, expand] = useState(false)
  const outcome = useMemo(() => task && !anchor ? taskOutcome(room, task, posts, work) : null,
    [room, task, posts, work, anchor])
  const reading = !!outcome && (!expanded || !tail)
  const { scroller, stick, onScroll, below, latest } = useTranscript(!reading && !!tail)
  const lastChange = posts
    .flatMap((p) => p.deliveries.map((t) => t.updated_at))
    .sort()
    .at(-1)
  useLayoutEffect(() => {
    if (reading && scroller.current) scroller.current.scrollTop = 0
    else if (tail) latest()
  }, [reading])
  useLayoutEffect(() => {
    if (stick.current) latest()
  }, [tail?.id, lastChange, room.epoch])
  usePostAnchor(anchor)
  function toggleDiscussion() {
    expand(reading)
    scroller.current?.focus({ preventScroll: true })
  }
  return (
    <div className="chat">
      {outcome && tail && !reading && (
        <div className="compose-width">
          <button type="button" className="quiet task-fold" onClick={toggleDiscussion}>
            <ArrowRight size={14} />收起讨论
          </button>
        </div>
      )}
      <div
        className="transcript"
        ref={scroller}
        tabIndex={0}
        aria-label={topic ? "任务讨论记录" : "群聊记录"}
        onScroll={onScroll}
      >
        <div className="transcript-width group-feed">
          {reading && <div className="topic-start">
            {outcome}
            {tail && <button type="button" className="quiet task-fold" onClick={toggleDiscussion}>
              <MessageSquareText size={15}/>查看讨论记录
            </button>}
          </div>}
          {!reading && posts.map((p, i) => (
            <Fragment key={p.id}>
              {(i === 0 || posts[i - 1].epoch !== p.epoch) && p.epoch !== room.epoch && (
                <div className="separator">历史讨论，仅供回看</div>
              )}
              {i > 0 && posts[i - 1].epoch !== p.epoch && p.epoch === room.epoch && (
                <div className="separator">已按新安排开始讨论</div>
              )}
              <article id={"post-" + p.id} tabIndex={-1} className="group-post">
                <ResearcherMessage
                  time={p.created_at}
                  to={audience(room, p)}
                  actions={live && current(room, p) && (
                    <>
                      <button className="quiet small" onClick={() => setQuote({ post: p.id })}>
                        <CornerUpLeft size={13} />
                        引用
                      </button>
                      {project && !!people.length && canAssign && !!topic && (
                        <button className="quiet small" onClick={() =>
                          assign({ kind: room.lead_id ? "brief" : "assign_task", quote: { post: p.id } })
                        }>
                          转为委托
                        </button>
                      )}
                    </>
                  )}
                >
                  <Quotation post={p} room={room} />
                  <ReferencedText body={p.body} desk={desk}
                    ids={p.panel_lead ? p.deliveries[0]?.materials ?? [] :
                      commonGrants(room.versions.find((v) => v.revision === p.revision)?.settings.members ?? [])} />
                </ResearcherMessage>
                {p.deliveries.map((t) => (
                  <Answer
                    key={t.id}
                    turn={t}
                    panelRole={p.panel_lead ? p.panel_lead === t.member_id ? "chair" : "reviewer" : undefined}
                    ids={t.materials}
                    changes={<ChangedFiles room={room} turn={t} />}
                    session={t.session}
                    current={live && !!t.current}
                    desk={desk}
                    quote={() => setQuote({ post: p.id, turn: t.id })}
                    commission={
                      project && canAssign
                        ? () =>
                            assign({
                              kind: room.lead_id ? "brief" : "assign_task",
                              quote: { post: p.id, turn: t.id },
                            })
                        : undefined
                    }
                  />
                ))}
              </article>
            </Fragment>
          ))}
          {!reading && tail && tail.epoch !== room.epoch && (
            <div className="restart-note">安排已更新，成员将从新会话开始。旧讨论仅供你回看。</div>
          )}
          {!posts.length && !task && (
            <div className="chat-welcome">
              <div className="faces-line">
                {people.length ? (
                  people.slice(0, 5).map((p) => <Avatar key={p.member_id} color={p.color} size={48} />)
                ) : (
                  <MessageSquareText size={36} />
                )}
              </div>
              <h2>{people.length ? "开始" + (project ? "课题讨论" : "群聊") : "邀请成员一起工作"}</h2>
              <p className="intro">{room.goal || "直接提问，或请成员查阅、修改工作目录里的文件。"}</p>
              {live && (
                <div className="welcome-actions">
                  <button className="secondary" onClick={edit}>
                    {people.length ? "调整分工" : "邀请成员"}
                  </button>
                </div>
              )}
            </div>
          )}
        </div>
      </div>
      {below && !reading && (
        <Icon label="回到最新消息" className="to-bottom" onClick={latest}>
          <ArrowDown size={17} />
        </Icon>
      )}
      {live && (
        <GroupComposer
          key={room.epoch}
          topic={topic}
          room={room}
          desk={desk}
          drafts={drafts}
          quote={quote}
          clear={() => setQuote(undefined)}
          edit={edit}
          latest={() => {
            if (topic) expand(true)
            latest()
          }}
          study={project && room.lead_id && canAssign && (!task?.owner_id || task.owner_id === room.lead_id)
            ? assign : undefined}
        />
      )}
    </div>
  )
}

export function Status({ room, task }: { room: Room; task: TaskProgress }) {
  const { root, turns, result, working, issue, request, waiting } = task
  if (task.group === "judgment") return <span className="warn-text">待确认</span>
  if (result?.delivery_check?.incomplete) return <span className="warn-text">待核对</span>
  if (result?.delivery_check && !result.delivery_check.submitted)
    return <span className="hint">{root.kind === "brief" ? "已汇报" : "已提交"} · 仅文字</span>
  if (result)
    return (
      <span className="success line">
        <CheckCircle2 size={14} />
        {root.kind === "brief" ? "已汇报" : "已提交"}
      </span>
    )
  if (root.stopped_at || root.epoch !== room.epoch) return <span className="hint">已停止</span>
  if (room.stage === "paused") return <span className="hint">已暂停</span>
  if (request) return <span className="warn-text">等你决定</span>
  if (issue) return <span className="warn-text">查看发送状态</span>
  if (working) return <StatusLabel value={working.status} />
  if (waiting) return <span className="warn-text">等待{expectedReply(waiting)}</span>
  return <span className="warn-text">{turns.some((t) => t.status === "failed") ? "执行失败" : "待处理"}</span>
}

export function TaskRow({ room, task, overview = false }: { room: Room; task: TaskProgress; overview?: boolean }) {
  const { root, request, issue, waiting, last } = task
  const focus = request || issue || waiting
  const person = historical(room, focus || root, request?.sender_id || focus?.recipients[0] || root.recipients[0])
  const open = () => overview ? openProgress(room, task) : goRoom(room.id, "tasks", root.id, (task.result || focus)?.id)
  return <button className={"task-row " + (overview ? "recent-task" : "list-row")} onClick={open}>
    <Avatar size={overview ? 30 : 36} color={person?.color} />
    <span className="grow">
      <strong className="line-clamp">{excerpt((request || root).body.slice(0, 240))}</strong>
      <span className="hint">
        <span>{person?.name}{!overview && !request && " · " + stepTitle(focus || root, room)}</span>
        <time dateTime={last.created_at}>{showTime(last.created_at)}</time>
        {memoryChanged(root) && <span className="warn-text">　所用记忆有变化</span>}
      </span>
    </span>
    <span className="task-outcome"><Status room={room} task={task} /></span>
    <ChevronRight size={15} />
  </button>
}

export function TaskList({ room, assign, tasks }: View & { tasks: TaskProgress[] }) {
  return (
    <div className="page-scroll">
      <div className="work-width">
        <div className="line work-title">
          <h2 className="grow">委托记录</h2>
          {room.stage === "active" && room.members.some((m) => !m.disabled) && (
            <button className="secondary" onClick={() => assign({ kind: "assign_task" })}>
              直接指派
            </button>
          )}
        </div>
        {!tasks.length ? (
          <div className="empty-view">
            <ListChecks size={29} />
            <h3>还没有委托</h3>
            <p>交给负责人组织协作，或指定一位成员独立完成。</p>
          </div>
        ) : (
          taskSections(tasks).map(section => <section className="task-section" key={section.title}>
            <h3>{section.title} <span className="count">{section.items.length}</span></h3>
            <div className="list tasks">
              {section.items.map(task => <TaskRow key={task.root.id} room={room} task={task} />)}
            </div>
          </section>)
        )}
      </div>
    </div>
  )
}

const verdict = { verified: "复核通过", changes: "建议修改", uncertain: "尚未核实" }
function stepTitle(post: RoomPost, room: Room) {
  if (post.autonomous) return "自主研究"
  if (post.stance) return "复核意见 · " + stances[post.stance]
  if (post.discussion_id && room.posts.some(p => p.id === post.discussion_id && p.plan_review)) return "方案复核"
  if (post.discussion_id) return post.kind === "send_message" ? "专题会商" : "会商答复"
  if (post.kind === "supervision") return post.reason === "no_report" ? "自动提醒 · 尚缺报告" : "自动提醒 · 尚未收到结果"
  if (post.goal_revision && post.kind === "follow_up") return "目标修订 · 第 " + post.goal_revision + " 版"
  if (post.review) return "复核意见"
  if (post.kind === "assign_task" && post.files.length) return "请其他成员复核"
  return kinds[post.kind]
}

function ReviewLink({ room, review, desk }: { room: Room; review: RoomPost; desk: Desk }) {
  const [open, setOpen] = useState(false)
  const task = room.posts.find((p) => p.id === review.reply_to)
  const isolated = room.posts.find((p) => p.id === review.root_id)?.isolated_review
  const author = historical(room, review, review.sender_id)
  if (!task || !author || !review.review) return null
  const deliveries = room.posts
    .filter((p) => p.root_id === task.root_id)
    .flatMap((p) => p.deliveries)
    .filter(
      (t) =>
        t.member_id === review.sender_id &&
        (task.deliveries.some((a) => a.id === t.id) ||
          t.id === review.source_turn ||
          t.experiments.some((x) => x.task_id === task.id))
    )
  return (
    <>
      <button type="button" className="link small review-details" onClick={() => setOpen(true)}>
        <ListChecks size={15} />
        查看{author.name}的复核记录
      </button>
      {open && (
        <Dialog className="review-dialog" title={author.name + "的复核记录"} close={() => setOpen(false)}>
          <div className="dialog-body">
            <div className="review-receipt">
              <strong className={review.review.verdict === "verified" ? "success" : "warn-text"}>
                {verdict[review.review.verdict]}
              </strong>
              <span className="hint">
                {names[author.runtime]} · {author.model} ·{" "}
                {!review.review.fully_read
                  ? "未完整读取指定文件"
                  : task.files.some(f => documentFile.test(f.name))
                    ? "已读完可提取的文字，未核验图表、版式和公式结果"
                    : "已完整读取指定文件"}
                {isolated && " · 独立会话复核"}
              </span>
              {task.files.map((f) => (
                <span key={f.id} className="hint">
                  {f.name} · {f.sha256.slice(0, 10)}
                </span>
              ))}
            </div>
            <Markdown text={review.body} />
            {deliveries.map((t) => (
              <div className="receipt" key={t.id}>
                <ResearchRecords desk={desk} turn={t} />
                <RunHistory turn={t} />
                <Events desk={desk} session={t.session} turn={t} ids={t.materials} />
              </div>
            ))}
          </div>
          <div className="actions">
            <button className="link" onClick={() => {
              setOpen(false)
              goRoom(room.id, "tasks", task.root_id, task.id)
            }}>
              查看送审要求<ArrowRight size={15} />
            </button>
            <button className="secondary" onClick={() => setOpen(false)}>
              返回报告
            </button>
          </div>
        </Dialog>
      )}
    </>
  )
}

const replayProblem = {
  different: "重新运行后文件有差异",
  missing: "重新运行后未生成或未保存文件",
  failed: "重新运行失败",
  unknown: "尚未确认重新运行的结果",
}

function DeliverySummary({ post, room, summary }: { post: RoomPost; room: Room; summary: boolean }) {
  const check = post.delivery_check
  if (!check) {
    if (!post.expected_files?.length && !post.require_review) return null
    return (
      <div className="delivery-check">
        {!!post.expected_files?.length && <p>约定的文件　{post.expected_files.join("、")}</p>}
        {post.require_review && <p>需要独立文件复核{post.isolated_review && " · 每次送审新开独立会话"}</p>}
      </div>
    )
  }
  if (post.review && !check.replay_issues.length) return null
  const textOnly = !check.submitted && !check.expected_files.length && !check.require_review &&
    !check.review_count && !check.replay_issues.length
  // The report's own limitations appear next to its evidence. Do not imply that a file was due.
  if (textOnly && !check.limited_posts?.some((id) => id !== post.id)) return null
  function taskLink(id: string) {
    const task = room.posts.find((p) => p.id === id)
    if (!task || task.id === task.root_id) return null
    return (
      <button
        className="link small"
        title={task.body}
        onClick={() => summary ? goRoom(room.id, "tasks", post.root_id, id) : jump(id)}
      >
        <CornerUpLeft size={13} />
        <span className="ellipsis">任务 #{task.seq} · {historical(room, task, task.recipients[0])?.name} · {task.body}</span>
      </button>
    )
  }
  const gaps = new Map<string, string[]>()
  for (const gap of check.missing_requirements) {
    gaps.set(gap.task_id, [...(gaps.get(gap.task_id) || []), gap.name])
  }
  return (
    <div className={"delivery-check" + (check.incomplete ? " incomplete" : "")}>
      {!textOnly && !post.review && (
        <strong>{check.submitted ? "已提交 " + check.submitted + " 份文件" : "仅收到文字，未收到正式文件"}</strong>
      )}
      {!textOnly && post.kind === "submit_report" && (!check.require_review || !!check.review_count) && (
        <span> · {check.review_count ? check.review_count + " 份复核意见" : "没有文件复核记录"}</span>
      )}
      {check.expected_files.length > check.missing_files.length && <p>约定的文件　{check.expected_files.join("、")}</p>}
      {Array.from(gaps, ([task, names]) => (
        <p key={task}>缺少文件　{names.join("、")} {taskLink(task)}</p>
      ))}
      {check.require_review && !check.review_count && <p>缺少约定的独立复核意见</p>}
      {!!check.unreviewed_files.length && <p>尚无复核意见　{check.unreviewed_files.join("、")}</p>}
      {!!check.uncertain_files.length && <p>未能核实　{check.uncertain_files.join("、")}</p>}
      {!!check.changes_requested.length && <p>建议修改　{check.changes_requested.join("、")}</p>}
      {check.limited_posts?.filter(id => id !== post.id).map(id => {
        const source = room.posts.find(p => p.id === id)
        return source && <p key={id}>结果仍有局限　
          <button className="link small" onClick={() => summary ? goRoom(room.id, "tasks", post.root_id, id) : jump(id)}>
            <CornerUpLeft size={13} />查看{historical(room, source, source.sender_id)?.name}的说明
          </button>
        </p>
      })}
      {check.replay_issues.map((issue) => (
        <p key={issue.run_id + issue.name}>
          {replayProblem[issue.reason]}　{issue.name} · 运行 {issue.run_id.slice(0, 8)} {taskLink(issue.task_id)}
        </p>
      ))}
    </div>
  )
}

function Evidence({ room, post, desk }: { room: Room; post: RoomPost; desk: Desk }) {
  const thread = room.posts.filter((p) => p.root_id === post.root_id)
  const isolated = thread[0].isolated_review
  const sources =
    post.kind === "submit_report"
      ? thread.filter((p) => p.kind === "submit_result" || p.kind === "submit_report")
      : [post]
  const runs = thread
    .flatMap((p) => p.deliveries)
    .flatMap((t) => t.experiments.map((x) => ({ ...x, member_id: t.member_id, seq: t.seq })))
    .sort((a, b) => a.seq - b.seq)
  if (post.kind === "assign_task" && post.files.length)
    return (
      <div className="review-target">
        <strong>指定复核 {post.files.length} 份{isolated && " · 独立会话"}</strong>
        {post.files.map((f) => {
          const source = thread.find((p) => p.kind === "submit_result" && p.files.some((a) => a.id === f.id))
          return (
            <button className="link small" key={f.id} onClick={() => source && jump(source.id)}>
              {f.name} · {f.sha256.slice(0, 10)}
              <CornerUpLeft size={13} />
            </button>
          )
        })}
      </div>
    )
  const files = sources.flatMap((p) =>
    p.files.map((file) => ({ file, task: thread.find((t) => t.id === p.reply_to), author: historical(room, p, p.sender_id), submitted: p.created_at }))
  )
  if (!files.length) return null
  return (
    <div className="file-evidence">
      <strong>
        {post.kind === "submit_report" ? "本次委托中提交的文件" : "已提交的文件"}　{files.length} 份
      </strong>
      {files.map(({ file, task, author, submitted }) => {
        const checks = thread.filter((p) => p.kind === "assign_task" && p.files.some((a) => a.id === file.id))
        const run = runs.findLast(
          (x) =>
            !x.artifact_id &&
            x.member_id === author?.member_id &&
            (x.finished_at || x.created_at) <= submitted &&
            x.sha256 === file.sha256 &&
            x.script === file.name
        )
        const output = runs.findLast(
          (x) =>
            !x.artifact_id &&
            x.member_id === author?.member_id &&
            (x.finished_at || x.created_at) <= submitted &&
            x.outputs.some((o) => o.name === file.name && o.sha256 === file.sha256)
        )
        return (
          <div className="file-record" key={file.id}>
            <ResultFile file={file} />
            <span className="hint">
              {author?.name} · 版本 {file.sha256.slice(0, 10)}
              {task?.sender_id && " · 任务 #" + task.seq}
              {run && (run.exit_code === null ? " · 尚未确认 Python 执行结果" : " · Python 退出码 " + run.exit_code)}
            </span>
            {output && (
              <span className="hint">
                {output.script} 运行后留存 ·{" "}
                {output.exit_code === null ? "尚未确认执行结果" : "退出码 " + output.exit_code}
              </span>
            )}
            {checks.map((c, index) => {
              const peer = historical(room, c, c.recipients[0])
              const response = thread.find((r) => r.reply_to === c.id && r.review)
              const status = response?.review
                ? verdict[response.review.verdict]
                : !c.failure
                  ? "未收到复核结论"
                  : c.deliveries[0]?.sent_at
                    ? "复核已中止"
                    : "已取消，未发送"
              const replay = runs.findLast(
                (x) =>
                  x.task_id === c.id && (x.artifact_id === file.id || x.comparisons.some((y) => y.id === file.id))
              )
              const comparison = replay?.comparisons.find((y) => y.id === file.id)
              return (
                <span
                  key={c.id}
                  className={"review-label " + (response?.review?.verdict === "verified" ? "success" : "warn-text")}
                >
                  {checks.length > 1 && "第 " + (index + 1) + " 次送审 · "}
                  {peer?.name} · {status}
                  {documentFile.test(file.name) && " · 仅复核提取的文字"}
                  {isolated && " · 独立会话"}
                  {peer?.model === author?.model ? " · 与作者同模型" : ""}
                  {replay && (
                    <span
                      className={
                        replay.exit_code !== 0 || (comparison && comparison.actual !== comparison.expected)
                          ? "warn-text"
                          : ""
                      }
                    >
                      {" · "}
                      {replay.exit_code === null
                        ? "尚未确认重新运行的结果"
                        : replay.exit_code !== 0
                          ? "重新运行的退出码 " + replay.exit_code
                          : !comparison
                            ? "原脚本重新运行，退出码 0"
                            : comparison.actual === comparison.expected
                              ? "重新运行后，文件与原版完全一致"
                              : comparison.actual
                                ? "重新运行后文件有差异"
                                : "重新运行后未生成或未保存文件"}
                    </span>
                  )}
                </span>
              )
            })}
            {!checks.length && <span className="hint">没有文件复核记录</span>}
          </div>
        )
      })}
      {post.kind === "submit_report" &&
        thread.filter((p) => p.review).map((p) => <ReviewLink key={p.id} review={p} room={room} desk={desk} />)}
    </div>
  )
}

function Receipt({ t, desk, room }: { t: Delivery; desk: Desk; room: Room }) {
  const drafts = t.artifacts.filter((f) => !room.posts.some((p) => p.files.some((a) => a.id === f.id)))
  const who = t.session.member
  const last = t.events.at(-1)
  const busy = active(t.status)
  const done = t.status === "done" && !t.error
  return (
    <div className={"receipt" + (done ? " completed" : "")}>
      {!done && <div className="line">
        <Avatar size={20} color={who.color} working={busy} />
        <strong>{who.name}</strong>
        <span className="hint">{names[who.runtime]}</span>
        {t.status === "done" ? <span className="hint">本轮结束</span> : <StatusLabel value={t.status} />}
      </div>}
      {busy && last && <p className="hint">{last.kind === "progress" ? last.detail : last.title}</p>}
      <ResearchRecords desk={desk} turn={t} />
      <RunHistory turn={t} />
      {drafts.length > 0 && (
        <details className="workspace-drafts">
          <summary>工作区还有 {drafts.length} 份文件未提交</summary>
          {drafts.map((f) => (
            <ResultFile file={f} key={f.id} />
          ))}
        </details>
      )}
      {t.error && (
        <div className={problem(t.status) ? "warning note" : "hint"}>
          {t.error}
          {t.status === "unknown" && " 不会自动重发。"}
        </div>
      )}
      {t.status !== "done" && <Controls desk={desk} current={!!t.current} turn={t} session={t.session} />}
      <div className="answer-actions">
        <ChangedFiles room={room} turn={t} />
        <Events desk={desk} session={t.session} turn={t} ids={t.materials} />
        {t.answer && (
          <details className="runtime-answer">
            <summary>查看{t.status === "done" ? "本轮答复" : "已收到的文字"}</summary>
            <Markdown text={t.answer} />
          </details>
        )}
      </div>
    </div>
  )
}

export function Record({
  post,
  root,
  room,
  desk,
  assign,
  summary = false,
  awaitingInput = false,
}: View & { post: RoomPost; root: RoomPost; summary?: boolean; awaitingInput?: boolean }) {
  const sender = historical(room, post, post.sender_id)
  const target = historical(room, post, post.recipients[0])
  const reference = room.posts.find((p) => p.id === post.reply_to)
  const isReport = isReturn(post)
  const next = room.posts.find((p) => p.id === post.continued_by)
  const continued = next && !next.stopped_at && (next.epoch === room.epoch ||
    room.posts.some((p) => p.root_id === next.id && (p.kind === "submit_report" || (p.kind === "submit_result" && p.reply_to === next.id))))
  const question = isReport ? latestQuestion(room, root) : undefined
  // A short request can identify the report without guessing a title from a long or revised brief.
  const showRequestTitle = summary && isReport && !question && root.body.length <= 48 &&
    (root.research_goal?.versions.length ?? 0) <= 1 && excerpt(root.body) === root.body
  const subject = question?.title || (showRequestTitle ? root.body : undefined)
  const independent = root.research_goal?.selection.claim_review
  const reportKind = independent ? "独立科学复核" : post.kind === "submit_result" ? "任务结果" : "正式报告"
  const [deciding, decide] = useState<ProjectQuestion>()
  const resolved = root.project_question && room.questions.some(q => q.id === root.project_question?.id && q.resolution)
  const canContinue = isReport && !independent && !continued && !resolved &&
    room.stage === "active" && room.members.some((p) => !p.disabled)
  const [editing, edit] = useState(false)
  const notice = post.kind === "delivery_failure"
  const system = notice || post.kind === "supervision"
  const closedByMember = post.kind === "task_closed"
  const [closing, close] = useState<{ revision: number; instruction: string }>()
  const noticeId = post.failure?.notice_id
  const check = post.delivery_check
  const need = needsDecision(room, post)
  const decision = post.kind === "request_decision" && room.posts.find((p) => p.kind === "decision" && p.reply_to === post.id)
  const first = post.delivered_with && room.posts.find((p) => p.id === post.delivered_with)
  const shared = post.kind === "reply_message" ? room.posts.filter((p) => p.delivered_with === post.id) : []
  const canAct = current(room, root) && !finished(room, root)
  const canFollow =
    canAct && !independent && target && !post.failure && root.can_follow_up !== false && ["brief", "assign_task", "send_message"].includes(post.kind) &&
    !answered(room, post) && (!sender || post.deliveries.some((t) =>
      t.current && t.sent_at && !["unknown", "stopping"].includes(t.status)
    ))
  return (
    <article
      tabIndex={-1}
      id={"post-" + post.id}
      className={"handoff" + (isReport ? " official" : need || notice ? " question" : "") +
        (check?.incomplete ? " incomplete" : check && !check.submitted ? " text-only" : "")}
    >
      {summary ? <header className="reading-head">
        <h2>{subject || (need ? "待你决定" : post.kind === "request_decision" ? "成员请示" :
          post.kind === "decision" ? "我的决定" : reportKind)}</h2>
        <div className="line">
          {sender ? <Avatar size={30} color={sender.color} /> : <span className="researcher">我</span>}
          {sender && <strong>{sender.name}</strong>}
          {subject && <span className="hint">{reportKind}</span>}
          {isReport && post.epoch !== room.epoch && <span className="hint">上次分工</span>}
          {!sender && target && <span>回复 {target.name}</span>}
          <time dateTime={post.created_at}>{showTime(post.created_at, true)}</time>
          {decision && <span className="hint">已答复</span>}
          {isReport && check?.incomplete && <span className="task-tag attention">待核对</span>}
        </div>
      </header> : <div className="handoff-head">
        {sender ? <Avatar size={31} color={sender.color} /> : <span className="researcher">{system ? "!" : "我"}</span>}
        <div className="grow">
          <div className="line">
            <strong>{system ? "Spur" : sender?.name || "我"}</strong>
            {!closedByMember && (target || sender) && (
              <>
                <ArrowRight size={13} />
                <span>{target?.name || "我"}</span>
              </>
            )}
            <span className="handoff-kind">
              {isReport && <FileCheck2 size={14} />}
              {stepTitle(post, room)}
              {sender && ["assign_task", "send_message"].includes(post.kind) && " #" + post.seq}
            </span>
          </div>
          <time dateTime={post.created_at}>{showTime(post.created_at, true)}</time>
        </div>
      </div>}
      <div className="handoff-content">
        {question?.resolution && <section className="my-conclusion">
          <strong>任务结论</strong><p className="pre">{question.resolution}</p>
        </section>}
        {isReport && <ReportBody desk={desk} room={room} post={post} />}
        <Quotation room={room} post={post} />
        {summary && reference?.kind === "request_decision" && (
          <button className="quote" onClick={() => goRoom(room.id, "reports", reference.id)}>
            <CornerUpLeft size={13} /><span className="ellipsis">{reference.body}</span>
          </button>
        )}
        {reference && !summary && (
          <button className="quote" onClick={() => jump(reference.id)}>
            <CornerUpLeft size={13} />
            <span className="ellipsis">{reference.body}</span>
          </button>
        )}
        {post.review && (
          <div className="review-receipt">
            <strong className={post.review.verdict === "verified" ? "success" : "warn-text"}>
              {verdict[post.review.verdict]}
            </strong>
            <span className="hint">
              {!post.review.fully_read
                ? "没有完整读取记录"
                : reference?.files.some(f => documentFile.test(f.name))
                  ? "已返回全部可提取文字，未核验图表、版式和公式结果"
                  : "已返回全部指定文件的完整正文"} ·{" "}
              {names[sender!.runtime]} · {sender!.model}
              {root.isolated_review && " · 独立会话复核"}
            </span>
          </div>
        )}
        <DeliverySummary post={post} room={room} summary={summary} />
        <NumericCheck post={post} room={room} desk={desk} jump={jump} />
        <ScientificRecord post={post} room={room} desk={desk} />
        {(post.autonomous || post.plan_review || post.plan_report) &&
          <StudyReview room={room} post={post} summary={summary} />}
        {!summary && (post.id === root.id || isReport) && <GoalHistory room={room} root={root} desk={desk} />}
        {(post.id === root.id || (isReport && memoryChanged(root))) && <SelectedMemory root={root} />}
        {isReport && (
          <div className="line report-sources">
            <Discussions room={room} root={root} desk={desk} reveal={jump} />
            <Notebook room={room} root={root.id} desk={desk} />
          </div>
        )}
        {!isReport && (sender ? <Markdown text={post.body} /> : <p className="pre">{post.body}</p>)}
        {post.options && (
          <div className="proposals" role="group" aria-label="成员提出的方案">
            {post.options.map((item) => canAct && need ? (
              <button key={item.label} onClick={() => assign({
                kind: "decision", ref: post, target: sender!.member_id, choice: item.label,
              })}>
                <Proposal item={item} />
                <ChevronRight size={16} />
              </button>
            ) : (
              <div key={item.label} className={decision && decision.choice === item.label ? "selected" : ""}>
                <Proposal item={item} selected={!!decision && decision.choice === item.label} />
              </div>
            ))}
          </div>
        )}
        {post.id === root.id && <FollowUp root={root} room={room} />}
        {post.failure && !notice && !closedByMember && (
          <p className="hint warn-text">
            {post.failure.status === "done" ? "已结束等待" : post.deliveries[0]?.sent_at ? labels[post.failure.status] : "发送前已取消"}，未收到{expectedReply(post)}。
            {noticeId && (
              <button className="link small" onClick={() => jump(noticeId)}>
                查看通知
              </button>
            )}
            {post.files.length > 0 && "重新复核需由负责人再次指定文件。"}
          </p>
        )}
        <Evidence post={post} room={room} desk={desk} />
        {!isReport && (post.id === root.id || need) && <Discussions room={room} root={root} desk={desk} reveal={jump} />}
        {shared.length > 0 && (
          <p className="hint">
            本次一并发送 {shared.length + 1} 份答复，另见
            {shared.map((p) => <button className="link small" key={p.id} onClick={() => jump(p.id)}>
              {historical(room, p, p.sender_id)?.name} #{p.seq}
            </button>)}
          </p>
        )}
        {first && first.deliveries[0] && (
          <button className="link small" onClick={() => jump(first.id)}>
            与 #{first.seq} 一起发送 · {labels[first.deliveries[0].status]} · 查看发送记录 <ChevronRight size={13} />
          </button>
        )}
        {post.deliveries.map((t) => (
          <Receipt t={t} desk={desk} room={room} key={t.id} />
        ))}
        {post.can_close && (
          <p className="hint warn-text">
            尚未收到{expectedReply(post)}。{root.can_follow_up === false && "剩余的发送次数已留给成员答复。"}结束等待后可请{sender?.name}重新安排。
          </p>
        )}
        <div className="line record-actions">
          {question && !question.resolution && (
            <button className={check?.incomplete ? "secondary" : "primary"} onClick={() => decide(question)}>
              <CheckCircle2 size={16} />确认任务完成
            </button>
          )}
          {canContinue && (
            <button className={!question || check?.incomplete ? "primary" : "secondary small"} onClick={() => assign({
              kind: root.kind === "brief" && room.lead_id ? "brief" : "assign_task",
              target: room.members.some((p) => p.member_id === post.sender_id) ? post.sender_id! : undefined,
              report: post,
            })}>
              <ArrowRight size={14} />继续这个问题
            </button>
          )}
          {next && (
            <button className="link small" onClick={() => goRoom(room.id, "tasks", next.id)}>
              查看后续委托
            </button>
          )}
          {isReport && !independent && <ReviewAction post={post} room={room} desk={desk} />}
          {post.id === root.id && canAct && !independent && (
            <button className="link small" onClick={() => edit(true)}>修订目标</button>
          )}
          {editing && <ReviseDialog room={room} root={root} close={() => edit(false)} />}
          {canAct && need && (
            <button
              className={post.options ? "secondary" : "primary"}
              onClick={() => assign({ kind: "decision", ref: post, target: sender!.member_id })}
            >
              <CircleHelp size={14} />
              {post.options ? "另写决定" : "答复并继续"}
            </button>
          )}
          {decision ? (
            <button className="link small" onClick={() => summary ? goRoom(room.id, "reports", decision.id) : jump(decision.id)}>
              查看你的答复 <ChevronRight size={13} />
            </button>
          ) : post.kind === "request_decision" && !need && (
            <span className="hint">已结束</span>
          )}
          {canFollow && (
            <button
              className={post.can_close || awaitingInput ? "primary" : "link small"}
              onClick={() => assign({ kind: "follow_up", ref: post, target: target.member_id })}
            >
              <Send size={13} />
              {post.can_close ? "催交" : "补充要求"}
            </button>
          )}
          {canAct && post.can_close && (
            <button className="quiet small" onClick={() => close({ revision: room.revision, instruction: "" })}>
              <CircleStop size={14} />
              结束等待
            </button>
          )}
          {sender && <Copy value={post.body} label="复制" />}
          {isTask(post) && <MemoryButton room={room} desk={desk} root={root} label="委托记忆" />}
          {(isTask(post) || isReport) && root.project_question && (
            <button className="link small" onClick={() => goProjectTask(room.id, root.project_question!.id)}>
              返回课题任务<ChevronRight size={13} />
            </button>
          )}
          {summary && publicPost(post) && (
            <button className="link small" onClick={() => goPost(room.id, post.id)}>返回群聊<ChevronRight size={13} /></button>
          )}
        </div>
        {!summary && (post.draft || (isReport && room.stage !== "archived")) && <div className="line draft-links">
          <Sources room={room} post={post} desk={desk} />
          <DraftButton room={room} post={post} desk={desk} />
          {isReport && room.stage !== "archived" && <MemoryButton room={room} root={root} source={post} label="记下要点" />}
        </div>}
        {deciding && <Conclusion room={room} question={deciding} close={() => decide(undefined)} />}
        {summary && root.id !== post.id && <footer className="report-context">
          <button className="original-request" aria-label="查看原委托" onClick={() => goRoom(room.id, "tasks", root.id)}>
            <CornerUpLeft size={16} />查看原委托
            {subject !== root.body && <span className="grow ellipsis">{excerpt(root.body.slice(0, 180))}</span>}
            <ChevronRight size={15} />
          </button>
          {isReport && <>
            <GoalHistory room={room} root={root} desk={desk} />
            <Sources room={room} post={post} desk={desk} />
            <div className="line draft-links">
              <DraftButton room={room} post={post} desk={desk} />
              {room.stage !== "archived" && <MemoryButton room={room} root={root} source={post} label="记下要点" />}
            </div>
          </>}
        </footer>}
        {closing && (
          <Confirm
            title={"不再等" + target?.name + "的" + expectedReply(post) + "？"}
            label="结束等待并通知"
            close={() => close(undefined)}
            onConfirm={async () => {
              await api("/rooms/" + room.id + "/posts/" + post.id + "/stop", "POST", closing)
            }}
          >
            <p>只结束这项请求，记录中会注明未收到{expectedReply(post)}。Spur 会通知{sender?.name}继续处理本次委托。</p>
            <label>
              给{sender?.name}的要求（可选）
              <textarea
                rows={3}
                maxLength={1000}
                placeholder="可指定改派给谁，也可要求在报告中说明局限。"
                value={closing.instruction}
                onChange={(e) => close({ ...closing, instruction: e.target.value })}
              />
            </label>
          </Confirm>
        )}
      </div>
    </article>
  )
}

export function TaskDetail({ task, anchor, ...view }: View & { task: TaskProgress; anchor?: string }) {
  const { room } = view
  const [stopping, stop] = useState<number>()
  const { root, posts, turns, closed, request, issue, last, result } = task
  const attention = !closed && (request || issue)
  const scrolling = useRef<HTMLDivElement>(null)
  const stick = useRef(!closed)
  const [below, setBelow] = useState(false)
  // When someone follows work live, keep the steps they were reading in place.
  // Links to the original request still start at the top. The task list anchors the result.
  const [revisiting] = useState(closed)
  const steps = posts.slice(1, -1)
  const compact = revisiting && result === last && steps.length > 0 &&
    !steps.some(p => p.failure || p.can_close || p.delivery_check?.incomplete ||
      (p.review && p.review.verdict !== "verified") || p.deliveries.some(t => t.status !== "done" || t.error))
  const awaitingInput = task.group === "attention" && !issue && !task.waiting
  const record = (post: RoomPost) => <Record key={post.id} {...view} root={root} post={post}
    awaitingInput={awaitingInput && post.id === root.id} />
  function bottom() {
    const el = scrolling.current
    if (el) {
      el.scrollTop = el.scrollHeight
      stick.current = true
      setBelow(false)
    }
  }
  useLayoutEffect(() => {
    if (!stick.current) return
    if (closed && !root.stopped_at) {
      document.getElementById("post-" + last.id)?.scrollIntoView({ block: "start" })
      stick.current = false
    } else bottom()
  }, [last.id, closed, turns.map((t) => t.status).join()])
  usePostAnchor(anchor)
  return (
    <div className="chat">
      <div className="task-head work-width">
        <button className="quiet all-tasks" aria-label="返回全部委托" onClick={() => goRoom(room.id, "tasks")}>
          <List size={16} />全部委托
        </button>
        <div className="line task-state">
          {attention ? <button className="line" aria-label={request ? "查看请示" : "查看发送状态"}
            onClick={() => jump(attention.id)}>
            <Status room={room} task={task} /><ChevronDown size={14} />
          </button> : <Status room={room} task={task} />}
          {!closed && <span className="hint">发送次数 {turns.length} / {room.max_deliveries}</span>}
        </div>
        {!closed && !!root.supervision?.version && (
          <button className="link small" onClick={() => jump(root.id)}>
            {root.supervision.enabled ? "跟进记录" : "跟进已暂停"}
          </button>
        )}
        {issue && request && <button className="link small" onClick={() => jump(issue.id)}>查看发送状态</button>}
        {result && <button className="link small" onClick={() => jump(result.id)}>
          {root.kind === "brief" ? "查看报告" : "查看结果"}
        </button>}
        {!closed && (
          <button className="quiet small" onClick={() => stop(room.revision)}>
            <CircleStop size={15} />
            结束委托
          </button>
        )}
      </div>
      <div
        className="page-scroll task-scroll"
        ref={scrolling}
        tabIndex={0}
        aria-label="委托过程"
        onScroll={(e) => {
          const el = e.currentTarget
          stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80
          setBelow(!stick.current)
        }}
      >
        <div className="work-width">
          {compact ? <>
            {record(root)}
            <details className="task-history">
              <summary>协作过程<span>{steps.length} 条记录</span></summary>
              {steps.map(record)}
            </details>
            {record(last)}
          </> : posts.map(record)}
          {awaitingInput && (
            turns.length >= room.max_deliveries ? <p className="warning note">已达到发送次数上限。请核对已有结果后结束委托。</p> :
              !turns.some(t => t.error) && !root.supervision?.reason &&
                <p className="warning note">尚未收到结果。可以补充要求，请成员继续。</p>
          )}
        </div>
      </div>
      {below && (
        <Icon className="to-bottom" label="查看最新进展" onClick={bottom}>
          <ArrowDown size={17} />
        </Icon>
      )}
      {stopping && (
        <Confirm
          title="结束这项委托？"
          danger
          label="确认结束"
          close={() => stop(undefined)}
          onConfirm={async () => {
            await api("/rooms/" + room.id + "/posts/" + root.id + "/stop", "POST", { revision: stopping })
          }}
        >
          结束后，成员不会再分配新任务或自动跟进。系统会取消排队中的工作，并尝试中断正在进行的任务。已有记录会保留。
        </Confirm>
      )}
    </div>
  )
}
