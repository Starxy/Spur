import { useEffect, useRef, useState } from "react"
import { useQuery } from "@tanstack/react-query"
import { Code2, FileText, FolderOpen, Files } from "lucide-react"
import { api, size, skillTitle, useAction, type Skill } from "./api"
import { desktop, local, type SavedSkill, type SkillAsset, type SkillReview } from "./desktop"
import { Busy, Dialog, ErrorNote } from "./shared"
import "./skills.css"

const statuses = { new: "新增", same: "", changed: "已改" }

type Asset = SkillAsset & { text?: string; state?: keyof typeof statuses }
export function PackageFiles({ files, id, changed = false }: { files: Asset[]; id?: string; changed?: boolean }) {
  const [file, select] = useState("SKILL.md")
  const list = [...files].sort((a, b) => Number(b.path === "SKILL.md") - Number(a.path === "SKILL.md"))
  const chosen = list.find(f => f.path === file) ?? list[0]
  const tree = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const list = tree.current
    const active = list?.querySelector<HTMLButtonElement>('button[aria-pressed="true"]')
    if (!list || !active) return
    const resize = new ResizeObserver(() => {
      const bounds = list.getBoundingClientRect()
      const target = active.getBoundingClientRect()
      if (target.top < bounds.top) list.scrollTop += target.top - bounds.top - 6
      else if (target.bottom > bounds.bottom) list.scrollTop += target.bottom - bounds.bottom + 6
    })
    resize.observe(list)
    return () => resize.disconnect()
  }, [chosen.path])
  const index = files.findIndex(f => f.path === chosen.path)
  const result = useQuery({
    queryKey: ["skill-file", id, chosen.sha256, index],
    queryFn: () => api<SkillAsset & { text: string }>("/skills/" + id + "/files/" + index),
    enabled: !!id && chosen.text === undefined,
    staleTime: Infinity,
  })
  return (
    <div className="package-browser">
      <div ref={tree} className="skill-tree" aria-label="技能文件">
        {list.map(f => {
          const Script = f.path.startsWith("scripts/") ? Code2 : FileText
          return (
            <button key={f.path} type="button" aria-pressed={chosen.path === f.path}
              onClick={() => select(f.path)}>
              <Script size={16} />
              <span className="grow">{f.path}</span>
              {changed && f.state && statuses[f.state] && <small>{statuses[f.state]}</small>}
            </button>
          )
        })}
      </div>
      <section className="source-reader">
        <header className="line"><strong className="grow">{chosen.path}</strong>
          <span className="hint">{size(chosen.size)} · SHA-256 {chosen.sha256.slice(0, 12)}</span>
        </header>
        {id && result.isPending && <Busy>读取已存版本…</Busy>}
        <ErrorNote message={result.error?.message}>
          <button type="button" className="link" onClick={() => result.refetch()}>重新读取</button>
        </ErrorNote>
        <pre key={chosen.sha256} className="pre" tabIndex={0} aria-label={chosen.path + " 文件内容"}>
          {chosen.text ?? result.data?.text}
        </pre>
      </section>
    </div>
  )
}

export function FolderName({ value, set }: { value: string; set: (v: string) => void }) {
  return (
    <label>
      目录名
      <input value={value} onChange={e => set(e.target.value)} maxLength={64} placeholder="例如 sample-review" />
      <span className="hint">~/.spur/skills/{value || "目录名"}/SKILL.md　可用文字、数字、下划线和连字符。</span>
    </label>
  )
}

export function SkillCopy({ skill, close }: { skill: SavedSkill; close: () => void }) {
  const [slug, set] = useState(skill.slug || ("method-" + skill.id.slice(0, 8)))
  const action = useAction()
  const [ready, copied] = useState(false)
  return (
    <Dialog title="写入技能目录" close={close} busy={action.busy}>
      <div className="dialog-body form-body">
        <strong>{skillTitle(skill)} · v{skill.version}</strong>
        {ready ? <p role="status">已写入 ~/.spur/skills/{slug}。修改后可回到技能页核对新版本。</p> :
          <>
            <FolderName value={slug} set={set} />
            <p className="hint">创建可编辑的工作副本。已存在的目录会保留原样。</p>
          </>}
        <ErrorNote message={action.error} />
      </div>
      <div className="actions">
        <button className="secondary" type="button" disabled={action.busy} onClick={close}>{ready ? "完成" : "取消"}</button>
        {ready ?
          <button type="button" className="primary" onClick={() => action.run(() => local(desktop!.openSkills(slug)))}>
            <FolderOpen size={16} />打开文件夹
          </button> :
          <button type="button" className="primary" disabled={action.busy || !slug}
            onClick={() => action.run(() => local(desktop!.copySkill(skill.id, slug)), () => copied(true))}>
            <Files size={16} />创建工作副本
          </button>}
      </div>
    </Dialog>
  )
}

