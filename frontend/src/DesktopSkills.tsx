import { useState, type ReactNode } from "react"
import { useQuery } from "@tanstack/react-query"
import { ArrowRight, Check, ClipboardCheck, FolderInput, FolderOpen, FolderSync, Plus, RefreshCw } from "lucide-react"
import { skillTitle, useAction, type Skill } from "./api"
import { desktop, local } from "./desktop"
import { Busy, ErrorNote, Icon, type Desk } from "./shared"
import { PackageReview } from "./SkillFiles"
import { skillIcons } from "./SkillLibrary"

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
  const changes = dir.data?.items.filter(x => saved || x.state !== "same")
  const entries = new Set(dir.data?.items.map(x => x.slug))
  const starters = Object.entries(dir.data?.starters ?? {}).filter(([, m]) => {
    const stored = desk.data.skills.find(s => s.slug === m.slug)
    return !entries.has(m.slug) && (!stored || stored.starter)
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
              <strong>{skillTitle(item)}</strong> {item.previous && <span className="version">v{item.previous.version}</span>}
              <span className="hint">{item.slug}　{item.count} 个文件{item.scripts ? " · 含脚本" : ""}</span>
            </span>
            <span className={item.state === "changed" ? "warn-text" : "version"}>
              {item.state === "changed" ? "有改动" : item.state === "same" ? "查看" : "尚未保存"}
            </span><ArrowRight size={15} />
          </button>
        ))}
      </section>}
      {children}
      {!!starters.length && (
        <section className="starter-methods">
          <h3>可添加到目录的内置技能</h3>
          <p className="hint">先添加到技能目录，查看方法、参考资料和模板，再保存版本。工具权限另选。</p>
          <div className="starter-grid">
            {starters.map(([key, m]) => {
              const Glyph = skillIcons[key] || ClipboardCheck
              return (
                <article key={key}>
                  <div className="line">
                    <span className="skill-symbol research"><Glyph size={19} /></span>
                    <strong className="grow">{m.title}</strong>
                    <button type="button" className="link small" aria-label={"添加 " + m.title} disabled={action.busy}
                      onClick={() => action.run(() => local(desktop!.addStarter(key)), added)}>
                      <Plus size={14} />添加
                    </button>
                  </div>
                  <p>{m.description}</p>
                  <span className="hint">
                    科研 · ${m.slug}
                    {m.scripts > 0 && <span className="version"> · {m.scripts} 份 Python 脚本</span>}
                  </span>
                  {!!m.dependencies.length && <span className="hint">依赖 {m.dependencies.join("、")}</span>}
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
          inform(skillTitle(s) + " v" + s.version + " 已保存。请在成员设置中分配。")
          saved?.(s)
        }} />}
      {!children && !dir.isLoading && !changes?.length && !starters?.length && (
        <span className="hint line"><Check size={16} />技能目录已检查。</span>
      )}
    </section>
  )
}
