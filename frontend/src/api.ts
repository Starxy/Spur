import { useRef, useState } from "react"
import { QueryClient } from "@tanstack/react-query"

export const colors = ["jade", "gold", "sky", "indigo", "rose", "plum", "clay", "leaf"] as const
export type Color = (typeof colors)[number]
export type Runtime = "codex" | "agy"
export type Mode = "off" | "read" | "write"
export const skillLimit = 24
export type WorkPlan = {
  terminal: Mode
  environment: "standard" | "python"
  skills: string[]
  tools: string[]
}
export const emptyPlan: WorkPlan = { terminal: "off", environment: "standard", skills: [], tools: [] }
export function plan({ terminal, environment, skills, tools }: WorkPlan): WorkPlan {
  return { terminal, environment, skills, tools }
}
export type Skill = {
  id: string
  name: string
  family: string
  version: number
  description: string
  sha256: string
  created_at: string
  file_count?: number
  reference_count?: number
  script_count?: number
  asset_count?: number
  slug?: string
  starter?: string
  category?: "research"
  notes?: string[]
  explicit_only?: boolean
  default_prompt?: string
  display_name?: string
  short_description?: string
  related_slugs?: string[]
  required_slugs?: string[]
  required_ids?: string[]
  upstream?: string
}
// A local display-name takes precedence. Codex labels never change the stored
// name, version family, or the command inserted into a message.
export function skillTitle(s: Pick<Skill, "name" | "slug" | "display_name">) {
  return s.name === s.slug && s.display_name ? s.display_name : s.name
}

export function selectSkill(available: Skill[], selected: string[], skill: Skill) {
  const current = available.filter(s => selected.includes(s.id))
  const ids = new Set(selected.filter(id => !current.some(s => s.id === id && s.family === skill.family)))
  ids.add(skill.id)
  for (const [index, slug] of (skill.required_slugs ?? []).entries()) {
    const previous = current.find(s => s.slug === slug)
    // A freshly published method may not have reached the editor's snapshot yet.
    const savedId = skill.required_ids?.[index]
    const required = previous || available.find(s => s.slug === slug)
    if (previous && !previous.starter) return { error: "已选择个人版本 $" + slug + "，请先核对并切换到原版。" }
    const id = previous?.id ?? savedId ?? (required?.starter ? required.id : undefined)
    if (!id) return { error: "请先添加或授权原版 $" + slug + "。" }
    ids.add(id)
  }
  if (ids.size > skillLimit) return { error: "连同依赖最多可选 " + skillLimit + " 项，请先调整已选技能。" }
  return { ids: [...ids].sort() }
}
export type MCPServer = {
  id: string
  label: string
  enabled: boolean
  transport: "http" | "stdio"
  endpoint: string
  checked_at: string
  tools: { name: string; description: string; read_only: boolean }[]
}
export type Tool = {
  id: string
  label: string
  description: string
  destination?: string
  revoked?: boolean
}
export type Setup = WorkPlan & {
  name: string
  bio?: string
  role: string
  color: Color
  runtime: Runtime
  model: string
  instructions: string
}
export type Member = Setup & {
  id: string
  revision: number
  disabled: number
  created_at: string
  updated_at: string
}
export type Engine = Pick<Setup, "runtime" | "model">
export type TurnEngine = Engine & { effort?: string }
export type EngineChoices = Record<string, TurnEngine | null>
export type Check = {
  state: "checking" | "ready" | "missing" | "login" | "no_models" | "error"
  suggested?: string
  personal_signed_in?: boolean
  checking_tools?: boolean
  models: { id: string; name: string; default: boolean; effort?: string | null; efforts?: string[] }[]
  terminal: Mode[]
  terminal_error?: string
  python?: boolean
  python_error?: string
  checking: boolean
  version?: string
  error: string
  checked_at?: string
}
export const names = { codex: "Codex", agy: "Antigravity" }
export const providers: Runtime[] = ["codex", "agy"]

export function suggestedModel(check: Check) {
  if (check.checking || check.error) return ""
  return check.models.find(m => m.id === check.suggested)?.id || check.models.find(m => m.default)?.id || ""
}

