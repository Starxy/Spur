import { useQuery } from "@tanstack/react-query"
import { DesktopFolders } from "./DesktopFolders"
import { Discovery } from "./Discovery"
import { desktop } from "./desktop"
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react"
import {
  Check,
  Download,
  Eye,
  FileCode2,
  FileImage,
  FileText,
  FileUp,
  Files,
  FolderOpen,
  ShieldCheck,
  Table2,
} from "lucide-react"
import {
  active,
  api,
  fileBlob,
  labels,
  modelLabel,
  names,
  refresh,
  showTime,
  size,
  upload,
  useAction,
  type Conversation,
  type Material,
  type Member,
  type StoredFile,
} from "./api"
import { Busy, Dialog, ErrorNote, SearchBox, type Desk, type SourceLocation } from "./shared"

const accepted = ".pdf,.docx,.xlsx,.pptx,.md,.txt,.csv,.tsv,.json,.jsonl,.log,.yaml,.yml,.py,.r,.jl,.js,.ts,.tex,.bib,.ris,.sql,.toml"
const limit = "支持可提取文字的 PDF、DOCX、XLSX、PPTX 和 UTF-8 文本、表格、代码。单份最多 8 MiB。"
export const documentFile = /\.(pdf|docx|xlsx|pptx)$/i

function DocumentHint({ name }: { name: string }) {
  if (!documentFile.test(name)) return null
  if (/\.xlsx$/i.test(name)) return (
    <p className="hint">显示单元格原始值，可能含隐藏内容或日期序号。公式未重算，缓存值请核对原件。</p>
  )
  return <p className="hint">仅显示提取到的文字。图表和排版请核对原{ /\.pdf$/i.test(name) ? " PDF" : "文件" }。</p>
}

export function FileIcon({ name }: { name: string }) {
  const ext = name.split(".").at(-1)!.toLowerCase()
  const [Icon, color] = ["csv", "tsv", "xlsx"].includes(ext)
    ? [Table2, "sheet"]
    : ["jpg", "jpeg", "webp", "png", "svg"].includes(ext)
      ? [FileImage, "violet"]
      : ["py", "r", "jl", "sql", "ts", "js", "json"].includes(ext)
        ? [FileCode2, "blue"]
        : [FileText, ext === "pdf" ? "red" : "blue"]
  return (
    <span className={"file-icon " + color}>
      <Icon size={18} />
    </span>
  )
}

export function DownloadFile({
  file,
  original = false,
  children,
}: {
  file: StoredFile
  original?: boolean
  children?: ReactNode
}) {
  const [error, setError] = useState("")
  const [loading, setLoading] = useState(false)
  async function download() {
    setError("")
    setLoading(true)
    try {
      const blob = await fileBlob(file.id, original ? "materials" : "artifacts")
      const url = URL.createObjectURL(blob)
      const link = document.createElement("a")
      link.href = url
      link.download = file.name.split("/").at(-1)!
      link.click()
      setTimeout(() => URL.revokeObjectURL(url), 10000)
    } catch (e) {
      setError(e instanceof Error ? e.message : "下载失败，请重试。")
    } finally {
      setLoading(false)
    }
  }
  return (
    <>
      <button
        className={children ? "secondary" : "file-link"}
        disabled={loading}
        onClick={download}
        title={"下载 " + file.name}
      >
        {!children && (
          <>
            <FileIcon name={file.name} />
            <span className="grow">
              <strong>{file.name}</strong>
              <span className="hint">{size(file.size)}</span>
            </span>
          </>
        )}
        {loading ? <Busy /> : <Download size={15} />}
        {children}
      </button>
      <ErrorNote message={error} />
    </>
  )
}

export function ResultFile({ file }: { file: StoredFile }) {
  const [open, setOpen] = useState(false)
  const image = /\.(png|jpe?g|webp)$/i.test(file.name)
  const canShow = image || documentFile.test(file.name) || file.size <= 2 * 1024 * 1024
  return (
    <div className="result-file">
      <DownloadFile file={file} />
      {canShow && (
        <button className="link small" aria-label={"预览 " + file.name} onClick={() => setOpen(true)}>
          <Eye size={14} />
          预览
        </button>
      )}
      {open && <OutputPreview file={file} image={image} close={() => setOpen(false)} />}
    </div>
  )
}

