import { useState, type ReactNode } from "react"
import { useQuery } from "@tanstack/react-query"
import {
  ArrowRight, BookOpenText, Check, ClipboardCheck, FilePenLine, FlaskConical, FolderInput,
  FolderOpen, FolderSync, ListChecks, Microscope, Plus, Presentation, RefreshCw,
} from "lucide-react"
import { api, useAction, type Skill } from "./api"
import { desktop, local } from "./desktop"
import { Busy, ErrorNote, Icon, type Desk } from "./shared"
import { PackageReview } from "./SkillFiles"

const methodIcons = {
  question: Microscope, literature: BookOpenText, coverage: ListChecks,
  experiment: FlaskConical, brief: Presentation, writing: FilePenLine,
}
type Method = { key: keyof typeof methodIcons; name: string; description: string; tools: string[] }

export function DesktopSkills({ desk, saved, children }: {
  desk: Desk; saved?: (skill: Skill) => void; children?: ReactNode
}) {
  const [preview, show] = useState<string>()
  const [notice, inform] = useState("")
  const action = useAction()
  const dir = useQuery({
    queryKey: ["desktop-skills"], queryFn: () => local(desktop!.scanSkills()), retry: false,
    refetchOnWindowFocus: "always",
  })
  const methods = useQuery({ queryKey: ["methods"], queryFn: () => api<Method[]>("/methods"), staleTime: Infinity })
  const changes = dir.data?.items.filter(x => x.state !== "same" || saved)
  const entries = new Set(dir.data?.items.map(x => x.slug))
  const starters = methods.data?.filter(m => {
    const starter = dir.data?.starters[m.key]
    return starter && !entries.has(starter.slug)
  })
  function added(value: { slug: string; ignored?: number } | null) {
    if (!value) return
    inform(value.ignored ? "已复制技能文件，另有 " + value.ignored + " 项非技能内容未复制。" : "")
    show(value.slug)
  }
  return (
    <section className="folder-home" aria-label="桌面技能">
      <div className="home-toolbar line">
        <button type="button" title={dir.data?.root} className="home-path"
          onClick={() => action.run(() => local(desktop!.openSkills()))}>
          <FolderOpen size={18} />
          <strong>技能目录</strong><code>~/.spur/skills</code>
        </button>
        <span className="grow" />
        <Icon label="刷新技能目录" onClick={() => dir.refetch()} disabled={dir.isFetching}>
          {dir.isFetching ? <Busy /> : <RefreshCw size={16} />}
        </Icon>
        <button type="button" className="secondary small" disabled={action.busy}
          onClick={() => action.run(() => local(desktop!.importSkill()), added)}>
          <FolderInput size={16} />导入文件夹
        </button>
      </div>
      <ErrorNote message={dir.error?.message || action.error}>
        <button type="button" className="link" onClick={() => { action.setError(""); void dir.refetch() }}>重新扫描</button>
      </ErrorNote>
      {notice && <p className="success" role="status">{notice}</p>}
      {!!dir.data?.omitted && <p className="warn-text">仅检查前 128 个目录，另有 {dir.data.omitted} 项未扫描。</p>}
      {!!changes?.length && <section className="working-copies">
        <h3>{saved ? "目录中的技能" : "待核对的文件"}</h3>
        {changes.map(item => item.state === "error" ? (
          <div className="list-row" key={item.slug}>
            <FolderSync size={19} /><span className="grow"><strong>{item.slug}</strong>
              <span className="hint warn-text">{item.error}</span>
            </span>
            <button type="button" className="link small"
              onClick={() => action.run(() => local(desktop!.openSkills()))}>打开目录</button>
          </div>
        ) : (
          <button type="button" className="list-row" key={item.slug} onClick={() => show(item.slug)}>
            <FolderSync size={19} />
            <span className="grow">
              <strong>{item.name}</strong> {item.previous && <span className="version">v{item.previous.version}</span>}
              <span className="hint">{item.slug}　{item.count} 个文件{item.scripts ? " · 含脚本" : ""}</span>
            </span>
            <span className={item.state === "changed" ? "warn-text" : "version"}>
              {item.state === "changed" ? "有改动" : item.state === "same" ? "查看" : "尚未保存"}
            </span><ArrowRight size={15} />
          </button>
        ))}
      </section>}
      {children}
      <ErrorNote message={methods.error?.message}>
        <button type="button" className="link" onClick={() => methods.refetch()}>重试读取方法</button>
      </ErrorNote>
      {!!starters?.length && (
        <section className="starter-methods">
          <h3>科研技能包</h3>
          <p className="hint">先添加到技能目录，查看方法、参考资料和模板，再保存版本。工具权限另选。</p>
          <div className="starter-grid">
            {starters.map(m => {
              const Glyph = methodIcons[m.key] || ClipboardCheck
              return (
                <article key={m.key}>
                  <div className="line">
                    <span className={"skill-symbol " + m.key}><Glyph size={19} /></span>
                    <strong className="grow">{m.name}</strong>
                    <button type="button" className="link small" aria-label={"添加 " + m.name} disabled={action.busy}
                      onClick={() => action.run(() => local(desktop!.addStarter(m.key)), added)}>
                      <Plus size={14} />添加
                    </button>
                  </div>
                  <p>{dir.data?.starters[m.key].description}</p>
                  <span className="hint">
                    {["literature", "experiment", "coverage"].includes(m.key) && <span className="version">含 Python 脚本　</span>}
                    {m.tools.map(t => desk.data.tools.find(v => v.id === t)?.label ?? t).join("、")}
                  </span>
                </article>
              )
            })}
          </div>
        </section>
      )}
      {preview && <PackageReview key={preview} slug={preview} selected={!!saved}
        close={() => show(undefined)}
        saved={s => {
          show(undefined)
          inform(s.name + " v" + s.version + " 已保存。请在成员设置中分配。")
          saved?.(s)
        }} />}
      {!children && !dir.isLoading && !changes?.length && !starters?.length && (
        <span className="hint line"><Check size={16} />技能目录已检查。</span>
      )}
    </section>
  )
}
