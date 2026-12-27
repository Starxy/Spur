import { id, type Slot, type TaskState, type View } from "../task-reader.mts"

export const projectId = "R17"
export const exampleStudy = "scikg"
export const vesselStudy = "vessel"
export const slots: Slot[] = ["expected", "predictions", "log"]
export const labels = { expected: "预期清单", predictions: "结果导出", log: "运行日志" }
const root = "/api/v1/projects/" + projectId

export type Recent = { taskId: string; question: string; state: TaskState; createdAt: string }
export type Materials = Record<Slot, File>
export type Submission = { key: string; question: string; files: Materials }
export type Api = ReturnType<typeof clientFor>
type Request = (url: string, options: RequestInit) => Promise<Response>

export class HttpError extends Error {
  status: number
  constructor(status: number) {
    super("HTTP " + status)
    this.status = status
  }
}

function identifier(value: unknown): string {
  if (typeof value !== "string" || !id.test(value)) throw new Error("标识无效")
  return value
}

export function prepare(question: string, files: Materials, key: string = crypto.randomUUID()): Submission {
  return { key: identifier(key), question, files: { ...files } }
}

export function physicalLines(bytes: ArrayBuffer): string[] {
  // Match the worker: ignore one UTF-8 BOM, count LF/CRLF, never invent a trailing line.
  const text = new TextDecoder("utf-8", { fatal: true }).decode(bytes)
  const lines = text.split(/\r?\n/)
  if (text.endsWith("\n")) lines.pop()
  return lines
}

export function clientFor(bearer: string, send: Request = fetch, study = projectId) {
  const scoped: Request = (url, options) => {
    if (study === projectId) return send(url, options)
    const headers = new Headers(options.headers)
    headers.set("X-Spur-Study", identifier(study))
    return send(url, { ...options, headers })
  }
  async function request(path: string, status: number, options: RequestInit): Promise<Response> {
    if (!bearer.trim()) throw new HttpError(401)
    const headers = new Headers(options.headers)
    headers.set("Authorization", "Bearer " + bearer)
    const response = await scoped(root + path, {
      ...options, headers, cache: "no-store", credentials: "omit", redirect: "error",
    })
    if (response.status !== status) throw new HttpError(response.status)
    return response
  }

  async function submit(plan: Submission, step?: (name: string) => void, signal?: AbortSignal) {
    const inputs = {} as Record<Slot, string>
    for (const slot of slots) {
      step?.("正在登记" + labels[slot])
      const body = new FormData()
      body.append("kind", slot)
      body.append("source", "workbench-" + slot)
      body.append("file", plan.files[slot])
      const response = await request("/artifacts", 201, {
        method: "POST", headers: { "Idempotency-Key": plan.key + "-" + slot }, body, signal,
      })
      const artifact = await response.json()
      if (artifact.kind !== slot) throw new Error("材料类型不符")
      inputs[slot] = identifier(artifact.rev)
    }
    step?.("正在提交核查")
    const response = await request("/analyses", 202, {
      method: "POST", signal,
      headers: { "Content-Type": "application/json", "Idempotency-Key": plan.key + "-analysis" },
      body: JSON.stringify({ kind: "coverage_diagnosis", question: plan.question, inputs }),
    })
    const result = await response.json()
    const taskId = identifier(result.taskId)
    if (result.statusUrl !== root + "/tasks/" + taskId) throw new Error("回执地址不符")
    return taskId
  }

  async function recent(signal: AbortSignal): Promise<Recent[]> {
    const response = await request("/tasks", 200, { method: "GET", signal })
    const data = await response.json()
    return data.tasks.map((task: Recent) => ({ ...task, taskId: identifier(task.taskId) }))
  }

  async function original(rev: string, signal?: AbortSignal): Promise<ArrayBuffer> {
    const response = await request("/artifacts/" + identifier(rev) + "/content", 200, { method: "GET", signal })
    if (response.headers.get("Content-Type")?.split(";")[0] !== "application/octet-stream") {
      throw new Error("原件类型不符")
    }
    return response.arrayBuffer()
  }

  async function diagnose(task: View, first: number, last: number, signal?: AbortSignal) {
    if (task.state !== "Waiting" || !task.generation || !task.coverage || task.coverage.passed
      || !["diagnosis", "diagnosis_executor", "diagnosis_authorization"].includes(task.waitingFor[0])
      || !Number.isInteger(first) || !Number.isInteger(last) || first < 1 || last < first || last - first >= 32) {
      throw new Error("不符合诊断条件")
    }
    const response = await request("/tasks/" + identifier(task.taskId) + "/diagnosis", 202, {
      method: "POST", signal, headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        revision: task.revision, generation: task.generation, logRev: identifier(task.inputs.log),
        first, last, consent: task.diagnosisModel ? "one_model_request" : "one_local_request",
        modelBinding: task.diagnosisModel?.modelBinding,
      }),
    })
    if ((await response.json()).taskId !== task.taskId) throw new Error("诊断回执不符")
  }

  return { submit, recent, original, diagnose, read: scoped, study }
}
