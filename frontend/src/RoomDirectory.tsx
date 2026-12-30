import { useEffect, useState } from "react"
import { useQuery } from "@tanstack/react-query"
import { ArrowUpRight, Folder, FolderOpen, FolderPlus, History, RotateCcw } from "lucide-react"
import { active, api, showTime, useAction, type Room } from "./api"
import { desktop as host, local, type DirectoryAccess, type DirectoryPick } from "./desktop"
import { Busy, Confirm, Copy, Dialog, ErrorNote } from "./shared"
import "./room-directory.css"

const desktop = host

type FileChange = {
  id: string
  path: string
  author: string
  edited: number
  created_at: string
  reverted_at: string | null
}

export function directoryLabel(room: Room) {
  const d = room.directory
  return !d ? "未设置目录" : d.desktop_only ? "目录仅桌面端可用" :
    d.access === "read" ? "目录只读" : "可修改目录文件"
}

export function useDirectoryChoice(initial: DirectoryAccess = "write") {
  const [choice, choose] = useState<DirectoryPick>()
  const [access, allow] = useState(initial)
  const [empty, fresh] = useState(false)
  const action = useAction()
  useEffect(() => {
    const token = choice?.token
    return () => { if (token) void desktop?.discardRoomFolder(token) }
  }, [choice])
  function select() {
    if (!desktop) return
    void action.run(() => local(desktop.pickRoomFolder()), (selection) => {
      if (!selection) return
      choose(selection)
      fresh(false)
    })
  }
  function reset(createEmpty: boolean) {
    choose(undefined)
    fresh(createEmpty)
    allow(initial)
    action.setError("")
  }
  return { choice, select, access, allow, empty, reset, ...action }
}

type Choice = ReturnType<typeof useDirectoryChoice>

function Access({ field }: { field: Choice }) {
  return <div className="line directory-access">
    <span>成员权限</span>
    <div className="segments" role="group" aria-label="成员目录权限">
      <button type="button" aria-pressed={field.access === "read"} disabled={field.busy}
        onClick={() => field.allow("read")}>只读</button>
      <button type="button" aria-pressed={field.access === "write"} disabled={field.busy}
        onClick={() => field.allow("write")}>可修改</button>
    </div>
  </div>
}

export function NewRoomDirectory({ field }: { field: Choice }) {
  return <section className="create-directory">
    <div className="line">
      <strong className="grow">工作目录</strong>
      {field.choice && <button type="button" className="quiet" disabled={field.busy}
        onClick={() => field.reset(false)}>用新目录</button>}
      {desktop && <button type="button" className="link" onClick={field.select} disabled={field.busy}>
        <FolderOpen size={15} />{field.choice ? "更换目录" : "选择已有目录"}
      </button>}
    </div>
    {field.choice ? <>
      <div className="directory-path">{field.choice.path}</div>
      <Access field={field} />
      <p className="hint">成员可按需读取目录和子目录中的文件，内容会发给其模型。{field.access === "write" && "改稿直接写回原件。"}</p>
    </> : <p className="hint">自动创建一个空文件夹，成员可在此读写文档。</p>}
    <ErrorNote message={field.error} />
  </section>
}

export function RoomDirectoryButton({ room }: { room: Room }) {
  const [visible, show] = useState(false)
  const folder = room.directory
  const path = folder && !folder.desktop_only && folder.path
  return <>
    <button type="button" aria-label="工作目录" aria-haspopup="dialog" title={path ? path + " · " + directoryLabel(room) : directoryLabel(room)}
      className="room-directory-button" onClick={() => show(true)}>
      <Folder size={17} />
      <span>{folder && !folder.desktop_only && folder.access === "read" ? "只读目录" : "工作目录"}</span>
    </button>
    {visible && <DirectoryDialog room={room} close={() => show(false)} />}
  </>
}

