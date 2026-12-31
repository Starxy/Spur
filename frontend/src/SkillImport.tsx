import { useRef, useState } from "react"
import { Archive, Check, FileArchive, FolderInput, FolderOpen } from "lucide-react"
import { api, skillTitle, useAction, type Skill } from "./api"
import { desktop, type SkillReview } from "./desktop"
import { Busy, Dialog, ErrorNote } from "./shared"
import { PackageFiles } from "./SkillFiles"

type Source = { archive: string } | { files: { path: string; data: string }[] }
type Item = SkillReview | { slug: string; name: string; error: string }
type Inspection = { items: Item[]; ignored: number }
type Saved = Skill & { working?: "kept" | "created" | "unavailable" | "same" }

async function encoded(file: File) {
  const bytes = new Uint8Array(await file.arrayBuffer())
  let raw = ""
  for (let offset = 0; offset < bytes.length; offset += 16384)
    raw += String.fromCharCode(...bytes.subarray(offset, offset + 16384))
  return btoa(raw)
}

async function load(files: File[], zip: boolean) {
  const included = zip ? files : files.filter(file =>
    !file.webkitRelativePath.split("/").some(p => p.startsWith(".") || p === "__pycache__"))
  if (!included.length) throw Error("目录中没有可读取的技能文件。")
  if (included.length > 512 || included.reduce((n, f) => n + f.size, 0) > 6000000)
    throw Error("一次最多选择 512 份文件或 6 MB。可将目录压缩为 ZIP，或分批导入。")
  const source = zip ? { archive: await encoded(included[0]) } : {
    files: await Promise.all(included.map(async f => ({ path: f.webkitRelativePath, data: await encoded(f) }))),
  }
  const info = await api<Inspection>("/skill-import", "POST", source)
  return { source, ...info, ignored: info.ignored + files.length - included.length }
}

export function SkillImport({ saved, compact = false }: { saved?: (value: Saved[]) => void; compact?: boolean }) {
  const [open, show] = useState(false)
  return <>
    <button type="button" className={"secondary" + (compact ? " small" : "")} onClick={() => show(true)}>
      <Archive size={16} />导入技能包
    </button>
    {open && <ImportDialog close={() => show(false)} saved={saved} />}
  </>
}

