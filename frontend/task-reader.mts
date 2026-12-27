export type Scope = { projectId: string; taskId: string; bearer: string }
type Read = (url: string, options: RequestInit) => Promise<Response>
export const id = /^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/

type Occurrence = { id: string; lines: number[] }
export type Coverage = {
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

export type Slot = "expected" | "predictions" | "log"
export type TaskState = "Ready" | "Active" | "Waiting" | "Blocked" | "Review" | "Reconcile" | "Delivered" | "Closed"
export type Finding = {
  id: string
  status: "skip_recorded" | "not_explained"
  citation: { rev: string; line: number; quote: string } | null
}
export type Judgment = {
  id: string
  author: "data"
  roleRevision: string
  operationId: string
  observedAt: string
  executor: string
  model: string
  basis: [string, string]
  scope: {
    lines: number[]
    logRev: string
    missingSent: number
    missingOmitted: number
    truncated: boolean
    omitted: { count: number }
  }
  diagnosis: {
    findings: Finding[]
    explanation: string
    nextStep: "inspect_latest_export" | "request_evidence" | "recheck_input"
  }
}
export type Report = {
  reportId: string
  checkId: string
  deliveredAt: string
  source: "program" | "program_and_member"
  acceptance: {
    id: string
    checker: string
    ruleRevision: string
    checks: {
      coverage: "matched"
      items: { id: string; expectedLine: number; logLine: number | null; status: string }[]
      unassigned: number
    }
  }
  judgment: Judgment | null
  comparisonBlockedByCoverage: boolean
  comparisonAutomaticallyApproved: false
  computeRuns: 0
}

type Task = {
  taskId: string
  revision: number
  generation?: number
  question: string
  inputs: Record<Slot, string>
  state: TaskState
  waitingFor: string[]
  coverage?: Coverage
  diagnosis?: unknown
  diagnosisModel?: { model: string; modelUrl: string; modelBinding: string }
  diagnosisTrace?: { status: string; operationId: string }
  inputError?: { slot: Slot; rev: string; line: number; code: string; firstLine?: number }
  acceptanceFailure?: string
  report: Report | null
}

export type View = Omit<Task, "diagnosis" | "diagnosisTrace" | "coverage"> & {
  coverage: Coverage | null
  trace?: { status: string; operationId: string }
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
  let loadedScope: Scope | undefined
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
    loadedScope = undefined
    publish({ status: "idle" })
  }

  async function load(scope: Scope) {
    loadedScope = undefined
    await refresh(scope)
  }

  async function refresh(scope: Scope) {
    active?.abort()
    active = new AbortController()
    const { signal } = active
    const next = { ...scope }
    if (!loadedScope || loadedScope.taskId !== next.taskId || loadedScope.projectId !== next.projectId
      || loadedScope.bearer !== next.bearer) {
      loadedScope = undefined
      publish({ status: "loading" })
    }
    const result = await request(next, signal).catch((): Snapshot => ({ status: "error" }))
    if (signal.aborted) return
    loadedScope = result.status === "loaded" ? next : undefined
    publish(result)
    return result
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
    if (data.taskId !== taskId || !id.test(data.inputs.expected) || !id.test(data.inputs.predictions)
      || !id.test(data.inputs.log)) return { status: "error" }
    const report = data.state === "Delivered" ? data.report : null
    if (data.state === "Delivered" && (!report?.reportId || !data.coverage
      || report.comparisonBlockedByCoverage !== !data.coverage.passed
      || (report.judgment && (report.judgment.basis[0] !== report.checkId
        || report.judgment.basis[1] !== data.inputs.log)))) return { status: "error" }
    return {
      status: "loaded",
      task: {
        taskId: data.taskId, revision: data.revision, generation: data.generation,
        question: data.question, inputs: data.inputs, state: data.state, waitingFor: data.waitingFor,
        coverage: data.coverage ?? null, report, inputError: data.inputError,
        acceptanceFailure: data.acceptanceFailure, diagnosisModel: data.diagnosisModel,
        trace: data.diagnosisTrace && {
          operationId: data.diagnosisTrace.operationId, status: data.diagnosisTrace.status,
        },
        candidateAvailable: data.state === "Review" && data.diagnosisTrace?.status === "candidate"
          && data.diagnosis != null,
        reportAvailable: report !== null,
      },
    }
  }

  return { getSnapshot: (): Snapshot => snapshot, subscribe, load, refresh, clear }
}
