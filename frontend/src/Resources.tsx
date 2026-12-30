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
  Unplug,
  UsersRound,
} from "lucide-react"
import { api, exportPackage, navigate, showTime, skillLimit, skillTitle, useAction, type Skill, type Tool } from "./api"
import { Busy, Dialog, ErrorNote, type Desk } from "./shared"
import { desktop, local, type SavedSkill as FullSkill } from "./desktop"
import { FolderName, PackageFiles, SkillCopy } from "./SkillFiles"
import { DesktopSkills } from "./DesktopSkills"
import { SkillLibrary } from "./SkillLibrary"
import { SkillImport } from "./SkillImport"
import { DesktopFolders } from "./DesktopFolders"

type Method = Pick<FullSkill, "name" | "description" | "body"> & { key: string; tools: string[] }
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
  const full = selected && selected.skills.length >= skillLimit
  if (!candidates.length) return null
  return (
    <div className="assign-skill">
      <div className="line">
        <select className="grow" aria-label="分配技能给成员" value={selected?.id || ""} onChange={e => set(e.target.value)}>
          <option value="">选择成员</option>
          {candidates.map(m => <option key={m.id} value={m.id}>{m.name} · {m.role}</option>)}
        </select>
        <button type="button" className="secondary small" disabled={!selected}
          onClick={() => selected && desk.edit({ member: selected, addSkill: previous || full ? undefined : skill })}>
          {previous || full ? "打开成员设置" : "分配技能"}
        </button>
      </div>
      {selected && <p className="hint">
        {previous ? "已使用 v" + previous.version + "。请到成员设置中核对版本后切换。"
          : full ? "已选满 " + skillLimit + " 项，请先调整成员设置。"
          : "将在成员设置中勾选 v" + skill.version + "，保存后生效。"}
        {!!skill.script_count && !selected.tools.includes("run_python") && selected.terminal !== "write" &&
          " 当前没有运行脚本的权限。"}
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
  const title = initial ? "保存新版本" : method ? "另存为技能" : "新建技能"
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
              method ? "可按课题修改。保存技能不会授权工具。" : "只保存工作方法。导入后请核对名称、说明和正文。"}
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
          disabled={action.busy || !name.trim() || !description.trim() || !body.trim() || (!!fromHome && !slug.trim())}
          onClick={() =>
            action.run(
              () => fromHome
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
          {initial ? title : "保存技能"}
        </button>
      </div>
    </Dialog>
  )
}

export function MethodLibrary({ desk, saved }: { desk: Desk; saved?: (skill: Skill) => void }) {
  const [chosen, choose] = useState<Method>()
  const query = useQuery({ queryKey: ["methods"], queryFn: () => api<Method[]>("/methods"), staleTime: Infinity, enabled: !desktop })
  if (desktop) return <DesktopSkills desk={desk} saved={saved} />
  return (
    <section className="methods" aria-label="科研方法">
      <p className="hint">选择方法查看全文，可修改后另存为技能。工具按成员单独授权。</p>
      {query.isPending && <Busy>正在读取科研方法…</Busy>}
      <ErrorNote message={query.error?.message}>
        <button className="link" type="button" onClick={() => query.refetch()}>重试读取方法</button>
      </ErrorNote>
      {query.data?.map((m) => (
        <button type="button" className="list-row" key={m.key} onClick={() => choose(m)}>
          <BookOpenCheck size={19} />
          <span className="grow">
            <strong>{m.name}</strong>
            <span className="hint">{m.description}</span>
            <span className="hint">可配合　{m.tools.map((t) => desk.data.tools.find((v) => v.id === t)?.label ?? t).join("、")}</span>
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
        <p>{selected.catalog_name ? selected.short_description : selected.description}</p>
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

type AvailableTool = {
  name: string
  description: string
  sha256: string
  schema: { properties?: Record<string, unknown> }
}
export function RegisterTool({ close, saved }: Close & { saved?: (tool: Tool) => void }) {
  const [port, change] = useState("")
  const [tools, found] = useState<AvailableTool[]>()
  const [id, choose] = useState("")
  const [label, caption] = useState("")
  const action = useAction()
  const selected = tools?.find((t) => t.name === id)
  const valid = Number.isInteger(+port) && +port >= 1024 && +port <= 65535
  return (
    <Dialog title="接入本机 MCP 工具" close={close} busy={action.busy} className="skill-editor">
      <div className="dialog-body form-body">
        <p>仅连接你信任的本机服务。检查时读取工具清单，分配后才可调用。</p>
        <div className="line service-port">
          <label className="grow">
            服务端口
            <input
              data-focus
              inputMode="numeric"
              value={port}
              maxLength={5}
              placeholder="1024–65535"
              disabled={action.busy}
              onChange={(e) => {
                change(e.target.value.replace(/[^0-9]/g, ""))
                found(undefined)
                choose("")
                action.setError("")
              }}
            />
          </label>
          <button
            type="button"
            className="secondary"
            disabled={!valid || action.busy}
            onClick={() => {
              choose("")
              found(undefined)
              void action.run(
                () => api<{ tools: AvailableTool[] }>("/mcp/inspect", "POST", { port: +port }),
                (r) => found(r.tools)
              )
            }}
          >
            检查服务
          </button>
        </div>
        <p className="hint">http://127.0.0.1:{valid ? port : "端口"}/mcp　不传递个人应用凭据。</p>
        {action.busy && <Busy>正在核对服务…</Busy>}
        {tools &&
          (!tools.length ? (
            <p className="note">未发现可接入工具。仅支持声明只读、参数为基本类型的工具。</p>
          ) : (
            <label>
              服务中的工具
              <select
                value={id}
                onChange={(e) => {
                  choose(e.target.value)
                  caption(e.target.value.slice(0, 48))
                }}
              >
                <option value="">选择一项工具</option>
                {tools.map((t) => (
                  <option key={t.name}>{t.name}</option>
                ))}
              </select>
            </label>
          ))}
        {selected && (
          <>
            <div className="tool-description">
              <p>{selected.description}</p>
              <span className="hint">参数　{Object.keys(selected.schema.properties || {}).join("、") || "无"}</span>
              <span className="hint">定义版本　{selected.sha256.slice(0, 12)}</span>
              <details>
                <summary>查看参数定义</summary>
                <pre className="pre">{JSON.stringify(selected.schema, null, 2)}</pre>
              </details>
            </div>
            <label>
              显示名称
              <input maxLength={48} value={label} onChange={(e) => caption(e.target.value)} />
            </label>
            <p className="note">
              服务会收到成员提供的参数，并按自身权限执行。只读声明由服务提供，Spur 的终端限制不适用于外部服务。
            </p>
          </>
        )}
        <ErrorNote message={action.error} />
      </div>
      <div className="actions">
        <button type="button" className="secondary" onClick={close} disabled={action.busy}>
          取消
        </button>
        <button
          type="button"
          className="primary"
          disabled={!selected || !label.trim() || action.busy}
          onClick={() =>
            action.run(
              () => api<Tool>("/mcp", "POST", { port: +port, name: id, sha256: selected?.sha256, label }),
              (t) => {
                saved?.(t)
                close()
              }
            )
          }
        >
          登记工具
        </button>
      </div>
    </Dialog>
  )
}

function ToolView({ desk, tool, close }: Close & { desk: Desk; tool: Tool }) {
  const check = useAction()
  const [verified, show] = useState<AvailableTool>()
  const refresh = async () => {
    show(undefined)
    const info = await api<{ tools: AvailableTool[] }>("/mcp/inspect", "POST", { port: tool.port })
    const current = info.tools.find((t) => t.name === tool.name)
    if (!current) throw Error("当前服务没有可用的同名工具，未执行调用。")
    if (current.sha256 !== tool.sha256)
      throw Error("服务或工具定义已变化，原授权不能用于新版本。请检查后重新登记和分配。")
    return current
  }
  return (
    <Dialog title={tool.label} busy={check.busy} close={close} className="skill-editor">
      <div className="dialog-body form-body">
        <div className="tool-description">
          <p>{tool.description}</p>
          <span className="hint">
            127.0.0.1:{tool.port}/mcp　{tool.name}
          </span>
          <span className="hint">定义版本　{tool.sha256}</span>
        </div>
        <p className="hint">检查仅查询本机服务和工具定义。调用时服务会收到成员提供的参数，按服务自身权限执行。</p>
        <Owners desk={desk} id={tool.id} field="tools" />
        {verified && (
          <div className="tool-description">
            <p className="success" role="status">
              与登记版本一致，未调用工具。
            </p>
            <details>
              <summary>查看参数定义</summary>
              <pre className="pre">{JSON.stringify(verified.schema, null, 2)}</pre>
            </details>
          </div>
        )}
        <ErrorNote message={check.error} />
      </div>
      <div className="actions">
        <button type="button" className="secondary" disabled={check.busy} onClick={close}>
          返回
        </button>
        <button type="button" className="primary" disabled={check.busy} onClick={() => check.run(refresh, show)}>
          {check.busy ? <Busy /> : <Plug size={15} />}重新检查
        </button>
      </div>
    </Dialog>
  )
}

export function Resources({ desk }: { desk: Desk }) {
  const [tab, setTab] = useState<"skill" | "tool" | "delivery">("skill")
  const [add, create] = useState(false)
  const [selected, show] = useState<Skill>()
  const [tool, inspect] = useState<Tool>()
  const { skills, tools, members, runtimes } = desk.data
  const latest = skills.filter((s, i) => skills.findIndex((item) => item.family === s.family) === i)
  const external = tools.filter((t) => t.port)
  const owners = (key: string, field: "skills" | "tools") =>
    members
      .filter((m) => m[field].includes(key))
      .map((m) => m.name)
      .join("、")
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
              {skill ? "新建技能" : "接入本机服务"}
            </button>
          </div>}
        </div>
        <div className="filter-bar">
          <div className="segments">
            <button aria-pressed={skill} onClick={() => setTab("skill")}>
              技能 Skills
            </button>
            <button aria-pressed={tab === "tool"} onClick={() => setTab("tool")}>
              MCP 工具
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
            <h3>科研方法</h3>
            <MethodLibrary desk={desk} />
          </>
        ) : (
          <>
            <section>
              <h3>本机服务</h3>
              {!external.length && (
                <p className="hint line">
                  <Unplug size={16} />
                  尚未接入服务。只连接你指定的端口。
                </p>
              )}
              {external.map((t) => (
                <div className="tool-row" key={t.id}>
                  <span>
                    <strong>{t.label}</strong>
                    <button
                      className="link small inspect-tool"
                      onClick={() => inspect(t)}
                      aria-label={"查看并检查 " + t.label}
                    >
                      查看与检查
                      <ChevronRight size={13} />
                    </button>
                  </span>
                  <div>
                    {t.description}
                    <span className="hint">
                      127.0.0.1:{t.port}/mcp　{t.name}　{t.sha256?.slice(0, 10)}
                    </span>
                  </div>
                  <span className="hint">{owners(t.id, "tools") || "未分配"}</span>
                </div>
              ))}
            </section>
            <section>
              <h3>Spur 内置工具</h3>
              {tools
                .filter((t) => !t.port && !t.destination)
                .map((t) => (
                  <div className="tool-row" key={t.id}>
                    <strong>
                      {t.label}
                      <span className="hint">{t.id}</span>
                    </strong>
                    <div>{t.description}</div>
                    <span className="hint">{owners(t.id, "tools") || "未分配"}</span>
                  </div>
                ))}
              <p className="hint">按编号读取授权材料、查阅已分配技能和角色所需的协作工具会随任务提供。</p>
            </section>
          </>
        )}
        {tab !== "delivery" && <section className="resource-runtime">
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
      {add && (skill ? <SkillEditor close={() => create(false)} /> : <RegisterTool close={() => create(false)} />)}
      {tool && <ToolView desk={desk} tool={tool} close={() => inspect(undefined)} />}
      {selected && <SkillView skill={selected} desk={desk} editable close={() => show(undefined)} />}
    </div>
  )
}