export function defaultRuntime(data: Workbench): Runtime {
  return providers.find(name => {
    const check = data.runtimes[name]
    return !check.checking && !check.error && check.models.length > 0
  }) || "codex"
}

export function modelLabel(m: TurnEngine, data: Workbench) {
  const effort = m.effort || data.runtimes[m.runtime].models.find((o) => o.id === m.model)?.effort
  return effort ? m.model + " · " + effort : m.model
}
export function forTurn<T extends WorkPlan & Engine>(member: T, choice?: TurnEngine | null) {
  const active = { ...member, ...choice }
  // Restricted terminal grants apply to Codex only, including after a model switch.
  if (active.runtime === "agy") active.terminal = "off"
  return active
}
export const modes = { off: "终端关闭", read: "终端只读", write: "仅可写入 outputs" }
export const labels = {
  queued: "排队中",
  preparing: "准备中",
  sending: "正在发送",
  running: "工作中",
  stopping: "正在中断",
  done: "已答复",
  failed: "未完成",
  blocked: "尚未发送",
  unknown: "未确认送达",
  cancelled: "已中断",
  closed: "已结束跟进",
}
export type Status = keyof typeof labels
export type StoredFile = { id: string; name: string; size: number; sha256: string }
export type Material = StoredFile & { created_at: string }
export type Chat = {
  id: string
  member_id: string
  title: string
  revision: number
  session_id: string
  created_at: string
  updated_at: string
}
export type Summary = Chat & { status: Status | null; material_count: number; queued: number; preview?: string | null }
export type Workbench = {
  role_templates: Pick<Setup, "name" | "role" | "color" | "instructions" | "skills" | "tools">[]
  setup_required: boolean
  skills: Skill[]
  servers: MCPServer[]
  tools: Tool[]
  members: Member[]
  chats: Summary[]
  rooms: RoomSummary[]
  materials: Material[]
  runtimes: Record<Runtime, Check>
}
export type Session = {
  id: string
  member: Member
  reason: string
  connected: number
  actual_model: string | null
  created_at: string
}
export type Access = {
  revision: number
  session_id: string
  materials: string[]
  reason: string
  created_at: string
}
export type Attempt = {
  id: number
  claimed_at: string
  ended_at: string | null
  sent_at: string | null
  outcome: Status | null
  runtime_version: string | null
  actual_model: string | null
  effort: string | null
  method: string | null
  role_sha256: string | null
  prompt_sha256: string | null
  usage: { totalTokens?: number } | null
  scope: {
    native_tools?: boolean
    shared_cwd?: boolean
    servers?: {id: string; label: string; tools: string[]}[]
    runtime: Runtime
    directory?: { id: string; access: "read" | "write" }
    tools: string[]
    materials: { id: string; sha256: string }[]
    library?: { id: string; sha256: string }[]
    skills: { id: string; sha256: string; version: number }[]
    epoch?: number
    goal_revision: number | null
    source_report_id: string | null
    references: { id: string; sha256: string }[]
    discussion_replies?: string[]
    panel_role?: "reviewer" | "chair"
    opinions?: {turn_id: string; sha256: string | null}[]
    memories?: (VersionRef & { scope: MemoryScope })[]
    study?: {
      role: "investigator" | "reviewer" | "lead"
      step?: "assign" | "choose" | "waiting" | "discuss" | "report" | "limited"
      basis?: string[]
      opinions?: string[]
      message_id?: string
      rounds?: number
      signals?: string[]
      limits?: string[]
    }
  }
}
export type ResearchRun = {
  id: string
  turn_id: string
  tool: "search_literature" | "inspect_tables" | "search_library"
  summary: string
  sha256: string
  created_at: string
}
export type Finding = {
  id: string
  turn_id: string
  kind: "finding" | "counterexample" | "negative" | "gap"
  body: string
  limits: string
  next_step: string
  created_at: string
  source:
    | ({ type: "research"; hit?: number } & Omit<ResearchRun, "created_at">)
    | { type: "material"; id: string; name: string; sha256: string; start: number; excerpt: string }
    | { type: "experiment"; id: string; turn_id: string; script: string; sha256: string; error: string | null; exit_code: number | null }
    | null
}
export type Turn = {
  author?: Pick<Member, "name" | "color" | "role" | "revision"> & WorkPlan
  engine?: TurnEngine
  native_tools: boolean
  id: string
  seq: number
  session_id: string
  revision: number
  body: string
  quote_id: string | null
  status: Status
  answer: string
  attempts?: Attempt[]
  research?: ResearchRun[]
  findings?: Finding[]
  error: string
  sent_at: string | null
  created_at: string
  updated_at: string
  events: {
    id: number
    kind: string
    title: string
    detail: string
    material_id: string | null
    created_at: string
  }[]
  artifacts: StoredFile[]
  experiments: {
    id: string
    turn_id: string
    script: string
    sha256: string
    duration_ms: number | null
    finished_at: string | null
    task_id: string | null
    artifact_id: string | null
    comparisons: { id: string; name: string; expected: string; actual: string | null }[]
    outputs: { name: string; sha256: string }[]
    skipped: boolean
    exit_code: number | null
    created_at: string
  }[]
}
export type Conversation = Chat & {
  direct: WorkPlan
  engine?: TurnEngine | null
  member: Member
  sessions: Session[]
  turns: Turn[]
  access: Access[]
  materials: string[]
}
export type Post = { id: string; revision: number; body: string; quote_id?: string; engine?: TurnEngine | null; native_tools: true }
export type Draft = { body: string; quote?: string; unsure?: Post; engine?: TurnEngine | null }
export type Kind = "project" | "group"
export type Stage = "active" | "paused" | "archived"
export type Participant = WorkPlan &
  Pick<Member, "name" | "revision" | "role" | "runtime" | "color" | "model" | "disabled"> & {
    member_id: string
    duty: string
    materials: string[]
    library?: string[]
    engine?: Engine | null
    can_ask: boolean
  }
