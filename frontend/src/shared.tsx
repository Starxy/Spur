import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react"
import { Check, Copy, LoaderCircle, X } from "lucide-react"
import { HttpError } from "./api.mts"
import type { TaskState } from "../task-reader.mts"

export const states: Record<TaskState, string> = {
  Ready: "已受理", Active: "核查中", Waiting: "等待处理", Blocked: "已阻塞",
  Review: "待验收", Reconcile: "待核实", Delivered: "已交付", Closed: "输入有误",
}

export function compact(value: string) {
  return value.length > 15 ? value.slice(0, 8) + "…" + value.slice(-4) : value
}

export function modelDestination(target?: { model: string; modelUrl?: string }) {
  if (!target?.modelUrl) return "本机 " + (target?.model ?? "Ollama")
  const warning = target.modelUrl.startsWith("http://") ? "（HTTP 未加密）" : ""
  return target.model + " · " + target.modelUrl + warning
}

export function saveFile(name: string, file: Blob) {
  const url = URL.createObjectURL(file)
  const link = document.createElement("a")
  link.href = url
  link.download = name
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

export function when(value: string) {
  const date = new Date(value)
  return date.toLocaleString("zh-CN", {
    month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false,
  })
}

export function errorText(error: unknown) {
  if (error instanceof HttpError) {
    const reasons: Record<number, string> = {
      401: "身份已失效，请重新连接。", 403: "当前身份没有操作权限。",
      404: "找不到记录或已无权查看。", 409: "提交内容与原请求不一致，请核对后再试。",
      413: "文件过大，每份材料最多 1 MiB。", 415: "不支持此文件格式。",
      422: "请检查问题和文件内容，文件须为有效的 UTF-8 文本。",
    }
    if (reasons[error.status]) return reasons[error.status]
  }
  return "暂时无法连接核查服务，请检查本机服务后重试。"
}

export function Busy({ children }: { children: ReactNode }) {
  return <span className="busy" role="status"><LoaderCircle size={17} />{children}</span>
}

export function CopyButton({ value, name }: { value: string; name: string }) {
  const [status, set] = useState("")
  useEffect(() => {
    if (!status) return
    const timer = window.setTimeout(() => set(""), 1800)
    return () => clearTimeout(timer)
  }, [status])
  return <button type="button" className="copy" title={"复制" + name + " " + value}
    aria-label={"复制" + name} onClick={async () => {
      try { await navigator.clipboard.writeText(value); set("已复制") }
      catch { set("请手动复制") }
    }}>
    {status === "已复制" ? <Check size={14} /> : <Copy size={14} />}
    {status && <span role="status">{status}</span>}
  </button>
}

export function Dialog({ title, children, close, className = "" }: {
  title: string; children: ReactNode; close: () => void; className?: string
}) {
  const ref = useRef<HTMLDialogElement>(null)
  // Close while the dialog is still connected so the browser can restore keyboard focus.
  useLayoutEffect(() => {
    const dialog = ref.current!
    dialog.showModal()
    return () => dialog.close()
  }, [])
  return <dialog ref={ref} className={className} aria-labelledby="dialog-title"
    onCancel={close} onClick={event => { if (event.target === ref.current) close() }}>
    <div className="dialog-inner">
      <div className="dialog-head"><h2 id="dialog-title">{title}</h2>
        <button type="button" className="icon" onClick={close} aria-label="关闭"><X size={19} /></button>
      </div>
      {children}
    </div>
  </dialog>
}