function DirectoryDialog({ room, close }: { room: Room; close: () => void }) {
  const [initial] = useState(room)
  const [undo, restore] = useState<FileChange>()
  const folder = initial.directory
  const saved = folder && !folder.desktop_only ? folder : undefined
  const field = useDirectoryChoice(saved?.access)
  const stale = room.revision !== initial.revision || room.directory?.desktop_only !== folder?.desktop_only
  const editable = !!desktop && initial.stage !== "archived" && !stale
  const changed = field.empty || !!field.choice || (!!saved && field.access !== saved.access)
  const path = field.choice?.path || (!field.empty && saved?.path)
  const live = room.posts.some(p => p.deliveries.some(t => active(t.status)))
  const changes = useQuery({
    queryKey: ["directory-changes", initial.id, saved?.id],
    queryFn: () => api<FileChange[]>("/rooms/" + initial.id + "/changes"),
    enabled: !!saved && !stale,
    refetchInterval: live ? 1400 : false,
  })
  function save() {
    if (!desktop || !editable || !changed) return
    void field.run(() => local(desktop.changeRoomFolder(initial.id, initial.revision,
      field.choice?.token || null, field.access, field.empty)), close)
  }
  return <Dialog title="工作目录" close={close} className="room-directory-dialog" busy={field.busy}>
    <div className="dialog-body">
      {folder?.desktop_only ? <p>请在 Spur 桌面端打开此目录。</p> : <>
        <div className="directory-location">
          <FolderOpen size={22} />
          <div className="grow">
            <strong>{field.empty ? "新建空目录" : field.choice ? "即将使用" : saved ? "当前目录" : "尚未选择目录"}</strong>
            {path && <p className="directory-path">{path}</p>}
          </div>
        </div>
        <div className="line directory-commands">
          {desktop && saved && !field.choice && !field.empty &&
            <button type="button" data-focus className="secondary" disabled={field.busy}
              onClick={() => field.run(() => local(desktop.openRoomFolder(initial.id)))}>
              打开文件夹<ArrowUpRight size={15} />
            </button>}
          {editable && <button type="button" className="link" disabled={field.busy}
            onClick={field.select}>{saved || field.choice ? "更换目录" : "选择已有目录"}</button>}
          {editable && !field.empty && (!saved?.managed || field.choice) &&
            <button type="button" className="quiet" disabled={field.busy} onClick={() => field.reset(true)}>
              <FolderPlus size={15} />新建空目录
            </button>}
          {path && <Copy value={path} label="复制路径" />}
        </div>
        {editable && (saved || field.choice || field.empty) ? <Access field={field} /> :
          saved && <strong>{directoryLabel(initial)}</strong>}
        <p className="hint directory-scope">当前成员可按需读取目录和子目录中的文件，内容会发给各自的模型。
          {field.access === "write" && "修改直接保存，改前版本保存在本机。"}
        </p>
        <details className="directory-formats">
          <summary>文件格式与范围</summary>
          <p>支持 UTF-8 文本、Markdown、CSV、代码等。Word 和 PowerPoint 可替换段内文字，Excel 和 PDF 仅读取文字。单个文件最多 8 MiB。</p>
          <p>隐藏文件和链接会跳过。单聊、独立复核不使用这个目录。</p>
        </details>
        {changed ? <p className="note">保存后，成员从新会话开始。{live && "正在进行的工作将停止。"}
          旧队列会取消，聊天记录和原目录文件保留。</p> :
          saved && !stale && <section className="directory-log">
            <h3><History size={16} />成员的文件改动</h3>
            {changes.isPending ? <Busy /> : changes.isError ?
              <ErrorNote message={changes.error.message}><button className="link" onClick={() => changes.refetch()}>重试</button></ErrorNote> :
              !changes.data.length ? <p className="hint">还没有文件改动。</p> :
              changes.data.map(item => <div className="line" key={item.id}>
                <span className="grow">
                  <strong>{item.path}</strong>
                  <span className="hint">{item.author} · {item.edited ? "修改" : "新建"} · {showTime(item.created_at, true)}</span>
                </span>
                {item.reverted_at ? <span className="hint">已还原</span> :
                  !!item.edited && room.stage === "active" && saved.access === "write" &&
                  <button className="quiet" disabled={field.busy} onClick={() => restore(item)}>
                    <RotateCcw size={14} />还原
                  </button>}
              </div>)}
          </section>}
      </>}
      <ErrorNote message={stale ? "目录或成员已变化，请重新打开。" : field.error} />
    </div>
    {changed && editable && <div className="actions">
      <button type="button" className="secondary" onClick={() => field.reset(false)} disabled={field.busy}>取消更改</button>
      <button type="button" className="primary" onClick={save} disabled={field.busy}>
        {field.busy && <Busy />}保存更改
      </button>
    </div>}
    {undo && <Confirm title="还原这次修改？" label="还原文件" close={() => restore(undefined)} onConfirm={async () => {
      await api("/rooms/" + initial.id + "/changes/" + undo.id + "/restore", "POST", { revision: initial.revision })
    }}>
      <p className="pre">将 {undo.path} 恢复到 {undo.author} 修改前的版本。文件有更新时不会覆盖。</p>
    </Confirm>}
  </Dialog>
}