export function PackageReview({ slug, close, selected, saved }: {
  slug: string; close: () => void; selected: boolean; saved: (s: Skill) => void
}) {
  const [review, set] = useState<SkillReview>()
  // Freeze the displayed version. Refocusing after editing on disk must not
  // silently replace the bytes the user was about to confirm.
  const query = useQuery({
    queryKey: ["working-skill", slug], queryFn: () => local(desktop!.reviewSkill(slug)),
    gcTime: 0, refetchOnWindowFocus: false, retry: false, enabled: false,
  })
  const action = useAction()
  const pkg = review
  const previous = pkg?.previous
  const current = pkg?.state === "same"
  const version = current ? previous?.version : (previous?.version ?? 0) + 1
  const { refetch } = query
  useEffect(() => {
    let disposed = false
    void refetch().then(result => { if (!disposed && !result.error) set(result.data) })
    return () => { disposed = true }
  }, [refetch, slug])
  async function reload() {
    const next = await query.refetch()
    if (next.data && !next.error) {
      set(next.data)
      action.setError("")
    }
  }
  function publish() {
    if (!pkg) return
    void action.run(() => local(desktop!.saveSkill(slug, pkg.sha256, previous?.id)), saved)
  }
  return (
    <Dialog title={pkg ? skillTitle(pkg) : slug} close={close} className="skill-package" busy={action.busy}>
      <div className="dialog-body form-body">
        {query.isPending && <Busy>核对文件…</Busy>}
        {pkg && (
          <>
            <div className="line">
              <span className="grow">
                <strong>{current ? "与已存版本一致" : previous ? previous.name + " v" + previous.version + " → v" + version : "新技能"}</strong>
                <span className="hint">~/.spur/skills/{slug}　{pkg.count} 个文件</span>
              </span>
              <button type="button" className="secondary small"
                onClick={() => action.run(() => local(desktop!.openSkills(slug)))}>
                <FolderOpen size={15} />打开文件夹
              </button>
            </div>
            <PackageFiles files={pkg.files} changed={!!previous} />
            {pkg.upstream && <p className="hint">上游版本　{pkg.upstream}</p>}
            {!!pkg.required_slugs?.length && <p className="hint">同时保存原版依赖 {pkg.required_slugs.join("、")}。</p>}
            {!!pkg.removed.length && <p className="warn-text">新版本移除　{pkg.removed.join("、")}</p>}
            {!!pkg.ignored && <p className="hint">另有 {pkg.ignored} 项隐藏文件或非技能内容，未纳入版本。</p>}
            {pkg.explicit_only && <p className="hint">在消息中输入 {"$" + pkg.slug} 才能使用这项技能。</p>}
            {pkg.notes?.map(note => <p key={note} className="hint">{note}</p>)}
            <p className="hint">
              {pkg.scripts > 0 && "包内有脚本。保存不会运行程序，执行需要另行授权。"}
              {selected ? "确认成员设置后才会分配。" : "成员继续使用已获准的版本，可在成员设置中切换。"}
            </p>
          </>
        )}
        <ErrorNote message={query.error?.message || action.error} />
      </div>
      <div className="actions">
        <button type="button" className="link" onClick={reload} disabled={query.isFetching || action.busy}>重新核对</button>
        <span className="grow" />
        <button type="button" className="secondary" onClick={close} disabled={action.busy}>返回</button>
        {(!current || selected) && (
          <button type="button" className="primary" onClick={publish} disabled={action.busy || query.isFetching || !pkg || query.isError}>
            {action.busy && <Busy />}{current ? "选择" : selected ? "保存并选择" : "保存"} v{version}
          </button>
        )}
      </div>
    </Dialog>
  )
}