export type RoomConfig = {
  title: string
  kind: Kind
  goal: string
  stage: Stage
  lead_id: string | null
}
export type RoomInfo = RoomConfig & {
  id: string
  revision: number
  epoch: number
  created_at: string
  updated_at: string
}
export type RoomSummary = RoomInfo & {
  question_count: number
  resolved_count: number
  preview?: string | null
  member_ids: string[]
  active: number
  pending: number
  issues: number
  review_needed: number
  decisions: number
  reports: number
  results: number
  working: string[]
  latest: string
}
export type Delivery = Turn & { changed_files: number; member_id: string; session: Session; materials: string[]; current: number }
export type PostKind =
  | "message"
  | "brief"
  | "note"
  | "assign_task"
  | "send_message"
  | "reply_message"
  | "submit_result"
  | "submit_report"
  | "request_decision"
  | "decision"
  | "follow_up"
  | "delivery_failure"
  | "task_closed"
  | "supervision"
  | "reminder"
export type Supervision = {
  enabled: boolean
  version: number
  used: number
  limit: number
  goal_used: number
  goal_limit: number
  remaining: number
  status: "ended" | "paused" | "receipt" | "decision" | "working" | "manual" | "budget" | "no_progress" | "ready"
  subject?: string
  recipient?: string
  reason?: "missing_return" | "no_report"
}
export type EvidenceSource = { kind: "artifact" | "material"; id: string; name: string; sha256: string }
export type Assessment = "supports" | "partial" | "contradicts" | "insufficient"
type Hypothesis = {
  label: string
  statement: string
  alternative: string
  test: string
  status: "open" | "strengthened" | "weakened" | "revised" | "rejected"
  reason: string
}
type ClaimText = { label: string; statement: string }
type Conditions = { population: string; comparison: string }
type Basis = Conditions & {
  source: {
    kind: "material" | "experiment" | "post"
    id: string
    name?: string
    sha256: string
    start: number
    line: number
    turn_id?: string
    script_sha256?: string
  }
  study: string
  version: string
  doi?: string
  relation: Exclude<Assessment, "insufficient"> | "context"
  quote: string
  reason: string
  differences: string[]
}
type Claim = ClaimText & Conditions & {
  hypothesis: string
  basis: Basis[]
  depends_on: EvidenceSource[]
  limits: string
  change: string
  previous_report?: string
  needs_review: boolean
}
type PendingClaim = ClaimText & { report?: string; changes: { id?: string; via?: string; reason: string }[] }
export type SciencePreview = {
  hypotheses: Hypothesis[]
  claims: (PendingClaim & Conditions & { limits: string; needs_review: boolean })[]
  pending?: PendingClaim[]
}
type ClaimReview = { source_report_id: string; source_sha256: string; statement: string; materials: string[]; python: boolean }
type Measurement = { label: string; value: string; unit: string }
export type ReportEvidence = {
  science?: { hypotheses?: Hypothesis[]; claims?: Claim[]; pending?: PendingClaim[]; assessment?: Assessment }
  status: "limited" | "partial" | "unchecked"
  facts: (Measurement & {
    source: EvidenceSource
    dependencies: EvidenceSource[]
    version_note?: string
    column: string
    rows: number[]
    file_lines?: [number, number]
    count?: number
    digits?: number
    precise_values?: string[]
    op: "cell" | "sum" | "min" | "max" | "mean" | "count"
    via?: string
    choice?: string
    other_returns?: { via: string; value: string; unit: string }[]
    inherited_from?: string
  })[]
  corrections: { label: string; reported: string; value: string; corrected: boolean }[]
  limitations: string
  needs_recheck: string[]
  resolutions: { objection_id: string; review_id: string; reason: string }[]
}
export type DeliveryCheck = {
  expected_files: string[]
  require_review: boolean
  submitted: number
  review_count: number
  missing_files: string[]
  missing_requirements: { task_id: string; name: string }[]
  replay_issues: {
    task_id: string
    run_id: string
    name: string
    reason: "different" | "missing" | "failed" | "unknown"
  }[]
  unreviewed_files: string[]
  uncertain_files: string[]
  changes_requested: string[]
  limited_posts?: string[]
  incomplete: boolean
}
export type ResearchGoal = { question: string; criteria: string; scope: string; stop_when: string }
export type GoalVersion = ResearchGoal & {
  revision: number
  reason: string
  post_id: string
  owner_id: string
  created_at: string
}
export type Carry = { report: boolean; notes: string[]; files: string[]; material_refs: string[] }
export type Continuation = Carry & { source_report_id: string; preview_sha256: string }
export type Preview = {
  preview_sha256: string
  source_report_id: string
  recipient: string
  goal_revision: number
  goal_follow_ups_used: number
  goal: ResearchGoal | null
  restriction: string
  report: {
    body: string
    created_at: string
    sha256: string
    delivery_check: DeliveryCheck
    limitations?: string
    needs_recheck?: string[]
    values?: (Measurement & { needs_recheck: boolean })[]
    science?: SciencePreview
  } | null
  notes: { id: string; body: string; kind: string; verdict: string | null; created_at: string }[]
  files: StoredFile[]
  materials: string[]
  material_refs: { id: string; name: string; sha256: string; added: number }[]
}
export type DecisionOption = { label: string; impact: string; recommended: boolean }
export type VersionRef = { id: string; version: number }
export type ProjectQuestion = VersionRef & {
  room_id: string
  title: string
  owner_id: string | null
  prompt: string
  blocker: string
  resolution: string
  updated_at: string
}
export type ReplyMode = "named" | "auto"
export type TaskTopic = {
  discussion_mode: ReplyMode
  id: string
  task_id: string
  title: string
  engines: EngineChoices
}
export type MemoryScope = "team" | "project" | "question"
export type MemoryNote = VersionRef & {
  scope: MemoryScope
  room_id: string | null
  root_id: string | null
  question_id: string | null
  source_post: string | null
  retired: boolean
  outdated: boolean
  body: string
  created_at: string
}
export type DraftSource = {
  id: string
  kind: "post" | "research" | "finding" | "experiment"
  relation: "cited" | "received" | "activity"
  sha256: string
  turn_id: string
}
export type MemoryDraft = {
  body: string
  version: number
  mode: "takeaway" | "excerpt"
  state: "pending" | "accepted" | "dismissed"
  post_sha256: string
  sources: DraftSource[]
  reviewed_at: string | null
  note_id: string | null
  changed: boolean
}
export type StudySignal = {
  kind: "conflict" | "limit" | "untraced" | "objection" | "combine" | "updated"
  label?: string
  via: string[]
}
export type RoomPost = {
  panel_lead?: string | null
  discussion_mode: ReplyMode
  topic_id: string | null
  autonomous?: boolean
  plan_review?: { revision: number; reason: string; basis: string[]; signals: StudySignal[] }
  stance?: "support" | "revise" | "uncertain"
  plan_report?: {
    actions: { reply_id: string; action: "change" | "keep" | "open"; reason: string }[]
    signals: StudySignal[]
    limits: string[]
  }
  draft?: MemoryDraft
  project_question?: VersionRef
  memories?: (MemoryNote & { latest_version: number; now_retired: boolean })[]
  discussion_id?: string
  delivered_with?: string
  options?: DecisionOption[]
  choice?: string
  id: string
  seq: number
  kind: PostKind
  body: string
  revision: number
  epoch: number
  root_id: string
  sender_id: string | null
  source_turn: string | null
  reply_to: string | null
  quote_turn: string | null
  quote_post: string | null
  recipients: string[]
  stopped_at: string | null
  created_at: string
  deliveries: Delivery[]
  files: StoredFile[]
  review: { verdict: "verified" | "changes" | "uncertain"; fully_read: number } | null
  failure?: { task_id: string; notice_id: string | null; status: Status }
  expected_files?: string[]
  require_review?: boolean
  isolated_review?: boolean
  can_close?: boolean
  can_follow_up?: boolean
  delivery_check?: DeliveryCheck
  supervision?: Supervision
  evidence?: ReportEvidence
  affected_claims?: string[]
  reason?: "missing_return" | "no_report" | "remind"
  continued_by?: string
  goal_revision?: number
  research_goal?: {
    id: string
    source_report_id: string | null
    versions: GoalVersion[]
    selection: Partial<Carry> & { claim_review?: ClaimReview }
  }
}
export type RoomDirectory = { id: string; path: string; access: "read" | "write"; managed: boolean; desktop_only?: false }
export type Room = RoomInfo & {
  discussion_mode: ReplyMode
  engines?: EngineChoices
  directory?: RoomDirectory | { desktop_only: true } | null
  questions: ProjectQuestion[]
  topics: TaskTopic[]
  members: Participant[]
  posts: RoomPost[]
  max_deliveries: number
  supervision_limits: { commission: number; goal: number }
  review_issue: string
  review_formats: string[]
  versions: {
    revision: number
    epoch: number
    created_at: string
    reason: string
    settings: RoomConfig & { members: Participant[] }
  }[]
}
export type NewPost = {
  panel?: boolean
  discussion_mode?: ReplyMode
  topic_id?: string
  engines?: EngineChoices
  native_tools?: true
  id: string
  kind: PostKind
  revision: number
  body: string
  recipients: string[]
  quote_post?: string
  quote_turn?: string
  reply_to?: string
  choice?: string
  expected_files?: string[]
  require_review?: boolean
  isolated_review?: boolean
  supervise?: boolean
  autonomous?: boolean
  goal?: ResearchGoal
  continuation?: Continuation
  project_question?: VersionRef
  memories?: VersionRef[]
}
export type RoomDraft = {
  panelRecipients?: string[]
  sending?: Promise<void>
  mode?: ReplyMode
  opener?: string
  engines?: EngineChoices
  kind: "note" | "message" | "decision"
  body: string
  recipients: string[]
  quote?: { post: string; turn?: string }
  unsure?: NewPost
}
export type RoomTab = "tasks" | "reports" | "discussion"
export type Page = "home" | "resources" | "members" | "materials" | "work" | "person" | "chat" | "rooms" | "room"
export type Route = {
  page: Page; id?: string; tab?: RoomTab; task?: string; post?: string; question?: string
  plan?: string; topic?: string
}

