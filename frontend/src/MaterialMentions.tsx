import { useId, useLayoutEffect, useRef, useState, type ChangeEvent, type KeyboardEvent, type RefObject } from "react"
import { useQuery } from "@tanstack/react-query"
import { BookOpenCheck, Hash } from "lucide-react"
import { api, showTime, size, skillTitle, type Material, type Room, type Skill } from "./api"
import { FileIcon } from "./Files"
import { Dialog, Icon, type Desk } from "./shared"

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

// Keep the same command boundaries as the per-turn manual skill check.
export function skillMention(body: string, slug: string) {
  return new RegExp("(?<![a-zA-Z0-9_$-])\\$" + slug + "(?![a-zA-Z0-9_-])").exec(body)
}

function relatedMethods(skills: Skill[], body: string) {
  if (!body.includes("$") || !skills.some(s => s.related_slugs?.length)) return
  const named = new Set<string>()
  const links = new Set<string>()
  let end = 0
  for (const s of skills) {
    if (!s.slug) continue
    const match = skillMention(body, s.slug)
    if (!match) continue
    named.add(s.slug)
    if (s.related_slugs?.length) {
      end = Math.max(end, match.index + match[0].length)
      for (const slug of s.related_slugs) {
        if (s.required_slugs?.includes(slug)) continue
        if (!s.starter || skills.some(item => item.slug === slug && item.starter)) links.add(slug)
      }
    }
  }
  const options = skills.filter(s => s.slug && links.has(s.slug) && !named.has(s.slug))
  if (options.length) return { end, options }
}

function RelatedMethods({ options, remaining, insert }: {
  options: Skill[]
  remaining: number
  insert: (value: string) => void
}) {
  const [selected, set] = useState<string[]>()
  const names = options.filter(s => selected?.includes(s.id)).map(s => " $" + s.slug).join("")
  return (
    <>
      <button className="link small related-picker" type="button" onClick={() => set([])}>
        选择关联技能（{options.length}）
      </button>
      {selected && (
        <Dialog title="选择关联技能" close={() => set(undefined)} className="related-methods">
          <div className="dialog-body form-body">
            <p className="hint">这里只显示本轮已授权、还没选用的关联技能。选中的命令会插入草稿。</p>
            <button type="button" className="link small" data-focus
              onClick={() => set(selected.length === options.length ? [] : options.map(s => s.id))}>
              {selected.length === options.length ? "清空选择" : "全选"}
            </button>
            {options.map(s => (
              <label className="related-choice" key={s.id}>
                <input type="checkbox" checked={selected.includes(s.id)} onChange={e =>
                  set(e.target.checked ? [...selected, s.id] : selected.filter(id => id !== s.id))} />
                <span className="grow">
                  <strong>{skillTitle(s)}</strong> <span className="version">v{s.version}</span>
                  <span className="hint">{s.name !== s.slug || s.display_name ? "$" + s.slug + " · " : ""}
                    {s.explicit_only && "需手动指定 · "}{s.short_description || s.description}</span>
                </span>
              </label>
            ))}
            {names.length > remaining && <p role="alert">草稿空间不足，请减少选择或缩短正文。</p>}
          </div>
          <div className="actions">
            <button type="button" className="secondary" onClick={() => set(undefined)}>取消</button>
            <button type="button" className="primary" disabled={!names || names.length > remaining}
              onClick={() => { set(undefined); insert(names) }}>插入 {selected.length} 项</button>
          </div>
        </Dialog>
      )}
    </>
  )
}

type LocalFile = { path: string; size: number }
type Suggestion = LocalFile | Material | Skill

type Field = {
  input: RefObject<HTMLTextAreaElement | null>
  files: Material[]
  skills?: Skill[]
  canRun?: boolean
  body: string
  update: (value: string) => void
  locked: boolean
  group?: boolean
  room?: Room
}

