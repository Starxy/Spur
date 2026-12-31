import { useId, useLayoutEffect, useRef, useState, type ButtonHTMLAttributes, type ReactNode } from "react"
import { AlertCircle, ArrowLeft, Check, Copy as CopyIcon, LoaderCircle, MessageCirclePlus, Search, X } from "lucide-react"
import type { SignIn } from "./Connections"
import {
  active,
  goChat,
  labels,
  newChat,
  problem,
  useAction,
  type Member,
  type Setup,
  type Skill,
  type Status,
  type Workbench,
} from "./api"

export type Editor = { section?: "profile" | "capabilities"; member?: Member; template?: Partial<Setup>; addSkill?: Skill; addServer?: string; onCreated?: (member: Member) => void }
export type SourceLocation = { sha256: string } & (
  | { start: number; end: number }
  | { start: number; excerpt: string }
  | { line: number }
)
export type Desk = {
  data: Workbench
  signIn: SignIn
  edit: (editor: Editor) => void
  connections: () => void
  start: () => void
  preview: (id: string, location?: SourceLocation) => void
}

export function Icon({ label, children, ...props }: ButtonHTMLAttributes<HTMLButtonElement> & { label: string }) {
  return (
    <button type="button" title={label} aria-label={label} {...props} className={"icon " + (props.className || "")}>
      {children}
    </button>
  )
}

export function SearchBox({ value, set, hint }: { value: string; set: (value: string) => void; hint: string }) {
  return (
    <div className="search">
      <Search size={15} />
      <input aria-label={hint} placeholder={hint} value={value} onChange={(e) => set(e.target.value)} />
      {value && (
        <Icon label="清除搜索" onClick={() => set("")}>
          <X size={14} />
        </Icon>
      )}
    </div>
  )
}

export function Dialog({
  title,
  children,
  close,
  className = "",
  busy = false,
}: {
  title: ReactNode
  children: ReactNode
  close: () => void
  className?: string
  busy?: boolean
}) {
  const ref = useRef<HTMLDialogElement>(null)
  const heading = useId()
  useLayoutEffect(() => {
    const dialog = ref.current!
    dialog.showModal()
    dialog.querySelector<HTMLElement>("[data-focus]")?.focus()
    return () => dialog.close()
  }, [])
  return (
    <dialog
      ref={ref}
      className={className}
      aria-labelledby={heading}
      onCancel={(e) => {
        e.preventDefault()
        // React propagates cancel to ancestor dialogs. Esc closes one level.
        e.stopPropagation()
        if (!busy) close()
      }}
      onClick={(e) => {
        if (!busy && e.target === ref.current) close()
      }}
    >
      <div className="dialog-inner">
        <div className="dialog-head">
          <h2 id={heading}>{title}</h2>
          <Icon label="关闭" disabled={busy} onClick={close}>
            <X size={19} />
          </Icon>
        </div>
        {children}
      </div>
    </dialog>
  )
}

export function Busy({ children }: { children?: ReactNode }) {
  return (
    <span className="busy" role="status">
      <LoaderCircle size={17} />
      {children}
    </span>
  )
}

export function ErrorNote({ message, children }: { message?: string; children?: ReactNode }) {
  return message ? (
    <div role="alert" className="error note">
      <AlertCircle size={16} />
      <div>
        {message} {children}
      </div>
    </div>
  ) : null
}

export function Confirm({
  title,
  children,
  label,
  close,
  onConfirm,
  afterConfirm = close,
  danger = false,
}: {
  title: string
  label: string
  children: ReactNode
  close: () => void
  onConfirm: () => Promise<void>
  afterConfirm?: () => void
  danger?: boolean
}) {
  const action = useAction()
  return (
    <Dialog title={title} close={close} busy={action.busy} className="confirm">
      <div className="dialog-body">
        {children}
        <ErrorNote message={action.error} />
      </div>
      <div className="actions">
        <button className="secondary" data-focus disabled={action.busy} onClick={close}>
          取消
        </button>
        <button
          className={danger ? "danger" : "primary"}
          disabled={action.busy}
            onClick={() => action.run(onConfirm, afterConfirm)}
        >
          {action.busy && <Busy />}
          {label}
        </button>
      </div>
    </Dialog>
  )
}

export function StatusLabel({ value }: { value: Status | null }) {
  return (
    value && (
      <span className={"status " + (problem(value) ? "attention" : active(value) ? "active" : value)}>
        <i />
        {labels[value]}
      </span>
    )
  )
}

export function Copy({ value, label = "复制答复" }: { value: string; label?: string }) {
  const [state, setState] = useState("")
  return (
    <button
      type="button"
      className="quiet small"
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(value)
          setState("已复制")
        } catch {
          setState("请选中文字复制")
        }
        setTimeout(() => setState(""), 1700)
      }}
    >
      {state === "已复制" ? <Check size={14} /> : <CopyIcon size={14} />}
      <span role="status">{state || label}</span>
    </button>
  )
}

export function Start({
  member,
  label = "开始单聊",
  className = "primary",
  after,
}: {
  member: Member
  label?: string
  className?: string
  after?: () => void
}) {
  const action = useAction()
  return (
    <>
      <button
        type="button"
        className={className}
        disabled={action.busy || !!member.disabled}
        onClick={() =>
          action.run(
            () => newChat(member.id),
            (chat) => {
              after?.()
              goChat(chat.id)
            }
          )
        }
      >
        {action.busy ? <Busy /> : <MessageCirclePlus size={16} />}
        {label}
      </button>
      <ErrorNote message={action.error} />
    </>
  )
}

export function Back({ onClick, label }: { onClick: () => void; label: string }) {
  return (
    <Icon label={label} onClick={onClick}>
      <ArrowLeft size={19} />
    </Icon>
  )
}