export const running = (status?: Status | null) =>
  !!status && ["preparing", "sending", "running", "stopping"].includes(status)
export const active = (status?: Status | null) => status === "queued" || running(status)
export const memberWorking = (data: Workbench, id: string) =>
  data.chats.some((c) => c.member_id === id && running(c.status)) || data.rooms.some((r) => r.working.includes(id))
export const problem = (status?: Status | null) =>
  status === "blocked" || status === "unknown" || status === "failed"
export const client = new QueryClient({
  defaultOptions: { queries: { retry: 1, staleTime: 0, refetchOnWindowFocus: true } },
})
export function refresh() {
  return client.invalidateQueries()
}

export class ApiError extends Error {
  constructor(
    public status: number,
    text: string
  ) {
    super(text)
  }
}
async function request(url: string, init?: RequestInit) {
  let response: Response
  try {
    response = await fetch("/api" + url, { ...init, headers: { "X-Spur-Client": "v2", ...init?.headers } })
  } catch {
    throw new ApiError(0, "暂时无法连接本机后台，请检查 V2 是否正在运行。")
  }
  if (!response.ok) {
    const error = await response.json().catch(() => null)
    throw new ApiError(response.status, error?.message || "操作未完成，请稍后重试。")
  }
  return response
}

export async function api<T>(url: string, method = "GET", data?: unknown): Promise<T> {
  const result = await request(url, {
    method,
    headers: { "Content-Type": "application/json" },
    body: data === undefined ? undefined : JSON.stringify(data),
  })
  return result.json()
}