function ImportDialog({ close, saved }: { close: () => void; saved?: (value: Saved[]) => void }) {
  const action = useAction()
  const [preview, display] = useState<(Inspection & { source: Source })>()
  const [selected, select] = useState<string[]>([])
  const [current, choose] = useState(0)
  const [done, finish] = useState<Saved[]>()
  const directory = useRef<HTMLInputElement>(null)
  const archive = useRef<HTMLInputElement>(null)
  const found = preview?.items[current]
  const focus = found && !("error" in found) ? found : undefined
  const chosen = preview?.items.filter((r): r is SkillReview => !("error" in r) && selected.includes(r.slug)) || []

  function pick(input: HTMLInputElement, zip: boolean) {
    const files = Array.from(input.files || [])
    input.value = ""
    if (!files.length) return
    display(undefined)
    void action.run(() => load(files, zip), data => {
      display(data)
      const changed = data.items.filter(x => !("error" in x) && x.state !== "same")
      const index = data.items.indexOf(changed[0])
      choose(Math.max(0, index))
      select(changed.map(x => x.slug))
    })
  }

  function save() {
    if (!preview || !chosen.length) return
    const selected = chosen.map(({ slug, sha256, previous }) => ({ slug, checksum: sha256, previous: previous?.id ?? null }))
    void action.run(() => api<{ saved: Saved[] }>("/skill-import", "POST", { ...preview.source, selected }),
      value => finish(value.saved))
  }

  return <Dialog title={done ? "已保存技能" : "导入技能包"} close={close} busy={action.busy}
    className={preview && !done ? "skill-package import-packages" : "import-packages"}>
    <div className="dialog-body form-body">
      {done ? <>
        <p>已保存 {done.length} 项。已有分配保持原版本，工具权限请在成员设置中选择。</p>
        {done.map(item => <div className="saved-item" key={item.id}>
          <Check size={17} /><strong>{skillTitle(item)} v{item.version}</strong>
          {item.working === "kept" && <span className="hint">同名工作副本已保留，未覆盖磁盘上的改动。</span>}
          {item.working === "unavailable" && <span className="warn-text">未能创建工作副本。可从已存版本导出 ZIP。</span>}
        </div>)}
      </> : <>
        <input hidden disabled={action.busy} type="file" aria-label="选择技能文件夹" multiple
          ref={node => { directory.current = node; node?.setAttribute("webkitdirectory", "") }}
          onChange={e => pick(e.currentTarget, false)} />
        <input hidden disabled={action.busy} type="file" accept=".zip,application/zip" aria-label="选择技能 ZIP" ref={archive}
          onChange={e => pick(e.currentTarget, true)} />
        {!preview && <p>选择包含 SKILL.md 的文件夹，或一次导入多套技能。保存前可以逐项查看脚本、参考资料和模板。</p>}
        <div className="bundle-choice line">
          <button type="button" className="secondary" disabled={action.busy} onClick={() => directory.current?.click()}>
            <FolderInput size={17} />选择文件夹
          </button>
          <button type="button" className="secondary" disabled={action.busy} onClick={() => archive.current?.click()}>
            <FileArchive size={17} />选择 ZIP
          </button>
          {preview && <span className="hint">已选 {chosen.length} / {preview.items.length}</span>}
        </div>
        {action.busy && <Busy>{preview ? "正在保存…" : "正在检查文件…"}</Busy>}
        {!preview && <div className="bundle-layout">
          <strong><FolderOpen size={16} /> my-skill /</strong>
          <dl>
            <dt>SKILL.md</dt><dd>用途、执行步骤和适用条件</dd>
            <dt>scripts /</dt><dd>可在授权沙箱内运行的 Python 脚本</dd>
            <dt>references /</dt><dd>多份参考文件、题录和 PDF</dd>
            <dt>assets /</dt><dd>配置样例和输出模板</dd>
            <dt>agents /</dt><dd>Codex 调用设置</dd>
          </dl>
        </div>}
        {preview && <>
          {preview.ignored > 0 && <p className="warn-text">{preview.ignored} 项隐藏文件或非技能文件未导入。</p>}
          <div className="bundle-picker" aria-label="待导入技能">
            {preview.items.map((item, i) => {
              const blocked = "error" in item
              return <div className="bundle-row" key={item.slug}>
                <input type="checkbox" checked={selected.includes(item.slug)} disabled={blocked || action.busy}
                  aria-label={"选择 " + skillTitle(item)}
                  onChange={e => select(e.target.checked ? [...selected, item.slug] : selected.filter(s => s !== item.slug))} />
                <button type="button" aria-pressed={current === i} onClick={() => choose(i)}>
                  <strong>{skillTitle(item)}</strong>
                  <span>{blocked ? "需处理" : item.state === "new" ? "新增" : item.state === "same" ? "已保存" : "保存新版"}</span>
                </button>
              </div>
            })}
          </div>
          {found && "error" in found && <ErrorNote message={found.error} />}
          {focus && <>
            <p><strong>{skillTitle(focus)}</strong>　<code>{focus.slug}</code>　{focus.count} 份文件
              {focus.explicit_only && " · 仅手动点名"}<span className="hint">{focus.description}</span></p>
            {!!focus.required_slugs?.length && <span className="hint">
              分配前需要原版 {focus.required_slugs.join("、")}。未安装时请一并导入。
            </span>}
            {focus.notes?.map(note => <span key={note} className="hint">{note}</span>)}
            <PackageFiles key={focus.sha256} files={focus.files} changed />
            {!!focus.removed.length && <span className="warn-text">移除 {focus.removed.join("、")}</span>}
          </>}
        </>}
        <p className="hint">{desktop && "会在 ~/.spur/skills 创建缺少的工作副本。"}保存不会执行脚本或授权工具。</p>
        <ErrorNote message={action.error} />
      </>}
    </div>
    <div className="actions">
      {done ? <button type="button" className="primary" onClick={() => { saved?.(done); close() }}>完成</button> :
        <>
          <button className="secondary" type="button" disabled={action.busy} onClick={close}>取消</button>
          {preview && <button className="primary" type="button" disabled={action.busy || !chosen.length} onClick={save}>
            保存 {chosen.length} 项技能
          </button>}
        </>}
    </div>
  </Dialog>
}
