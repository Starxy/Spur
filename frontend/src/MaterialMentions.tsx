import { useId, useLayoutEffect, useRef, useState, type ChangeEvent, type KeyboardEvent, type RefObject } from "react"
import { Hash } from "lucide-react"
import { showTime, size, type Material } from "./api"
import { FileIcon } from "./Files"
import { Icon, type Desk } from "./shared"

// The message remains ordinary editable text. Only link a token that resolves inside
// the original grants. Pasting text cannot grant access to a material.
function token(file: Material) {
  return "#「" + file.name + " · " + file.sha256.slice(0, 12) + "」"
}

export function commonGrants(members: { materials: string[] }[]) {
  return members[0]?.materials.filter((id) => members.every((p) => p.materials.includes(id))) ?? []
}

export function ReferencedText({ body, desk, ids }: { body: string; desk: Desk; ids: string[] }) {
  if (!body.includes("#「")) return <div className="pre">{body}</div>
  const files = desk.data.materials.filter((f) => ids.includes(f.id) && body.includes(token(f)))
  const positions = files.flatMap((file) => {
    const label = token(file)
    if (files.some((other) => other !== file && token(other) === label)) return []
    const result = []
    for (let start = body.indexOf(label); start !== -1; start = body.indexOf(label, start + label.length)) {
      result.push({ start, file, label })
    }
    return result
  }).sort((a, b) => a.start - b.start || b.label.length - a.label.length)
  const content = []
  let end = 0
  for (const { file, start, label } of positions) {
    if (start < end) continue
    content.push(body.slice(end, start))
    content.push(
      <button type="button" key={start} className="source-mention" title={"查看原件 · " + file.sha256}
        onClick={() => desk.preview(file.id)}>{label}</button>
    )
    end = start + label.length
  }
  return <div className="pre">{content}{body.slice(end)}</div>
}

type Field = {
  input: RefObject<HTMLTextAreaElement | null>
  files: Material[]
  body: string
  update: (value: string) => void
  locked: boolean
  group?: boolean
}

export function useMaterialMentions({ input, files, body, update, locked, group }: Field) {
  const id = useId()
  const cursor = useRef<number | null>(null)
  const [range, setRange] = useState<{ start: number; end: number }>()
  const [index, select] = useState(0)
  const query = range && body.slice(range.start + 1, range.end).toLowerCase()
  const matches = !range || locked || body[range.start] !== "#" ? [] : files.filter((f) =>
    !query || f.name.toLowerCase().includes(query) || f.sha256.startsWith(query)
  )
  const active = matches[index] ? index : 0
  const open = matches.length > 0
  useLayoutEffect(() => {
    if (cursor.current === null) return
    input.current?.focus({ preventScroll: true })
    input.current?.setSelectionRange(cursor.current, cursor.current)
    cursor.current = null
  }, [body, input])
  useLayoutEffect(() => {
    if (open) document.getElementById(id + active)?.scrollIntoView({ block: "nearest" })
  }, [id, open, active, query])

  function replace(start: number, end: number, value: string) {
    const inputElement = input.current
    if (locked || !inputElement) return
    const next = body.slice(0, start) + value + body.slice(end)
    if (next.length > inputElement.maxLength) return
    cursor.current = start + value.length
    update(next)
  }
  function choose(file: Material) {
    if (!range) return
    replace(range.start, range.end, token(file) + " ")
    setRange(undefined)
  }
  const field = {
    "aria-controls": open ? id : undefined,
    "aria-autocomplete": "list" as const,
    "aria-activedescendant": open ? id + active : undefined,
    onBlur: () => setRange(undefined),
    onClick: () => setRange(undefined),
    onChange: (e: ChangeEvent<HTMLTextAreaElement>) => {
      const { value, selectionStart: end } = e.currentTarget
      const start = value.lastIndexOf("#", end - 1)
      if (start >= 0 && !locked && (range?.start === start || !start || /[\s，。；：（(]/.test(value[start - 1])) &&
        !/^\s|[\r\n]/.test(value.slice(start + 1, end))) {
        setRange({ start, end })
        select(0)
      } else setRange(undefined)
      update(value)
    },
  }
  function handleKey(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (!open || e.nativeEvent.isComposing || e.keyCode === 229) return false
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      select((active + (e.key === "ArrowDown" ? 1 : -1) + matches.length) % matches.length)
    } else if (e.key === "Enter" && !e.shiftKey) choose(matches[active])
    else if (e.key === "Escape") setRange(undefined)
    else {
      if (["ArrowLeft", "ArrowRight", "Home", "End", "Enter", "Tab"].includes(e.key)) setRange(undefined)
      return false
    }
    e.preventDefault()
    return true
  }

  return {
    field,
    handleKey,
    button: !!files.length && (
      <Icon label={group ? "引用全组获准的材料" : "引用已授权材料"} className="mention-trigger"
        disabled={locked} onMouseDown={(e) => e.preventDefault()}
        onClick={() => {
          const el = input.current!
          const start = el.selectionEnd
          replace(start, start, "#")
          setRange({ start, end: start + 1 })
          select(0)
        }}>
        <Hash size={17} />
      </Icon>
    ),
    menu: open && (
      <div className="mention-menu" role="listbox" id={id} aria-label={group ? "全组获准材料" : "已授权材料版本"}>
        <span className="hint">{group ? "仅列全组获准的版本" : "引用本次已授权的版本"} · 按文件名或版本号查找</span>
        {matches.map((f, i) => (
          <button type="button" key={f.id} className="file-link" id={id + i} role="option" tabIndex={-1}
            aria-selected={i === active} onMouseDown={(e) => e.preventDefault()} onClick={() => choose(f)}>
            <FileIcon name={f.name} />
            <span className="grow">
              <strong>{f.name}</strong>
              <span className="hint">{f.sha256.slice(0, 12)}　{size(f.size)}　{showTime(f.created_at, true)}</span>
            </span>
          </button>
        ))}
      </div>
    ),
  }
}