export async function upload(file: File): Promise<Material> {
  if (file.size > 8 * 1024 * 1024) throw new Error("每份材料最多 8 MiB。")
  const res = await request("/materials", {
    method: "POST",
    body: file,
    headers: { "X-Spur-Filename": encodeURIComponent(file.name) },
  })
  return res.json()
}

export async function fileBlob(key: string, origin: "materials" | "artifacts") {
  return (await request("/" + origin + "/" + key + "/file")).blob()
}

export async function exportPackage(skill: Skill) {
  const file = await (await request("/skills/" + skill.id + "/archive")).blob()
  const link = document.createElement("a")
  link.href = URL.createObjectURL(file)
  link.download = (skill.slug || "skill") + "-v" + skill.version + ".zip"
  link.click()
  setTimeout(() => URL.revokeObjectURL(link.href), 10000)
}

export function useAction() {
  const guard = useRef(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  async function run<T>(fn: () => Promise<T>, after?: (value: T) => void) {
    if (guard.current) return
    guard.current = true
    setBusy(true)
    setError("")
    try {
      const result = await fn()
      await refresh()
      after?.(result)
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) void refresh()
      setError(e instanceof Error ? e.message : "操作未完成，请重试。")
    } finally {
      guard.current = false
      setBusy(false)
    }
  }
  return { busy, error, run, setError }
}