function OutputPreview({ file, image, close }: { file: StoredFile; image: boolean; close: () => void }) {
  const [source, setSource] = useState("")
  const data = useQuery({
    queryKey: ["output", file.id],
    queryFn: async () => {
      if (documentFile.test(file.name)) {
        const preview = await api<{ text: string; sha256: string }>("/artifacts/" + file.id + "/preview")
        if (preview.sha256 !== file.sha256) throw Error("文件版本与提交记录不符，未显示内容。")
        return preview.text
      }
      const blob = await fileBlob(file.id, "artifacts")
      if (image) return blob
      try {
        return new TextDecoder("utf-8", { fatal: true }).decode(await blob.arrayBuffer())
      } catch {
        throw new Error("无法按 UTF-8 显示。可以下载原文件核对。")
      }
    },
  })
  useEffect(() => {
    if (!(data.data instanceof Blob)) return
    const format = file.name.split(".").at(-1)!.toLowerCase().replace("jpg", "jpeg")
    const url = URL.createObjectURL(data.data.slice(0, data.data.size, "image/" + format))
    setSource(url)
    return () => URL.revokeObjectURL(url)
  }, [data.data, file.name])
  return (
    <Dialog
      className="preview"
      title={
        <>
          <FileIcon name={file.name} />
          <span className="ellipsis">{file.name}</span>
        </>
      }
      close={close}
    >
      <div className="dialog-body">
        {data.isPending ? (
          <Busy>读取文件…</Busy>
        ) : data.isError ? (
          <ErrorNote message={data.error.message}>
            <button className="link" onClick={() => data.refetch()}>重试</button>
          </ErrorNote>
        ) : typeof data.data === "string" ? (
          <>
            <DocumentHint name={file.name} />
            <pre tabIndex={0}>{data.data}</pre>
          </>
        ) : (
          source && <img className="output-image" src={source} alt={file.name} />
        )}
      </div>
      <div className="actions">
        <span className="hint grow">
          提交版本 {file.sha256.slice(0, 10)}　{size(file.size)}
        </span>
        <DownloadFile file={file}>下载文件</DownloadFile>
      </div>
    </Dialog>
  )
}

// The worker reports Unicode code points. String.slice uses UTF-16 code units.
function sourceSpan(text: string, at: SourceLocation) {
  if ("line" in at) {
    let line = 0
    for (const match of text.matchAll(/[^\r\n]*(?:\r\n|\r|\n|$)/g)) {
      if (++line === at.line) return [match.index, match.index + match[0].replace(/[\r\n]+$/, "").length]
    }
    return
  }
  let offset = 0
  let start = 0
  let i = 0
  for (const char of text) {
    if (i === at.start) {
      start = offset
      if ("excerpt" in at)
        return text.startsWith(at.excerpt, start) ? [start, start + at.excerpt.length] : undefined
    }
    offset += char.length
    i++
    if ("end" in at && i === at.end && at.start < at.end) return [start, offset]
  }
}

function SourceText({ text, location }: { text: string; location?: SourceLocation }) {
  const span = useMemo(() => location && sourceSpan(text, location), [text, location])
  const mark = useRef<HTMLElement>(null)
  useEffect(() => {
    mark.current?.scrollIntoView({ block: "center" })
  }, [span])
  if (!span) return (
    <>
      {location && <p className="warn-text">未能定位记录中的片段，请对照原件。</p>}
      <pre tabIndex={0}>{text}</pre>
    </>
  )
  const [start, end] = span
  return (
    <pre tabIndex={0}>{text.slice(0, start)}<mark ref={mark}>{text.slice(start, end)}</mark>{text.slice(end)}</pre>
  )
}

export function Preview({ file, close, location }: { file: Material; close: () => void; location?: SourceLocation }) {
  const data = useQuery({
    queryKey: ["file", file.id],
    queryFn: () => api<{ text: string; sha256: string }>("/materials/" + file.id),
  })
  return (
    <Dialog
      title={
        <>
          <FileIcon name={file.name} />
          <span className="ellipsis" title={file.name}>
            {file.name}
          </span>
        </>
      }
      close={close}
      className="preview"
    >
      <div className="dialog-body">
        {data.isPending ? (
          <Busy>读取原件…</Busy>
        ) : data.isError ? (
          <ErrorNote message={data.error.message}>
            <button className="link" onClick={() => data.refetch()}>
              重试
            </button>
          </ErrorNote>
        ) : location && location.sha256 !== data.data.sha256 ? (
          <ErrorNote message="原件版本与记录不符，未显示片段。" />
        ) : (
          <>
            <DocumentHint name={file.name} />
            <SourceText text={data.data.text} location={location} />
          </>
        )}
      </div>
      <div className="actions">
        <details className="grow">
          <summary>文件版本 · {file.sha256.slice(0, 10)}</summary>
          <div className="hint">
            {showTime(file.created_at, true)}　{size(file.size)}
            <br />
            SHA-256　{file.sha256}
          </div>
        </details>
        <DownloadFile file={file} original>
          下载原件
        </DownloadFile>
      </div>
    </Dialog>
  )
}

