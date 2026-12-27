import { exampleStudy, HttpError, projectId } from "../api.mts"
import { id } from "../../task-reader.mts"
import type { Inquiry, Journal } from "./inquiry.mts"
import type { Toolbox } from "./toolbox.mts"

export const stages = ["todo", "doing", "review", "done"] as const
export const stageNames = { todo: "待开展", doing: "进行中", review: "待确认", done: "已完成" }
export const colors = ["jade", "gold", "sky", "indigo", "rose", "plum", "clay", "leaf"] as const
export type Stage = typeof stages[number]
export type Color = typeof colors[number]
export type Agent = {
  id: string; name: string; role: string; instructions: string; avatar: Color; tools?: string[] | null
}
export type Suggestion = { owner: string; title: string; detail: string }
export type Card = Suggestion & {
  id: string; stage: Stage; kind: string; due?: string | null; taskId?: string | null
  runId?: string | null
  source?: string | null; sourceAgent?: string | null; archived?: boolean
}
export type Result = {
  taskId: string; question: string; reportId: string; covered: number; expected: number
  missing: number; passed: boolean; source: "program" | "program_and_member"; at: string
  judgmentId: string | null; inputs: { expected: string; predictions: string; log: string }
}
export type Answer = Pick<Agent, "name" | "role" | "avatar"> & {
  agentId: string; operationId: string; status: "queued" | "running" | "done" | "unavailable" | "unknown"
    | "rejected" | "invalid" | "withheld"; text?: string; tasks?: Suggestion[]; at: string | null
  requests: number | null; inputTokens: number | null; outputTokens: number | null; model: string
}
export type Post = {
  modelBinding?: string
  id: string; revision: number; text: string; agents: string[]; channel: string
  cardId: string | null; taskId: string | null; mode: "chat" | "note" | "plan"
  replyTo?: string | null; replyAgent?: string | null
}
export type Message = Post & { at: string; answers: Answer[]; adopted: number[] }
export type Study = {
  id: string; title: string; goal: string; revision: number; model: string
  modelUrl?: string; modelBinding?: string
  toolbox: Toolbox
  openRun?: { id: string; version: number } | null
  latestInquiry?: Pick<Inquiry, "id" | "state"> | null
  starters?: string[]
  studies: { id: string; title: string }[]
  cards: Card[]; agents: Agent[]; messages: Message[]; reports: Result[]
}
export type Change =
  | { type: "create" | "goal"; title: string; goal: string }
  | { type: "agent"; agent: Agent }
  | { type: "card"; card: Card }
  | { type: "move"; id: string; stage: Stage; before?: string }
  | { type: "archive" | "restore"; id: string }
  | { type: "adopt"; message: string; indices: number[] }

export type Save = (edit: Change) => Promise<boolean>
export type Route = {
  study: string; view: "board" | "list" | "reports" | "archive" | "review"
  card?: string; report?: string; direct?: string; trial?: string; inquiry?: string
}
export type Navigate = (patch: Partial<Route>) => void

export function route(): Route {
  const params = new URLSearchParams(location.search)
  const pick = (name: string) => {
    const value = params.get(name) ?? ""
    return id.test(value) ? value : undefined
  }
  const mode = pick("view")
  const view = mode === "list" || mode === "reports" || mode === "review" || mode === "archive" ? mode : "board"
  // Old links to a specific task, report or conversation had no study parameter.
  const legacy = ["task", "report", "card", "direct"].some(name => params.has(name))
  const study = pick("study") ?? (legacy ? projectId : exampleStudy)
  const inquiry = pick("inquiry")
  if (inquiry) return { view, study, inquiry }
  return { view, study, card: pick("card"), report: pick("report"), direct: pick("direct"),
    trial: study === exampleStudy ? pick("trial") : undefined }
}

export function toURL(path: Route) {
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(path)) {
    if (value && !(key === "view" && value === "board")) {
      params.set(key, value)
    }
  }
  if (params.size === 1 && path.study === exampleStudy) return "/"
  return params.size ? "?" + params.toString() : "/"
}

export function checkURL(study: string, task?: string) {
  const params = new URLSearchParams(task ? { task } : { view: "check" })
  params.set("study", study)
  return "?" + params.toString()
}

export class MaterialError extends HttpError {
  readonly file: number
  readonly line: number
  constructor(file: number, line: number, message: string) {
    super(422)
    this.file = file
    this.line = line
    this.message = message
  }
}

export function researchClient(bearer: string) {
  async function request(study: string, path: string, body?: unknown, signal?: AbortSignal) {
    if (!id.test(study)) throw new HttpError(404)
    const headers = new Headers({ Authorization: "Bearer " + bearer })
    if (body) headers.set("Content-Type", "application/json")
    const result = await fetch("/_local/projects/" + projectId + "/research/" + study + path, {
      method: body ? "POST" : "GET", credentials: "omit", cache: "no-store", redirect: "error",
      headers, body: body ? JSON.stringify(body) : undefined, signal,
    })
    if (path === "/inquiries" && result.status === 422) {
      const issue = await result.json().catch(() => ({}))
      if (issue?.file && issue.line) throw new MaterialError(issue.file, issue.line, issue.message)
    }
    if (!result.ok) throw new HttpError(result.status)
    return result.json()
  }
  return {
    read: (study: string, signal?: AbortSignal): Promise<Study> => request(study, "", undefined, signal),
    edit: (study: string, change: Change, revision: number) =>
      request(study, "", change.type === "create" ? change : { ...change, revision }),
    post: (study: string, message: Post) => request(study, "/messages", message),
    runs: (study: string, run?: string, signal?: AbortSignal) =>
      request(study, "/runs" + (run && run !== "latest" && run !== "new" ? "?run=" + encodeURIComponent(run) : ""), undefined, signal),
    act: (study: string, command: object) => request(study, "/runs", command),
    inquiries: (study: string, run?: string, signal?: AbortSignal): Promise<Journal> =>
      request(study, "/inquiries" + (run && run !== "latest" && run !== "new" ? "?run=" + encodeURIComponent(run) : ""), undefined, signal),
    investigate: (study: string, command: object): Promise<{ id: string }> => request(study, "/inquiries", command),
    original: (study: string, run: string, source: string, signal?: AbortSignal): Promise<{ text: string; rev: string }> =>
      request(study, "/inquiries/" + encodeURIComponent(run) + "/sources/" + encodeURIComponent(source), undefined, signal),
  }
}

export function agentFor(study: Study, owner: string) {
  return study.agents.find(a => a.id === owner)
}

export function mentions(text: string, names: string[]) {
  const sorted = [...names].sort((a, b) => b.length - a.length)
  const named = new Set<string>()
  const unknown: string[] = []
  const question = text.replace(/(?<![a-zA-Z0-9._%+-])@([\p{L}\p{N}_-]+)/gu, (match, handle: string) => {
    const who = sorted.find(n => handle === n ||
      (handle.startsWith(n) && /^\p{Script=Han}/u.test(handle.slice(n.length))))
    if (!who) {
      unknown.push(handle)
      return match
    }
    named.add(who)
    return handle.slice(who.length)
  }).trim()
  return { named: [...named], unknown, question }
}

export function busy(answer: Answer) {
  return answer.status === "running" || answer.status === "queued"
}

export function isWorking(study: Study, agent: Agent) {
  return study.messages.some(m => m.answers.some(a => a.agentId === agent.id && busy(a)))
}