export function navigate(page: Page, id?: string) {
  location.hash = page + (id ? "/" + id : "")
}
export function returnToHome() {
  if (history.state?.homeSteps) history.go(-history.state.homeSteps)
  else navigate("home")
}
export const recordId = () => crypto.randomUUID().replaceAll("-", "")
export function goChat(id: string) {
  navigate("chat", id)
}
export function readRoute(): Route {
  const [page, id, tab, task, anchor] = location.hash.slice(1).split("/")
  if (page === "room" && /^[a-f0-9]{32}$/.test(id))
    return {
      page,
      id,
      tab: tab === "tasks" || tab === "reports" ? tab : tab === "discussion" || tab === "post" ? "discussion" : undefined,
      task: tab === "tasks" && /^[a-f0-9]{32}$/.test(task) ? task : undefined,
      question: tab === "question" && /^[a-f0-9]{32}$/.test(task) ? task : undefined,
      plan: tab === "plan" && /^[a-f0-9]{32}$/.test(task) ? task : undefined,
      topic: tab === "plan" && /^[a-f0-9]{32}$/.test(anchor) ? anchor : undefined,
      post: (tab === "post" || tab === "reports") && /^[a-f0-9]{32}$/.test(task) ? task
        : tab === "tasks" && /^[a-f0-9]{32}$/.test(anchor) ? anchor : undefined,
    }
  if (page === "chat" && /^[a-f0-9]{32}$/.test(id))
    return { page, id, post: tab === "turn" && /^[a-f0-9]{32}$/.test(task) ? task : undefined }
  if (page === "person" && /^[a-f0-9]{32}$/.test(id)) return { page, id }
  if (page === "home" || page === "resources" || page === "materials" || page === "work" || page === "rooms") return { page }
  return { page: "members" }
}