export function Import({
  onAdded,
  label = "上传材料",
  secondary = false,
}: {
  onAdded?: (items: Material[]) => void
  label?: string
  secondary?: boolean
}) {
  const input = useRef<HTMLInputElement>(null)
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState("")
  const [error, setError] = useState("")
  async function add(files: File[]) {
    if (!files.length || busy) return
    setNotice("")
    setError("")
    setBusy(true)
    const added: Material[] = []
    const errors = []
    for (const file of files) {
      try {
        added.push(await upload(file))
      } catch (e) {
        errors.push(file.name + "　" + (e instanceof Error ? e.message : "上传失败。"))
      }
    }
    await refresh()
    if (added.length) {
      setNotice(added.length + " 份已存入材料库。" + (onAdded ? "确认授权后才可读取。" : "尚未新增授权。"))
      onAdded?.(added)
    }
    setError(errors.join("　"))
    setBusy(false)
  }
  return (
    <div className="import">
      <input
        hidden
        ref={input}
        type="file"
        aria-label="选择本地材料"
        multiple
        accept={accepted}
        onChange={(e) => {
          void add(Array.from(e.target.files || []))
          e.target.value = ""
        }}
      />
      <button
        type="button"
        className={secondary ? "secondary" : "primary"}
        disabled={busy}
        onClick={() => input.current?.click()}
      >
        {busy ? <Busy /> : <FileUp size={16} />}
        {label}
      </button>
      {notice && (
        <p className="hint" role="status">
          {notice}
        </p>
      )}
      <ErrorNote message={error} />
    </div>
  )
}

export function MaterialLink({ file, desk }: { file: Material; desk: Desk }) {
  return (
    <button type="button" className="file-link" onClick={() => desk.preview(file.id)} title={file.name}>
      <FileIcon name={file.name} />
      <span className="grow">
        <strong>{file.name}</strong>
        <span className="hint">
          {size(file.size)}　{file.sha256.slice(0, 8)}
        </span>
      </span>
    </button>
  )
}

export function Library({ desk }: { desk: Desk }) {
  const [keyword, setKeyword] = useState("")
  const [saved, notice] = useState("")
  const files = desk.data.materials.filter((m) => m.name.toLowerCase().includes(keyword.toLowerCase().trim()))
  return (
    <div className="page-scroll">
      <div className="page">
        <div className="heading">
          <h1>材料库</h1>
          <div className="library-tools">
            <Discovery added={name => { notice(name); setKeyword("") }} />
            <Import />
          </div>
        </div>
        {saved && <p role="status" className="success pre">{saved} 已存入材料库，尚未授权。</p>}
        {desktop && <DesktopFolders mode="source" desk={desk} />}
        {!desk.data.materials.length ? (
          <div className="empty-view">
            <FolderOpen size={36} strokeWidth={1.5} />
            <h3>还没有材料</h3>
            <p>材料保存在本机，按成员授权。{limit}</p>
          </div>
        ) : (
          <>
            <SearchBox hint="按文件名查找" value={keyword} set={setKeyword} />
            <div className="list">
              {files.map((f) => (
                <div className="library-row" key={f.id}>
                  <MaterialLink file={f} desk={desk} />
                  <time dateTime={f.created_at} className="hint">{showTime(f.created_at, true)}</time>
                  <button className="link" onClick={() => desk.preview(f.id)}>
                    预览
                  </button>
                </div>
              ))}
            </div>
            {!files.length && <p className="empty">没有匹配的材料。</p>}
            <details className="hint footnote">
              <summary>支持的文件和版本</summary>
              <p>{limit} 同名文件按版本分别保存，按成员授权。</p>
            </details>
          </>
        )}
      </div>
    </div>
  )
}

