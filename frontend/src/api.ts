import { useRef, useState } from "react"
import { QueryClient } from "@tanstack/react-query"

export const colors = ["jade", "gold", "sky", "indigo", "rose", "plum", "clay", "leaf"] as const
export type Color = (typeof colors)[number]
export type Runtime = "codex" | "agy"
export type Mode = "off" | "read" | "write"
export type Setup = {
  name: string
  role: string
  color: Color
  runtime: Runtime
  model: string
  instructions: string
  terminal: Mode
}
export type Member = Setup & {
  id: string
  revision: number
  disabled: number
  created_at: string
  updated_at: string
}
export type Check = {
  models: { id: string; name: string; default: boolean }[]
  terminal: Mode[]
  terminal_error?: string
  checking: boolean
  version?: string
  error: string
  checked_at?: string
}
export const names = { codex: "Codex", agy: "Antigravity" }
export const modes = { off: "终端关闭", read: "终端只读", write: "仅可写入 outputs" }
export const labels = {
  queued: "排队中",
  preparing: "准备中",
  sending: "投递中",
  running: "工作中",
  stopping: "正在中断",
  done: "已答复",
  failed: "未完成",
  blocked: "未投递",
  unknown: "待核实",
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
export type Summary = Chat & { status: Status | null; material_count: number; queued: number }
export type Workbench = {
  members: Member[]
  chats: Summary[]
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
export type Turn = {
  id: string
  seq: number
  session_id: string
  revision: number
  body: string
  quote_id: string | null
  status: Status
  answer: string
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
}
export type Conversation = Chat & { sessions: Session[]; turns: Turn[]; access: Access[]; materials: string[] }
export type Post = { id: string; revision: number; body: string; quote_id?: string }
export type Draft = { body: string; quote?: string; unsure?: Post }
export type Page = "members" | "materials" | "work" | "person" | "chat"
export type Route = { page: Page; id?: string }

export const running = (status?: Status | null) =>
  !!status && ["preparing", "sending", "running", "stopping"].includes(status)
export const active = (status?: Status | null) => status === "queued" || running(status)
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
export function goChat(id: string) {
  navigate("chat", id)
}
export function readRoute(): Route {
  const [page, id] = location.hash.slice(1).split("/")
  if ((page === "person" || page === "chat") && /^[a-f0-9]{32}$/.test(id)) return { page, id }
  if (page === "materials" || page === "work") return { page }
  return { page: "members" }
}

export function newChat(id: string) {
  return api<Chat>("/chats", "POST", { member_id: id })
}

export function settings(m: Setup): Setup {
  const { name, role, runtime, model, color, terminal, instructions } = m
  return { name, role, runtime, model, color, terminal, instructions }
}
export function unavailable(member: Setup, check: Check) {
  if (check.checking) return "正在检查连接"
  if (check.error) return check.error
  if (!check.models.some((m) => m.id === member.model)) return "模型不可用，请调整成员设置。"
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
