import { useState } from "react"
import { useQuery } from "@tanstack/react-query"
import {
  BookOpenCheck,
  ChevronRight,
  Download,
  FileUp,
  FolderOpen,
  Plus,
  Plug,
  SquareTerminal,
  UsersRound,
} from "lucide-react"
import { api, exportPackage, navigate, selectSkill, showTime, skillTitle, useAction, type Skill } from "./api"
import { Busy, Dialog, ErrorNote, type Desk } from "./shared"
import { desktop, local, type SavedSkill as FullSkill } from "./desktop"
import { FolderName, PackageFiles, SkillCopy } from "./SkillFiles"
import { ConnectServer, MCPServers } from "./MCPServers"
import { DesktopSkills } from "./DesktopSkills"
import { SkillLibrary } from "./SkillLibrary"
import { SkillImport } from "./SkillImport"
import { DesktopFolders } from "./DesktopFolders"

type Method = Pick<FullSkill, "name" | "description" | "body"> & {
  key: string; title: string; summary: string; file_count: number; dependencies: string[]; upstream: string
}
type Close = { close: () => void }

function field(source: string, key: string) {
  const lines = source.split("\n")
  const index = lines.findIndex((part) => part.startsWith(key + ":"))
  if (index === -1) return ""
  const value = lines[index].slice(key.length + 1).trim()
  if (/^[>|][+-]?$/.test(value)) {
    const continuation = []
    for (const line of lines.slice(index + 1)) {
      if (line && !/^\s/.test(line)) break
      if (line.trim()) continuation.push(line.trim())
    }
    return continuation.join(" ")
  }
  if (value.startsWith('"')) {
    try {
      const text = JSON.parse(value)
      if (typeof text === "string") return text.replace(/\s+/g, " ")
    } catch {
      /* Keep edited metadata visible, even for non-JSON YAML scalars. */
    }
  }
  return value.replace(/^["'](.*)["']$/, "$1").replaceAll("''", "'")
}

function exportSkill(skill: FullSkill) {
  const text = [
    "---",
    "name: " + JSON.stringify(skill.name),
    "description: " + JSON.stringify(skill.description),
    "---",
    skill.body,
    "",
  ].join("\n")
  const link = document.createElement("a")
  const url = URL.createObjectURL(new Blob([text], { type: "text/markdown;charset=utf-8" }))
  link.href = url
  link.download = "SKILL.md"
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 10000)
}

function Owners({ desk, id, field }: { desk: Desk; id: string; field: "skills" | "tools" }) {
  const people = desk.data.members.filter((m) => m[field].includes(id))
  return (
    <div className="owners">
      <p className="hint">{people.length ? "已分配给以下成员，可打开成员设置调整授权。" : "尚未分配给成员。"}</p>
      {people.map((m) => (
        <button key={m.id} type="button" className="link small" onClick={() => desk.edit({ member: m })}>
          {m.name}
          {m.disabled ? "（已停用）" : ""}
          <ChevronRight size={13} />
        </button>
      ))}
    </div>
  )
}

function AssignSkill({ desk, skill }: { desk: Desk; skill: Skill }) {
  const [id, set] = useState("")
  const versions = desk.data.skills.filter(s => s.family === skill.family)
  const candidates = desk.data.members.filter(m => !m.disabled && !m.skills.includes(skill.id))
  const selected = candidates.find(m => m.id === id)
  const previous = versions.find(s => selected?.skills.includes(s.id))
  const problem = selected && selectSkill(desk.data.skills, selected.skills, skill).error
  if (!candidates.length) return null
  return (
    <div className="assign-skill">
      <div className="line">
        <select className="grow" aria-label="分配技能给成员" value={selected?.id || ""} onChange={e => set(e.target.value)}>
          <option value="">选择成员</option>
          {candidates.map(m => <option key={m.id} value={m.id}>{m.name} · {m.role}</option>)}
        </select>
        <button type="button" className="secondary small" disabled={!selected}
          onClick={() => selected && desk.edit({ member: selected, addSkill: previous || problem ? undefined : skill })}>
          {previous || problem ? "打开成员设置" : "分配技能"}
        </button>
      </div>
      {selected && <p className="hint">
        {previous ? "已使用 v" + previous.version + "。请到成员设置中核对版本后切换。"
          : problem ? problem
          : "将在成员设置中勾选 v" + skill.version + "，保存后生效。"}
        {!!skill.script_count && " 成员可以通过终端运行技能脚本。"}
      </p>}
    </div>
  )
}

export function SkillEditor({
  initial,
  method,
  close,
  saved,
}: { initial?: FullSkill; method?: Method; saved?: (skill: Skill) => void } & Close) {
  const draft = initial ?? method
  const [name, setName] = useState(draft?.name || "")
  const [description, describe] = useState(draft?.description || "")
  const [body, change] = useState(draft?.body || "")
  const fromHome = !initial && desktop
  const [slug, setSlug] = useState(method?.key || "")
  const action = useAction()
  const original = method && name === method.name && description === method.description && body === method.body
  const title = initial ? "保存新版本" : method ? method.title : "新建技能"
  async function load(file: File) {
    try {
      if (file.size > 120000) throw Error()
      const source = new TextDecoder("utf-8", { fatal: true })
        .decode(await file.arrayBuffer())
        .replace(/\r\n?/g, "\n")
      const parts = source.match(/^---\n([\s\S]*?)\n---\s*\n?([\s\S]*)$/)
      const text = parts?.[2] ?? source
      if (text.length > 24000 || text.includes("\0")) throw Error()
      if (parts) {
        setName(field(parts[1], "name").slice(0, 64))
        describe(field(parts[1], "description").slice(0, 1024))
      }
      change(text)
      action.setError("")
    } catch {
      action.setError("请选用 UTF-8 的 SKILL.md，正文最多 24000 个字符。")
    }
  }
  return (
    <Dialog title={title} close={close} busy={action.busy} className="skill-editor">
      <div className="dialog-body form-body">
        <div className="line">
          <span className="hint grow">
            {fromHome ? "创建可编辑的 SKILL.md。保存技能不会授权工具。" :
              method ? method.upstream : "只保存工作方法。导入后请核对名称、说明和正文。"}
          </span>
          {!initial && <SkillImport compact saved={items => {
            if (items.length === 1) saved?.(items[0])
            close()
          }} />}
          <label className="import secondary small">
            <FileUp size={15} />
            导入 SKILL.md
            <input
              type="file"
              accept=".md"
              onChange={(e) => {
                const f = e.target.files?.[0]
                if (f) void load(f)
                e.target.value = ""
              }}
            />
          </label>
        </div>
        {method && (original
          ? <p className="hint">将保存全部 {method.file_count} 个文件。
              {!!method.dependencies.length && "同时保存原版依赖 " + method.dependencies.join("、") + "。"}
            </p>
          : <p className="warn-text">修改后只另存个人文字版，不包含原包的脚本、附件和依赖。请使用新名称。</p>)}
        {fromHome && <FolderName value={slug} set={setSlug} />}
        <label>
          技能名称
          <input
            data-focus
            value={name}
            maxLength={64}
            onChange={(e) => setName(e.target.value)}
            placeholder="例如，回归误差复核"
          />
        </label>
        <label>
          适用场景
          <input
            value={description}
            maxLength={1024}
            onChange={(e) => describe(e.target.value)}
            placeholder="说明遇到什么任务时使用"
          />
        </label>
        <label>
          方法正文
          <textarea
            rows={9}
            value={body}
            maxLength={24000}
            onChange={(e) => change(e.target.value)}
            placeholder="写下步骤、证据要求和需要说明的限制。"
          />
        </label>
        <p className="hint">
          {initial ? "已分配的成员继续使用原版本，切换版本时再确认。" : saved ? "保存后在当前成员设置中选中，确认成员设置后生效。" : "保存后可在成员设置中分配。"}
          技能不扩大文件、工具和终端权限。
        </p>
        <ErrorNote message={action.error} />
      </div>
      <div className="actions">
        <button type="button" className="secondary" onClick={close} disabled={action.busy}>
          取消
        </button>
        <button
          type="button"
          className="primary"
          disabled={action.busy || !name.trim() || !description.trim() || !body.trim() || (!!fromHome && !slug.trim())
            || (!!method && !original && name.trim() === method.name)}
          onClick={() =>
            action.run(
              () => method && original
                ? api<Skill>("/methods/" + method.key, "POST")
                : fromHome
                ? local(fromHome.createSkill(slug.trim(), { name, description, body }))
                : api<Skill>("/skills", "POST", { name, description, body, previous: initial?.id }),
              (s) => {
                saved?.(s)
                close()
              }
            )
          }
        >
          {action.busy && <Busy />}
          {initial ? title : original ? "保存完整技能包" : method ? "另存文字版" : "保存技能"}
        </button>
      </div>
    </Dialog>
  )
}

export function MethodLibrary({ desk, saved }: { desk: Desk; saved?: (skill: Skill) => void }) {
  const [chosen, choose] = useState<Method>()
  const query = useQuery({ queryKey: ["methods"], queryFn: () => api<Method[]>("/methods"), staleTime: Infinity, enabled: !desktop })
  if (desktop) return <DesktopSkills desk={desk} saved={saved} />
  const methods = query.data?.filter(m => saved || !desk.data.skills.some(s => s.starter === m.key))
  if (methods && !methods.length) return null
  return (
    <section className="methods" aria-label="科研方法">
      {!saved && <h3>科研方法</h3>}
      <p className="hint">选择方法查看原文。保存完整技能包时会一并保存必需依赖。工具按成员单独授权。</p>
      {query.isPending && <Busy>正在读取科研方法…</Busy>}
      <ErrorNote message={query.error?.message}>
        <button className="link" type="button" onClick={() => query.refetch()}>重试读取方法</button>
      </ErrorNote>
      {methods?.map((m) => (
        <button type="button" className="list-row" key={m.key} onClick={() => choose(m)}>
          <BookOpenCheck size={19} />
          <span className="grow">
            <strong>{m.title}</strong>
            <span className="hint">{m.summary}</span>
            <span className="hint">${m.name} · {m.file_count} 个文件</span>
          </span>
          <ChevronRight size={16} />
        </button>
      ))}
      {chosen && <SkillEditor method={chosen} close={() => choose(undefined)} saved={saved} />}
    </section>
  )
}

export function SkillView({
  desk,
  skill,
  close,
  editable = false,
}: { desk: Desk; skill: Skill; editable?: boolean } & Close) {
  const [id, choose] = useState(skill.id)
  const [edit, open] = useState<FullSkill>()
  const [copy, setCopy] = useState<FullSkill>()
  const folder = useAction()
  const versions = desk.data.skills.filter((s) => s.family === skill.family)
  const selected = versions.find((s) => s.id === id) || skill
  const companions = selected.starter
    ? selected.related_slugs?.filter(slug => !selected.required_slugs?.includes(slug))
    : undefined
  const result = useQuery({ queryKey: ["skill", id], queryFn: () => api<FullSkill>("/skills/" + id) })
  return (
    <Dialog title={skillTitle(selected)} close={close} className={selected.file_count ? "skill-package" : "skill-editor"}>
      <div className="dialog-body form-body">
        <div className="line">
          {editable ? (
            <select aria-label="技能版本" className="grow" value={id} onChange={(e) => choose(e.target.value)}>
              {versions.map((s) => (
                <option value={s.id} key={s.id}>
                  v{s.version}　{showTime(s.created_at, true)}
                </option>
              ))}
            </select>
          ) : (
            <strong>v{selected.version}</strong>
          )}
          <span className="hint">SHA-256 {selected.sha256.slice(0, 12)}</span>
        </div>
        <p>{selected.short_description || selected.description}</p>
        {selected.upstream && <span className="hint">上游版本　{selected.upstream}</span>}
        {!!selected.required_slugs?.length && <p className="hint">分配时同时选中 {selected.required_slugs.join("、")}。</p>}
        {!!companions?.length && <p className="hint">按需另选 {companions.join("、")}。</p>}
        {result.data?.slug && <div className="line pack-mention">
          <code>{"$" + result.data.slug}</code>
          <span className="hint">{result.data.explicit_only ? "仅在消息中点名时使用" : "按需使用，也可在消息中点名"}</span>
        </div>}
        {result.data?.default_prompt && <p className="hint">示例用法　{result.data.default_prompt}</p>}
        {result.data?.notes?.map(note => <span key={note} className="hint">{note}</span>)}
        {result.isLoading && <Busy>读取技能…</Busy>}
        <ErrorNote message={result.error?.message}>
          <button type="button" className="link" onClick={() => result.refetch()}>
            重试
          </button>
        </ErrorNote>
        {result.data?.files?.length
          ? <PackageFiles key={id} files={result.data.files} id={id} />
          : <div className="skill-content pre">{result.data?.body}</div>}
        {editable && <Owners desk={desk} id={id} field="skills" />}
        {editable && result.data && <AssignSkill key={id} desk={desk} skill={selected} />}
        {result.data && <div className="line">
          {desktop && editable && (
            <button type="button" className="link small" onClick={() => setCopy(result.data)}>
              <FolderOpen size={14} />写入技能目录
            </button>
          )}
          {result.data.files && <button type="button" disabled={folder.busy} className="link small export-skill"
            onClick={() => folder.run(() => exportPackage(result.data!))}>
            <Download size={14} />导出完整 ZIP
          </button>}
          {!result.data.files && (
            <button type="button" className="link small export-skill" onClick={() => exportSkill(result.data)}>
              <Download size={14} />导出 SKILL.md
            </button>
          )}
        </div>}
        <ErrorNote message={folder.error} />
      </div>
      <div className="actions">
        <button type="button" className="secondary" onClick={close}>
          返回
        </button>
        {editable && desktop && result.data?.slug && (
          <button type="button" className="primary" disabled={folder.busy}
            onClick={() => folder.run(() => local(desktop!.openSkills(result.data!.slug)))}>
            打开工作副本
          </button>
        )}
        {editable && !selected.file_count && id === versions[0]?.id && (
          <button type="button" className="primary" onClick={() => open(result.data)} disabled={!result.data}>
            编辑为新版本
          </button>
        )}
      </div>
      {edit && <SkillEditor initial={edit} close={() => open(undefined)} saved={(s) => choose(s.id)} />}
      {copy && <SkillCopy skill={copy} close={() => setCopy(undefined)} />}
    </Dialog>
  )
}

export function Resources({ desk }: { desk: Desk }) {
  const [tab, setTab] = useState<"skill" | "tool" | "delivery">("skill")
  const [add, create] = useState(false)
  const [selected, show] = useState<Skill>()
  const { skills, members, runtimes } = desk.data
  const latest = skills.filter((s, i) => skills.findIndex((item) => item.family === s.family) === i)
  const skill = tab === "skill"
  const library = !!latest.length && <SkillLibrary skills={latest} members={members} show={show} />
  return (
    <div className="page-scroll">
      <div className="page resources">
        <div className="heading">
          <h1>技能与工具</h1>
          {tab !== "delivery" && <div className="line bundle-actions">
            {skill && <SkillImport />}
            <button className="primary" onClick={() => create(true)}>
              {skill ? <Plus size={17} /> : <Plug size={17} />}
              {skill ? "新建技能" : "接入 MCP 服务"}
            </button>
          </div>}
        </div>
        <div className="filter-bar">
          <div className="segments">
            <button aria-pressed={skill} onClick={() => setTab("skill")}>
              技能 Skills
            </button>
            <button aria-pressed={tab === "tool"} onClick={() => setTab("tool")}>
              MCP 服务
            </button>
            {desktop && <button aria-pressed={tab === "delivery"} onClick={() => setTab("delivery")}>交付目录</button>}
          </div>
          <button className="link" onClick={() => navigate("members")}>
            <UsersRound size={15} />
            管理成员
          </button>
        </div>
        {tab === "delivery" ? <DesktopFolders desk={desk} mode="delivery" /> :
        skill && desktop ? <DesktopSkills desk={desk}>{library}</DesktopSkills> : skill ? (
          <>
            {library}
            <MethodLibrary desk={desk} />
          </>
        ) : (
          <MCPServers desk={desk} />
        )}
        {skill && <section className="resource-runtime">
          <SquareTerminal size={20} />
          <div className="grow">
            <strong>Python 3.12 标准库</strong>
            <span className="hint">
              {runtimes.codex.checking || runtimes.codex.checking_tools
                ? "正在检查实验环境"
                : runtimes.codex.python
                  ? "已通过专用沙箱自检。成员启用后可独立运行实验。"
                  : "实验环境尚未就绪，请检查专用 Codex 连接。"}
            </span>
          </div>
          <button className="secondary small" onClick={desk.connections}>
            查看连接
          </button>
        </section>}
      </div>
      {add && (skill ? <SkillEditor close={() => create(false)} /> : <ConnectServer close={() => create(false)} />)}
      {selected && <SkillView skill={selected} desk={desk} editable close={() => show(undefined)} />}
    </div>
  )
}