export function useMentions({ input, files, skills = [], canRun, body, update, locked, group, room }: Field) {
  const id = useId()
  const cursor = useRef<number | null>(null)
  const [range, setRange] = useState<{ start: number; end: number; picker?: "file" | "skill" }>()
  const [index, select] = useState(0)
  const methods = group ? [] : skills.filter(s => s.slug)
  const method = range?.picker === "skill" || (range && !range.picker && body[range.start] === "$")
  const filePicker = range?.picker === "file" || (range && !range.picker && body[range.start] === "#")
  const query = range ? body.slice(range.start + (range.picker ? 0 : 1), range.end).toLowerCase() : ""
  const folder = room?.directory && !room.directory.desktop_only ? room.directory : undefined
  const browse = !!folder && !!filePicker && !locked && !query.startsWith("「")
  const suggestions = useQuery({
    queryKey: ["directory-index", room?.id, browse ? folder?.id : null],
    queryFn: () => api<{ files: LocalFile[]; more: boolean }>("/rooms/" + room!.id + "/directory/" + folder!.id + "/files"),
    enabled: browse,
    gcTime: 0,
    retry: false,
    refetchOnWindowFocus: false,
  })
  const local = browse && !suggestions.isError ? suggestions.data?.files.filter(
    file => !query || file.path.toLowerCase().includes(query)
  ) || [] : []
  const matches: Suggestion[] = !range || locked ? [] : method
    ? methods.filter(s => !query || skillTitle(s).toLowerCase().includes(query) || s.slug?.toLowerCase().includes(query))
    : !filePicker ? [] : [
        ...local.slice(0, 30),
        ...files.filter(f => !query || f.name.toLowerCase().includes(query) || f.sha256.startsWith(query)),
      ]
  const loading = browse && suggestions.isPending
  const empty = browse && !loading && matches.length === 0 && !query
  const active = matches[index] ? index : 0
  const open = matches.length > 0 || loading || empty
  const related = !open && !locked ? relatedMethods(methods, body) : undefined
  useLayoutEffect(() => {
    if (cursor.current === null) return
    input.current?.focus({ preventScroll: true })
    input.current?.setSelectionRange(cursor.current, cursor.current)
    cursor.current = null
  }, [body, input])
  useLayoutEffect(() => {
    if (!open) return
    const option = document.getElementById(id + active)
    const section = input.current?.closest<HTMLElement>(".assignment-message")
    const reveal = () => {
      section?.scrollIntoView({ block: "nearest" })
      option?.scrollIntoView({ block: "nearest" })
    }
    reveal()
    if (!section) return
    const resize = new ResizeObserver(reveal)
    resize.observe(section)
    return () => resize.disconnect()
  }, [id, open, active, query, input, loading])

  function replace(start: number, end: number, value: string) {
    const inputElement = input.current
    if (locked || !inputElement) return
    const next = body.slice(0, start) + value + body.slice(end)
    if (next.length > inputElement.maxLength) return
    cursor.current = start + value.length
    update(next)
  }
  function choose(item: Suggestion) {
    if (!range) return
    const gap = range.start && /[a-zA-Z0-9_$-]/.test(body[range.start - 1]) ? " " : ""
    const text = "path" in item ? "#「" + item.path + "」" : "size" in item ? token(item) : gap + "$" + item.slug
    replace(range.start, range.end, text + " ")
    setRange(undefined)
  }
  const field = {
    "aria-controls": open ? id : undefined,
    "aria-autocomplete": "list" as const,
    "aria-activedescendant": matches.length ? id + active : undefined,
    onBlur: () => setRange(undefined),
    onClick: () => setRange(undefined),
    onChange: (e: ChangeEvent<HTMLTextAreaElement>) => {
      const { value, selectionStart: end } = e.currentTarget
      if (range?.picker === "file" && end >= range.start && !/[#$\r\n]/.test(value.slice(range.start, end))) {
        setRange({ ...range, end })
        select(0)
        update(value)
        return
      }
      const start = Math.max(value.lastIndexOf("#", end - 1), methods.length ? value.lastIndexOf("$", end - 1) : -1)
      const query = value.slice(start + 1, end)
      const valid = value[start] === "$"
        ? !/\s/.test(query) && (!start || !/[a-zA-Z0-9_$-]/.test(value[start - 1]))
        : (range?.start === start || !start || (folder && /[\u3400-\u9fff]/.test(value[start - 1])) || /[\s，。；：（(]/.test(value[start - 1])) && !/^\s|[\r\n]/.test(query)
      if (start >= 0 && end > start && !locked && valid) {
        setRange({ start, end })
        select(0)
      } else setRange(undefined)
      update(value)
    },
  }
  function handleKey(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (!open || e.nativeEvent.isComposing || e.keyCode === 229) return false
    if ((loading || empty) && e.key === "Enter" && !e.shiftKey) {
      e.preventDefault()
      return true
    }
    if (matches.length && (e.key === "ArrowDown" || e.key === "ArrowUp")) {
      select((active + (e.key === "ArrowDown" ? 1 : -1) + matches.length) % matches.length)
    } else if (matches.length && e.key === "Enter" && !e.shiftKey) choose(matches[active])
    else if (e.key === "Escape") {
      e.stopPropagation()
      setRange(undefined)
    }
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
    skillButton: !!methods.length && (
      <button type="button" aria-label="选择技能" title="选择技能 ($)" className="skill-trigger"
        disabled={locked} onMouseDown={e => e.preventDefault()}
        onClick={() => {
          const el = input.current!
          const start = el.selectionEnd
          el.focus({ preventScroll: true })
          setRange(method && open ? undefined : { start, end: start, picker: "skill" })
          select(0)
        }}>
        <BookOpenCheck size={16} /><span>技能</span>
      </button>
    ),
    button: (!!files.length || !!folder) && (
      <Icon label={folder ? "引用文件 (#)" : group ? "引用全组获准的材料" : "引用已授权材料"} className="mention-trigger"
        disabled={locked} onMouseDown={(e) => e.preventDefault()}
        onClick={() => {
          const el = input.current!
          const start = el.selectionEnd
          if (folder) {
            el.focus({ preventScroll: true })
            setRange(filePicker && open ? undefined : { start, end: start, picker: "file" })
          } else {
            replace(start, start, "#")
            setRange({ start, end: start + 1 })
          }
          select(0)
        }}>
        <Hash size={17} />
      </Icon>
    ),
    menu: related ? (
      <RelatedMethods options={related.options} key={related.options.map(s => s.id).join(":")}
        remaining={(input.current?.maxLength ?? 32000) - body.length}
        insert={names => replace(related.end, related.end, names)} />
    ) : open && (
      <div className="mention-menu" role="listbox" id={id} aria-label={method ? "可选技能" : browse ? (files.length ? "工作目录文件与共享材料" : "工作目录文件") : group ? "全组获准材料" : "已授权材料版本"}>
        <span className="hint">{method ? "仅列本次已分配的技能 · 输入 $ 和名称可筛选" :
          loading ? "正在查找文件…" : empty ? suggestions.error?.message || "目录里还没有可引用的文件" :
          browse ? "输入文件名筛选" + (local.length > 30 || suggestions.data?.more ? " · 仅显示部分结果" : "") :
          (group ? "仅列全组获准的版本" : "引用本次已授权的版本") + " · 按文件名或版本号查找"}</span>
        {matches.map((f, i) => (
          <button type="button" key={"path" in f ? f.path : f.id} className="file-link" id={id + i} role="option" tabIndex={-1}
            aria-selected={i === active} onMouseDown={(e) => e.preventDefault()} onClick={() => choose(f)}>
            {"path" in f ? <>
              <FileIcon name={f.path} />
              <span className="grow">
                <strong>{f.path}</strong>
                <span className="hint">工作目录　{size(f.size)}</span>
              </span>
            </> : "size" in f ? <>
              <FileIcon name={f.name} />
              <span className="grow">
                <strong>{f.name}</strong>
                <span className="hint">{browse && "随附版本　"}{f.sha256.slice(0, 12)}　{size(f.size)}　{showTime(f.created_at, true)}</span>
              </span>
            </> : <>
              <BookOpenCheck size={16} />
              <span className="grow">
                <strong>{skillTitle(f)}</strong> <span className="version">v{f.version}</span>
                <span className="hint">${f.slug}{f.explicit_only && " · 需手动指定"}
                  {!!f.script_count && !canRun && " · 未授权运行脚本"}</span>
              </span>
            </>}
          </button>
        ))}
      </div>
    ),
  }
}