export function AccessEditor({
  desk,
  chat,
  member,
  stale: pending,
  close,
}: {
  desk: Desk
  chat: Conversation
  member: Member
  stale: boolean
  close: () => void
}) {
  const [initial] = useState(chat)
  const [recipient] = useState(member)
  const [selected, setSelected] = useState<string[]>(initial.materials)
  const [keyword, setKeyword] = useState("")
  const save = useAction()
  const added = selected.filter((id) => !initial.materials.includes(id))
  const removed = initial.materials.filter((id) => !selected.includes(id))
  const stale = pending || initial.revision !== chat.revision || initial.session_id !== chat.session_id
  const affected = chat.turns.filter(t => t.session_id === initial.session_id && (
    (active(t.status) && t.status !== "stopping") || t.status === "blocked" || t.status === "unknown"
  ))
  const files = desk.data.materials.filter((m) => m.name.toLowerCase().includes(keyword.trim().toLowerCase()))
  function toggle(id: string) {
    setSelected((prev) => (prev.includes(id) ? prev.filter((s) => s !== id) : [...prev, id]))
  }
  return (
    <Dialog title="单聊材料授权" close={close} busy={save.busy} className="access">
      <div className="dialog-body">
        <div className="recipient">
          <ShieldCheck size={19} />
          <div>
            <strong>
              {recipient.name}　{names[recipient.runtime]} · {modelLabel(recipient, desk.data)}
            </strong>
            <p>
              成员可联网、使用终端和读写工作区内的副本，原件不变。
              仅限这段单聊。发送时，所选模型服务可读取这些材料。
            </p>
          </div>
        </div>
        <div className="filter-bar">
          <SearchBox value={keyword} set={setKeyword} hint="查找材料" />
          <Import
            secondary
            label="上传文件"
            onAdded={(items) => {
              setSelected((s) => [...new Set([...s, ...items.map((i) => i.id)])])
              setKeyword("")
            }}
          />
        </div>
        <div className="access-files">
          {files.map((f) => (
            <div className="access-file" key={f.id}>
              <label>
                <input
                  type="checkbox"
                  checked={selected.includes(f.id)}
                  onChange={() => toggle(f.id)}
                  aria-label={"授权 " + f.name + " " + f.sha256.slice(0, 8)}
                />
                <FileIcon name={f.name} />
                <span className="grow">
                  <strong>{f.name}</strong>
                  <span className="hint">
                    {size(f.size)}　{f.sha256.slice(0, 8)}　{showTime(f.created_at)}
                  </span>
                </span>
              </label>
              <button className="link" onClick={() => desk.preview(f.id)}>
                预览
              </button>
            </div>
          ))}
          {!files.length && (
            <div className="empty-view compact">
              <Files size={26} />
              <p>{keyword ? "没有匹配的材料。" : "上传文件，再勾选需要授权的材料。"}</p>
            </div>
          )}
        </div>
        <p className="hint footnote">{limit}</p>
        {removed.length > 0 && (
          <div className="change-impact" aria-live="polite">
            <div className="warning note">
              将收回 {removed.length} 份材料。新会话不带入历史内容。你仍可回看旧记录，无法撤回此前已交给模型的副本。
            </div>
            {affected.length ? <section>
              <h3>受影响的消息 · {affected.length}</h3>
              {affected.map(t => <div className="impact-work" key={t.id}>
                <span className="grow">{t.body.length > 160 ? t.body.slice(0, 160) + "…" : t.body}</span>
                <span>{labels[t.status]}</span>
              </div>)}
              <p className="hint">排队消息会取消，正在执行的工作会请求中断。旧会话无法重试，送达情况不明的消息请核对原记录。</p>
            </section> : <p className="hint">没有需要停止的工作。</p>}
          </div>
        )}
        {!removed.length && added.length > 0 && (
          <p className="hint footnote">授权会从下一条新消息开始生效，当前会话可以接着用。</p>
        )}
        <ErrorNote
          message={
            stale
              ? "授权或成员设置已变化。请关闭并重新打开。"
              : selected.length > 12
                ? "每段单聊最多授权 12 份。"
                : save.error
          }
        />
      </div>
      <div className="actions">
        <span className="grow hint">
          已选 {selected.length} / 12
          {!!selected.length && (
            <button className="link small" onClick={() => setSelected([])}>
              清空
            </button>
          )}
        </span>
        <button className="secondary" disabled={save.busy} onClick={close}>
          取消
        </button>
        <button
          className={removed.length ? "danger" : "primary"}
          disabled={save.busy || stale || selected.length > 12 || (!added.length && !removed.length)}
          onClick={() =>
            save.run(
              () =>
                api("/chats/" + chat.id + "/access", "PUT", {
                  revision: initial.revision,
                  materials: selected,
                  reviewed_turns: removed.length ? Object.fromEntries(affected.map(t => [t.id, t.status])) : undefined,
                }),
              close
            )
          }
        >
          {save.busy ? <Busy /> : <Check size={15} />}
          {removed.length ? (added.length ? "确认更改授权" : "确认收回") : "确认授权"}
        </button>
      </div>
    </Dialog>
  )
}
