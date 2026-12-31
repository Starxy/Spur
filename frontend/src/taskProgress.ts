import { active, goRoom, type Room, type RoomPost } from "./api"

export const isTask = (p: RoomPost) => p.root_id === p.id && ["brief", "assign_task"].includes(p.kind)
export const isReturn = (p: RoomPost) =>
  p.kind === "submit_report" || (p.kind === "submit_result" && p.reply_to === p.root_id)
export const expectedReply = (request: RoomPost) =>
  request.kind === "send_message" ? "答复" : request.files.length ? "复核意见" : "结果"
export const current = (r: Room, p: RoomPost) => p.epoch === r.epoch && r.stage === "active"
export const answered = (room: Room, p: RoomPost) =>
  room.posts.some(x => x.reply_to === p.id && ["decision", "submit_result", "reply_message"].includes(x.kind))
export const finished = (room: Room, root: RoomPost) =>
  !!root.stopped_at || root.epoch !== room.epoch || room.posts.some(p => p.root_id === root.id && isReturn(p))

export function needsDecision(room: Room, p: RoomPost) {
  if (p.kind !== "request_decision") return false
  const root = room.posts.find(r => r.id === p.root_id)
  return !!root && !finished(room, root) && !answered(room, p)
}

export function latestQuestion(room: Room, root: RoomPost) {
  const id = root.project_question?.id
  if (!id || !current(room, root) || room.posts.findLast(p => p.project_question?.id === id)?.id !== root.id) return
  return room.questions.find(q => q.id === id)
}

// Keep the same priority in the overview, the task list and the discussion shortcut.
const priority = { decision: 0, review: 1, attention: 2, judgment: 3, working: 4, history: 5 }

function progress(room: Room, posts: RoomPost[], latest: Map<string, string>) {
  const root = posts[0]
  const last = posts.at(-1)!
  const turns = posts.flatMap(p => p.deliveries)
  const result = posts.find(isReturn)
  const closed = !!result || !!root.stopped_at || root.epoch !== room.epoch
  const requests = closed ? [] : posts.filter(p => p.kind === "request_decision" && !answered(room, p))
  const request = requests.at(-1)
  const issue = posts.find(p => p.deliveries.some(t => t.current && (t.status === "unknown" || t.status === "blocked")))
  const working = turns.find(t => active(t.status))
  const waiting = posts.find(p => p.can_close)
  const plan = root.project_question
  const question = plan && latest.get(plan.id) === root.id ? room.questions.find(q => q.id === plan.id) : undefined
  const group: keyof typeof priority = !current(room, root) ? "history" :
    request ? "decision" : result?.delivery_check?.incomplete ? "review" :
    !closed && (issue || !working) ? "attention" :
    result && question && !question.resolution ? "judgment" : closed ? "history" : "working"
  return { root, posts, last, turns, result, closed, requests, request, issue, working, waiting, group }
}

export type TaskProgress = ReturnType<typeof progress>

export function taskProgress(room: Room) {
  const threads = new Map<string, RoomPost[]>()
  const latest = new Map<string, string>()
  for (const post of room.posts) {
    if (isTask(post)) {
      threads.set(post.id, [post])
      if (post.project_question) latest.set(post.project_question.id, post.id)
    } else threads.get(post.root_id)?.push(post)
  }
  return [...threads.values()].map(posts => progress(room, posts, latest))
    .sort((a, b) => priority[a.group] - priority[b.group] || b.last.seq - a.last.seq)
}

export function openProgress(room: Room, task: TaskProgress) {
  const post = task.request || task.result
  if (post) goRoom(room.id, "reports", post.id)
  else goRoom(room.id, "tasks", task.root.id, (task.issue || task.waiting)?.id)
}

export function taskSections(tasks: TaskProgress[]) {
  return [
    { title: "待处理", items: tasks.filter(t => t.group !== "working" && t.group !== "history") },
    { title: "进行中", items: tasks.filter(t => t.group === "working") },
    { title: "历史委托", items: tasks.filter(t => t.group === "history") },
  ].filter(section => section.items.length)
}