export function workHref(item: {
  id: string
  kind: string | null
  room_id?: string | null
  root_id?: string | null
  chat_id?: string | null
}) {
  if (!item.room_id) return "#chat/" + item.chat_id + "/turn/" + item.id
  const room = "#room/" + item.room_id
  if (item.kind === "task") return room + "/plan/" + item.id
  if (item.kind === "message") return room + "/post/" + item.id
  return room + "/tasks/" + item.root_id + "/" + item.id
}

export function historical(room: Room, p: RoomPost, id?: string | null) {
  const root = p.root_id === p.id ? p : room.posts.find(item => item.id === p.root_id)
  return room.versions.find((v) => v.revision === (root?.revision ?? p.revision))?.settings.members.find((m) => m.member_id === id)
}

// Route changes focus <main> first. A reader may have already moved on to a
// control by the time an anchor or a saved position can be restored.
export function canRestoreFocus() {
  return !document.activeElement || document.activeElement.matches("body, main")
}

export function focusPost(id: string) {
  const target = document.getElementById("answer-" + id) || document.getElementById("post-" + id)
  if (target) {
    const history = target.closest<HTMLDetailsElement>("details.task-history")
    if (history) history.open = true
    target.focus({ preventScroll: true })
    target.scrollIntoView({ block: target.offsetHeight > window.innerHeight / 2 ? "start" : "center" })
  }
}

function openRecord(hash: string, anchor?: string) {
  // A source can point back to the same URL. Wait until the modal has closed,
  // since there will be no hashchange to trigger focus restoration.
  if (anchor && location.hash === "#" + hash) requestAnimationFrame(() => focusPost(anchor))
  else location.hash = hash
}

export function goRoom(id: string, tab?: RoomTab, task?: string, anchor?: string) {
  openRecord("room/" + id + (tab ? "/" + tab : "") + (task ? "/" + task : "") + (anchor ? "/" + anchor : ""), anchor)
}

export function goPost(room: string, id: string) {
  openRecord("room/" + room + "/post/" + id, id)
}

export function goProjectTask(room: string, task: string, topic?: string) {
  openRecord("room/" + room + "/plan/" + task + (topic ? "/" + topic : ""))
}

export function newChat(id: string) {
  return api<Chat>("/chats", "POST", { member_id: id })
}

export function settings(m: Setup): Setup {
  const { name, role, runtime, model, color, instructions } = m
  return { name, role, bio: m.bio ?? "", runtime, model, color, instructions, ...plan(m) }
}
export function unavailable(member: Pick<Setup, "model" | "terminal" | "environment" | "tools">, check: Check, sandbox?: Check) {
  if (check.checking) return "正在检查连接"
  if (check.error) return check.error
  if (!check.models.some((m) => m.id === member.model)) return "模型不可用，请调整成员设置。"
  if ((member.environment === "python" || member.tools.includes("replay_python")) && sandbox && !sandbox.python)
    return sandbox.checking || sandbox.checking_tools ? "正在检查 Python 环境" : sandbox.python_error || "请检查专用 Codex 的 Python 环境。"
  if (member.terminal !== "off" && check.checking_tools) return "正在检查终端"
  if (member.terminal !== "off" && !check.terminal.includes(member.terminal)) return "终端未通过自检，请检查连接。"
  return ""
}

export function showTime(value: string, full = false) {
  const date = new Date(value)
  const time = date.toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit", hour12: false })
  if (!full && date.toDateString() === new Date().toDateString()) return time
  return date.getMonth() + 1 + "月" + date.getDate() + "日 " + time
}

export function size(bytes: number) {
  return bytes < 1024
    ? bytes + " B"
    : bytes < 1048576
      ? (bytes / 1024).toFixed(1) + " KiB"
      : (bytes / 1048576).toFixed(1) + " MiB"
}
