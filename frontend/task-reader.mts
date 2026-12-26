type Scope = { projectId: string; taskId: string; bearer: string }
type Read = (url: string, options: RequestInit) => Promise<Response>
const id = /^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/

type Occurrence = { id: string; lines: number[] }
type Coverage = {
  ruleRevision: "coverage/v1"
  expected: string
  predictions: string
  expectedCount: number
  coveredCount: number
  missing: string[]
  duplicates: Occurrence[]
  extra: Occurrence[]
  passed: boolean
  scanned: { startLine: number | null; endLine: number | null }
  missingEvidence: { id: string; expectedLine: number }[]
}

type Task = {
  taskId: string
  revision: number
  generation?: number
  question: string
  inputs: { expected: string; predictions: string; log: string }
  state: string
  waitingFor: string[]
  coverage?: Coverage
  diagnosis?: unknown
  diagnosisTrace?: { status: string }
  report: unknown
}

type View = Omit<Task, "report" | "diagnosis" | "diagnosisTrace" | "coverage"> & {
  coverage: Coverage | null
  candidateAvailable: boolean
  reportAvailable: boolean
}

export type Snapshot =
  | { status: "idle" | "loading" | "error" }
  | { status: "denied"; httpStatus: number }
  | { status: "loaded"; task: View }

export function createTaskReader(read: Read) {
  let snapshot: Snapshot = { status: "idle" }
  let active: AbortController | undefined
  const listeners = new Set<() => void>()

  function publish(next: Snapshot) {
    snapshot = next
    for (const notify of listeners) notify()
  }

  function subscribe(notify: () => void) {
    listeners.add(notify)
    return () => { listeners.delete(notify) }
  }

  function clear() {
    active?.abort()
    active = undefined
    publish({ status: "idle" })
  }

  async function load(scope: Scope) {
    active?.abort()
    active = new AbortController()
    const { signal } = active
    publish({ status: "loading" })
    const result = await request(scope, signal).catch((): Snapshot => ({ status: "error" }))
    if (!signal.aborted) publish(result)
  }

  async function request({ projectId, taskId, bearer }: Scope, signal: AbortSignal): Promise<Snapshot> {
    if (!id.test(projectId) || !id.test(taskId) || !bearer.trim()) return { status: "error" }
    const response = await read("/api/v1/projects/" + projectId + "/tasks/" + taskId, {
      method: "GET",
      headers: { Authorization: "Bearer " + bearer },
      redirect: "error",
      cache: "no-store",
      credentials: "omit",
      signal,
    })
    if ([401, 403, 404].includes(response.status)) {
      return { status: "denied", httpStatus: response.status }
    }
    if (response.status !== 200) return { status: "error" }
    const data: Task = await response.json()
    if (data.taskId !== taskId) return { status: "error" }
    return {
      status: "loaded",
      task: {
        taskId: data.taskId, revision: data.revision, generation: data.generation,
        question: data.question, inputs: data.inputs, state: data.state, waitingFor: data.waitingFor,
        coverage: data.coverage ?? null,
        candidateAvailable: data.state === "Review" && data.diagnosisTrace?.status === "candidate"
          && data.diagnosis != null,
        reportAvailable: data.state === "Delivered" && data.report != null,
      },
    }
  }

  return { getSnapshot: (): Snapshot => snapshot, subscribe, load, clear }
}
