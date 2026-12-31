import { useState } from "react"
import { useQuery } from "@tanstack/react-query"
import { FolderDown, FolderOpen, FolderSync, FolderUp, Unplug } from "lucide-react"
import { size, useAction } from "./api"
import { desktop, local, type FolderMode, type FolderReview, type RegisteredFolder } from "./desktop"
import { Busy, Confirm, Dialog, ErrorNote, type Desk } from "./shared"
import "./folders.css"

function Review({ initial, done, close }: {
  initial: FolderReview; done: (message: string) => void; close: () => void
}) {
  const [draft, set] = useState(initial)
  const [label, rename] = useState(draft.label)
  const [names, choose] = useState<string[]>([])
  const action = useAction()
  const inputs = draft.mode === "source"
  const total = draft.files.reduce((sum, f) => sum + (names.includes(f.name) ? f.size : 0), 0)
  const tooLarge = total > 32 * 1024 * 1024
  function cancel() {
    void desktop!.discardFolder(draft.token)
    close()
  }
  function refresh() {
    void action.run(() => local(desktop!.inspectFolder(draft.mode, draft.key, draft.token)), next => {
      if (next) {
        set(next)
        choose([])
      }
    })
  }
  function confirm() {
    void action.run(() => local(desktop!.confirmFolder(draft.token, label.trim(), names)), result =>
      done(inputs
        ? "已将 " + result.materials.length + " 份原件存入材料库。请在会话中按版本授权。"
        : "已登记「" + label.trim() + "」。请在成员设置中选择这个交付目录。")
    )
  }
  return (
    <Dialog className="folder-review" title={inputs ? "选择要导入的原件" : "登记交付目录"} close={cancel} busy={action.busy}>
      <div className="dialog-body form-body">
        <p className="folder-location"><FolderOpen size={17} /><span>{draft.directory}</span></p>
        {draft.key ? <strong>{label}</strong> :
          <label>目录用途名称<input data-focus value={label} maxLength={40} onChange={e => rename(e.target.value)} /></label>}
        {inputs ? (
          <>
            <p className="hint">
              只查看当前一层。每次最多 12 份、合计 32 MiB。导入保留旧版，成员授权另选。
              {draft.skipped > 0 && " 已跳过 " + draft.skipped + " 个子目录、链接或不支持的项目。"}
            </p>
            {draft.files.length ? (
              <div className="source-choices">
                {draft.files.map(file => {
                  const selected = names.includes(file.name)
                  const current = file.state === "same"
                  return (
                    <label key={file.name} className="source-choice">
                      <input type="checkbox" checked={selected} aria-label={"导入 " + file.name}
                        disabled={current || (!selected && names.length >= 12)}
                        onChange={() => choose(selected ? names.filter(n => n !== file.name) : [...names, file.name])} />
                      <span className="grow">
                        {file.name}
                        <span className="hint">{size(file.size)} · SHA-256 {file.sha256.slice(0, 12)}</span>
                      </span>
                      <span className={file.state === "changed" ? "warn-text" : "hint"}>
                        {current ? "已入库" : file.state === "changed" ? "有新版" : "新增"}
                      </span>
                    </label>
                  )
                })}
              </div>
            ) : <p>没有可导入的文件。请选有可提取文字的 PDF、DOCX、XLSX、PPTX 或 UTF-8 文件的目录。</p>}
          </>
        ) : (
          <>
            <p>获准成员可在这个目录的 <strong>Spur-交付</strong> 子目录新建结果文件。每轮单独存放，不能读取目录、覆盖已有文件或导出程序。</p>
            <p className="hint">成员只会收到用途名称。请留意文件夹是否与他人共享或同步到云端。登记后还需在成员设置中授权，课题委托另选。</p>
          </>
        )}
        <ErrorNote message={tooLarge ? "所选文件超过 32 MiB，请分批导入。" : action.error} />
      </div>
      <div className="actions">
        {inputs && <button className="link" type="button" disabled={action.busy} onClick={refresh}>重新核对</button>}
        <span className="grow" />
        <button type="button" className="secondary" disabled={action.busy} onClick={cancel}>取消</button>
        <button type="button" className="primary" disabled={action.busy || !label.trim() || (inputs && (!names.length || tooLarge))} onClick={confirm}>
          {action.busy && <Busy />}{inputs ? "导入 " + names.length + " 份" : "登记目录"}
        </button>
      </div>
    </Dialog>
  )
}

export function DesktopFolders({ desk, mode }: { desk: Desk; mode: FolderMode }) {
  const action = useAction()
  const read = mode === "source"
  const [review, show] = useState<FolderReview>()
  const [revoke, disconnect] = useState<RegisteredFolder>()
  const [status, set] = useState("")
  const result = useQuery({ queryKey: ["desktop-folders"], queryFn: () => local(desktop!.folders()) })
  const items = result.data?.filter(f => f.mode === mode)
  const Icon = read ? FolderDown : FolderUp
  function inspect(key?: string) {
    set("")
    void action.run(() => local(desktop!.inspectFolder(mode, key)), value => { if (value) show(value) })
  }
  function users(folder: RegisteredFolder) {
    const names = desk.data.members.filter(m => m.tools.includes(folder.id)).map(m => m.name)
    return names.length ? names.join("、") : "尚未分配"
  }
  return (
    <section className="desktop-folders" aria-label={read ? "材料目录" : "交付目录"}>
      <div className="line">
        <div className="grow">
          <h3>{read ? "本机材料目录" : "本机交付目录"}</h3>
          <span className="hint">{read ? "按需检查新版本，勾选后入库。" : "指定结果的保存位置。成员只能新建，不能读取或覆盖。"}</span>
        </div>
        <button type="button" className={read ? "secondary" : "primary"} disabled={action.busy} onClick={() => inspect()}>
          <Icon size={16} />{read ? "从目录导入" : "选择交付目录"}
        </button>
      </div>
      {action.busy && <Busy>正在核对目录…</Busy>}
      <ErrorNote message={result.error?.message || action.error}>
        <button type="button" className="link" onClick={() => { action.setError(""); void result.refetch() }}>刷新列表</button>
      </ErrorNote>
      {status && <p role="status" className="success">{status}</p>}
      {items?.map(item => (
        <div key={item.id} className="registered-folder line">
          <div className="grow">
            <strong>{item.label}</strong>
            <span className="hint">{item.path}</span>
            <span className="hint">{read ? "已导入 " + item.inputs + " 个文件" : users(item) + " · 已导出 " + item.exports + " 份"}</span>
          </div>
          <button type="button" className="link" disabled={action.busy}
            onClick={() => action.run(() => local(desktop!.openFolder(item.id)))}>
            <FolderOpen size={15} />打开
          </button>
          {read && <button type="button" className="link" onClick={() => inspect(item.id)} disabled={action.busy}>
            <FolderSync size={15} />检查新版
          </button>}
          <button type="button" className="quiet" onClick={() => disconnect(item)}>
            <Unplug size={15} />{read ? "断开" : "撤回"}
          </button>
        </div>
      ))}
      {!read && <p className="hint">请在成员设置里先允许保存文件，再选择交付目录。课题委托按人单独授权，群聊不继承。</p>}
      {review && <Review initial={review} close={() => show(undefined)} done={message => { show(undefined); set(message) }} />}
      {revoke && (
        <Confirm title={read ? "断开材料目录" : "撤回导出权限"} label={read ? "确认断开" : "确认撤回"} danger
          close={() => disconnect(undefined)} onConfirm={async () => {
            await local(desktop!.revokeFolder(revoke.id))
            set(read ? "已断开目录，入库版本保持不变。" : "已撤回权限，交付文件保留原样。")
          }}>
          <p><strong>{revoke.label}</strong></p>
          <p>{read
            ? "不再通过此目录检查新版本。已入库的材料和会话中的原有授权会保留。"
            : "成员不能再向这个目录导出文件。已导出的文件和历史记录会保留。成员仍可使用其余已授权工具。"}</p>
        </Confirm>
      )}
    </section>
  )
}
