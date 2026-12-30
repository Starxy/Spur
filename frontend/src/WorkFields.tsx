import { useState, type ReactNode } from "react"
import { BookOpen, Eye, FolderUp, Plus, Wrench } from "lucide-react"
import { desktop } from "./desktop"
import {
  emptyPlan,
  modelLabel,
  modes,
  names,
  plan,
  skillLimit,
  skillTitle,
  unavailable,
  type Member,
  type Mode,
  type Participant,
  type Runtime,
  type Skill,
  type Workbench,
  type WorkPlan,
} from "./api"
import { Dialog, Icon, SearchBox, type Desk } from "./shared"
import { MethodLibrary, SkillEditor, SkillView, RegisterTool } from "./Resources"


export function skillLabels(work: WorkPlan, data: Workbench) {
  return data.skills.filter((s) => work.skills.includes(s.id)).map((s) => skillTitle(s) + " v" + s.version)
}
export function toolLabels(work: WorkPlan, data: Workbench) {
  return data.tools
    .filter((t) => work.tools.includes(t.id))
    .map((t) => t.label + (t.revoked ? "（已撤回）" : "") + (t.port ? "（" + t.name + " · " + t.port +
      (work.save_responses.includes(t.id) ? " · 保存正文" : " · 仅摘要") + "）" : ""))
}
export function environmentTitle(work: WorkPlan) {
  return work.environment === "python" ? "Python 3.12" : "独立工作区"
}
export function accessText(...plans: WorkPlan[]) {
  const tools = plans.flatMap(p => p.tools)
  const terminal = plans.some(p => p.terminal === "write")
  const runs = plans.some(p => p.environment === "python")
  return [
    terminal || tools.includes("write_output") ? "可保存文件" : "文件只读",
    runs && "可运行 Python",
    tools.includes("replay_python") && "可复跑交回程序",
    tools.includes("record_finding") && "可记研究发现",
    terminal ? "可执行命令" : plans.some(p => p.terminal === "read") && "只读终端",
    tools.some(t => t.startsWith("export_")) && "可写出到目录",
    tools.some(t => t.startsWith("ext_")) && "可调用本机服务",
    plans.some(p => p.save_responses.some(id => p.tools.includes(id))) && "保存工具返回正文",
  ].filter(Boolean).join(" · ")
}
export function scopeText(work: WorkPlan) {
  const capabilities = [
    work.environment === "python" ? "Python 实验" : work.tools.includes("write_output") ? "可保存文件" : "",
    work.tools.includes("record_finding") ? "可记研究发现" : "",
    work.tools.some(t => t.startsWith("export_")) ? "含目录授权" : "",
    work.tools.includes("convene") && "can_ask" in work && work.can_ask ? "可发起会商" : "",
    work.tools.includes("request_review") ? "可安排复核" : "",
    work.tools.includes("replay_python")
      ? "可复跑交回程序"
      : work.tools.includes("read_artifact")
        ? "可读交回件"
        : "",
    modes[work.terminal],
  ]
  return capabilities.filter(Boolean).join(" · ")
}
export function WorkSummary({ work, data }: { work: WorkPlan; data: Workbench }) {
  return (
    <>
      <span className="hint">
        {environmentTitle(work)} · {modes[work.terminal]}
      </span>
      {!!work.skills.length && <span className="hint">技能　{skillLabels(work, data).join("、")}</span>}
      {!!work.tools.length && <span className="hint">工具　{toolLabels(work, data).join("、")}</span>}
    </>
  )
}

export function Capabilities({
  desk, person, count, route, scope, children,
}: {
  desk: Desk
  person: Member | Participant
  count: number
  route: "chat" | "direct" | "team"
  scope?: Participant[]
  children?: ReactNode
}) {
  const { data } = desk
  const single = route === "chat"
  const configured = "member_id" in person
    ? data.members.find((p) => p.id === person.member_id && p.revision === person.revision)
    : person
  const check = data.runtimes[person.runtime]
  const issue = unavailable(person, check, data.runtimes.codex)
  const team = scope && scope.length > 1
  const notes: string[] = []
  const runs = person.environment === "python"
  const writes = person.terminal === "write" || person.tools.includes("write_output")
  const replay = person.tools.includes("replay_python")
  const notebook = person.tools.includes("record_finding")
  const missing = configured?.skills.filter((s) => !person.skills.includes(s)) || []
  if (!count && single) notes.push("需要引用已有材料时，可在发送栏选择版本。")
  if (missing.length)
    notes.push("课题未启用成员技能 " + skillLabels({ ...person, skills: missing }, data).join("、") + "。")
  else if (!person.skills.length)
    notes.push(configured?.skills.length === 0 ? "成员设置中未分配技能。" : "本轮未分配技能。")
  if (!runs && !replay) {
    const where = !single && configured?.environment === "python" ? "课题未开放" : "成员未配置"
    notes.push((writes ? "可保存文件，" : "") + where + "受控 Python。")
  }
  if (replay) notes.push("复跑仅限本次送审的程序，须先读完指定文件。")
  if (notebook) notes.push("可记录研究发现。你能查看，成员只能回看自己在本会话中的记录。")
  if (person.tools.includes("convene")) {
    notes.push(route === "team" && "can_ask" in person && person.can_ask
      ? "可发起专题会商。每位同伴预留一问一答，连续收到的同题答复可以一起投递。"
      : "专题会商仅限自主委托，还需允许发起人咨询同伴。")
  }
  if (person.tools.some((t) => t.startsWith("ext_"))) notes.push("本机工具会收到调用参数，请核对服务与留存范围。")
  for (const dest of data.tools.filter(t => t.destination && person.tools.includes(t.id))) {
    notes.push(dest.revoked ? "「" + dest.destination + "」已撤回，本轮不再开放。" :
      "可向「" + dest.destination + "」写出新文件，无法读取目录或覆盖原件。")
  }
  if (route === "direct") notes.push("直接指派关闭派工、文件复核和同伴咨询。")
  if (route === "team") notes.push("负责人可以委派核验。单独附加的材料按人分享。")
  if (person.runtime === "codex" && check.models.some((m) => m.id === person.model && !m.effort))
    notes.push("此 Codex 模型请求 low 推理强度。实际强度以连接回执为准。")
  return (
    <details className={single ? "capabilities" : "capabilities scope-list"}>
      <summary>
        {team ? "可派工给 " + (scope.length - 1) + " 位同伴 · 查看各自授权" : "本轮权限"}
        {team ? <span className="hint">独立工作区 · {accessText(...scope)}</span> : (single ? " · " : " · 独立工作区 · ") + accessText(person)}
        {!!issue && " · 连接待核对"}
      </summary>
      {children || <>
        <p>{names[person.runtime]} · {modelLabel(person, data)}</p>
        <p>{count} 份材料 · {person.skills.length} 项技能</p>
        <WorkSummary work={person} data={data} />
      </>}
      {notes.map((line) => <p key={line}>{line}</p>)}
      {issue && <button className="link" type="button" onClick={desk.connections}>{issue}　检查连接</button>}
    </details>
  )
}

export function WorkFields({
  desk,
  value,
  runtime,
  update,
  limit,
  lead = false,
}: {
  desk: Desk
  value: WorkPlan
  runtime: Runtime
  update: (work: WorkPlan) => void
  limit?: Member
  lead?: boolean
}) {
  const { data } = desk
  const [add, create] = useState<"skill" | "tool" | "method">()
  const [preview, show] = useState<Skill>()
  const [skillFilter, setSkillFilter] = useState("")
  const check = data.runtimes.codex
  const python = value.environment === "python"
  const tools = data.tools.filter(
    (t) =>
      (!limit || limit.tools.includes(t.id)) && (!limit || t.id !== (lead ? "replay_python" : "request_review"))
  )
  const skills = data.skills.filter((s) => !limit || limit.skills.includes(s.id))
  const destinations = tools.filter(t => t.destination && (!t.revoked || value.tools.includes(t.id)))
  const regularCount = value.tools.filter(t => !t.startsWith("export_")).length
  const deliveryCount = value.tools.length - regularCount
  const families = [...new Set(skills.map(s => s.family))].map(family => {
    const versions = skills.filter(s => s.family === family)
    const selected = versions.find(s => value.skills.includes(s.id))
    return { family, versions, selected, skill: selected || versions[0] }
  })
  const terms = skillFilter.toLowerCase().split(/\s+/).filter(Boolean)
  const visible = families.length <= 6 || !terms.length ? families : families.filter(({ selected, skill: s }) => {
    const description = [skillTitle(s), s.description, s.slug && "$" + s.slug, s.short_description,
      s.explicit_only && "仅点名", selected && "已选"].filter(Boolean).join(" ").toLowerCase()
    return terms.every(term => description.includes(term))
  })
  const full = value.skills.length >= skillLimit
  const capable = runtime === "codex" && (!limit || limit.terminal !== "off")
  const supportsPython = !limit || limit.environment === "python"
  const pythonTools = ["write_output", "run_python"]
  const allowedRunner = !limit || pythonTools.every((t) => limit.tools.includes(t))
  const canCalculate = supportsPython && allowedRunner && check.python
  const canReview = !limit || (!lead && limit.tools.includes("read_artifact"))
  const has = (id: string) => value.tools.includes(id)
  const needTerminal = supportsPython && !allowedRunner && value.terminal !== "write"
  const tooMany = (ids: string[]) => new Set([...value.tools, ...ids]).size > 16
  function set(change: Partial<WorkPlan>) {
    const next = { ...plan(value), ...change }
    if (next.terminal !== "write" && !next.tools.includes("write_output"))
      next.tools = next.tools.filter(t => !t.startsWith("export_"))
    update({
      ...next,
      skills: [...next.skills].sort(),
      tools: [...new Set(next.tools)].sort(),
      save_responses: next.save_responses.filter((id) => next.tools.includes(id)).sort(),
    })
  }
  function environment(on: boolean) {
    if (on)
      set({
        environment: "python",
        terminal: value.terminal,
        tools: allowedRunner ? [...value.tools, ...pythonTools] : value.tools,
      })
    else set({ environment: "standard", tools: value.tools.filter((t) => !pythonTools.includes(t)) })
  }
  function shell(mode: Mode) {
    if (mode === "read")
      set({
        terminal: mode,
        environment: "standard",
        tools: value.tools.filter((t) => !pythonTools.includes(t) && t !== "replay_python"),
      })
    else set({ terminal: mode, environment: mode === "off" && !has("run_python") ? "standard" : value.environment })
  }
  function toggle(id: string, checked: boolean) {
    let tools = checked ? [...value.tools, id] : value.tools.filter((t) => t !== id)
    if (id === "run_python" && checked) tools.push("write_output")
    if (id === "read_artifact" && !checked) tools = tools.filter((t) => t !== "replay_python")
    if (id === "write_output" && !checked) tools = tools.filter((t) => t !== "run_python")
    set({
      tools,
      environment: !tools.includes("run_python") && value.terminal !== "write" ? "standard" : value.environment,
    })
  }
  function assign(family: string, id: string) {
    const rest = value.skills.filter((key) => !skills.some((s) => s.id === key && s.family === family))
    set({ skills: id ? [...rest, id] : rest })
  }
  return (
    <>
      <div className="work-presets">
        <div className="line" role="group" aria-label="工作权限预设">
          <span>权限预设</span>
          <button type="button" className="secondary small" onClick={() => set({ ...emptyPlan, skills: value.skills })}>
            阅读
          </button>
          {["search_literature", "inspect_tables"].map((id) => (
            <button
              type="button"
              className="secondary small"
              key={id}
              disabled={!tools.some((t) => t.id === id)}
              onClick={() => set({ ...emptyPlan, tools: [id], skills: value.skills })}
            >
              {id === "search_literature" ? "查文献" : "核对样本"}
            </button>
          ))}
          <button type="button" className="secondary small" disabled={!canCalculate}
            onClick={() => set({ ...emptyPlan, environment: "python", tools: pythonTools, skills: value.skills })}>
            受控计算
          </button>
          <button type="button" className="secondary small" disabled={!canReview}
            onClick={() => set({ ...emptyPlan, tools: ["read_artifact"], skills: value.skills })}>
            独立复核
          </button>
        </div>
        <p className="hint">
          切换会关闭终端并重选工具，保留技能。可继续逐项调整。
          {!canCalculate && (supportsPython && allowedRunner ? "计算需先通过沙箱自检。" : "成员尚未开放受控计算。")}
          {!canReview && (lead ? "复核需交给其他成员。" : "成员尚未开放读取交回件。")}
        </p>
        {(has("search_literature") || has("inspect_tables") || has("record_finding")) && (
          <p className="hint">
            已选　{tools.filter((t) => has(t.id)).map((t) => t.label).join("、")}
            {!has("record_finding") && tools.some((t) => t.id === "record_finding") && "。如需保留发现，可在下方工具中勾选研究记录。"}
          </p>
        )}
        {has("read_artifact") && !has("replay_python") && (
          <p className="hint">可读取获准的交回件。独立会话在发起自主委托时选择，复跑另行授权。</p>
        )}
      </div>
      <div className="form-grid work-fields">
        <label>
          工作环境
          <select
            aria-label="工作环境"
            value={value.environment}
            onChange={(e) => environment(e.target.value === "python")}
          >
            <option value="standard">独立工作区</option>
            {supportsPython && (
              <option
                disabled={
                  !check.python ||
                  value.terminal === "read" ||
                  needTerminal ||
                  (allowedRunner && tooMany(pythonTools))
                }
                value="python"
              >
                Python 3.12 实验
              </option>
            )}
          </select>
        </label>
        <label>
          本机终端
          <select
            aria-label="本机终端"
            value={value.terminal}
            onChange={(e) => shell(e.target.value as Mode)}
            disabled={!capable}
          >
            <option value="off">关闭原生终端</option>
            {capable && (
              <option value="read" disabled={!check.terminal.includes("read")}>
                只读工作区
              </option>
            )}
            {capable && (!limit || limit.terminal === "write") && (
              <option value="write" disabled={!check.terminal.includes("write")}>
                允许写入输出目录 outputs
              </option>
            )}
          </select>
        </label>
      </div>
      <div className="hint work-effects">
        {python ? (
          <p>
            使用专用 Codex 沙箱和 Python 标准库。
            {has("run_python") ? "已启用保存文件和运行 Python 工具，单次最多 30 秒。" : "可通过终端运行 Python。"}仅
            outputs 可写，禁止联网。
          </p>
        ) : (
          <p>
            {value.terminal === "write"
              ? "可执行命令。inputs 只读，只有 outputs 可写，终端禁网。"
              : value.terminal === "read"
                ? "可运行只读命令，不能写文件或联网。"
                : has("write_output")
                  ? "仅可用工具保存输出，不开放命令行。"
                  : has("replay_python")
                    ? "仅复核任务可在独立沙箱复跑收到的原版 Python 文件。"
                    : "工作区文件只读，不能运行命令或保存输出。"}
          </p>
        )}
        {has("record_finding") && <p>可在工作台保存研究发现，原件和输出文件的权限不变。</p>}
        {needTerminal && <p>该成员未启用运行工具。使用 Python 环境前需明确允许写入 outputs。</p>}
        {supportsPython && value.terminal === "read" && !needTerminal && (
          <p>只读终端不允许实验。可先关闭原生终端，再选 Python 环境。</p>
        )}
        {((allowedRunner && tooMany(pythonTools) && supportsPython) || value.tools.length === 16) && (
          <p>最多选择 16 项工具。启用 Python 实验需为保存和运行保留两项。</p>
        )}
        {supportsPython && !check.python && !check.checking && !check.checking_tools && (
          <button type="button" className="link" onClick={desk.connections}>
            Python 环境未就绪，检查连接
          </button>
        )}
      </div>
      <div className="work-pickers">
        <details>
          <summary>
            <BookOpen size={16} />
            技能 Skills <span className="grow" />
            <span>{value.skills.length ? "已选 " + value.skills.length : "未分配"}</span>
          </summary>
          {families.length > 6 && (
            <div onKeyDown={e => { if (e.key === "Enter" && e.target instanceof HTMLInputElement) e.preventDefault() }}>
              <SearchBox value={skillFilter} set={setSkillFilter} hint="查找技能、命令或用途" />
            </div>
          )}
          {full && <p className="hint">已选满 {skillLimit} 项，取消一项后可以继续添加。</p>}
          {!!families.length && !visible.length && <p className="hint">没有匹配的技能。</p>}
          {visible.map(({ family, versions, selected, skill: s }) => {
            return (
              <div className="permission-row" key={family}>
                <label className="grow">
                  <input
                    type="checkbox"
                    aria-label={"分配技能 " + skillTitle(s)}
                    checked={!!selected}
                    disabled={!selected && full}
                    onChange={(e) => assign(family, e.target.checked ? s.id : "")}
                  />
                  <span className="grow">
                    {skillTitle(s)}　<span className="version">v{s.version}</span>
                    <span className="hint">{s.explicit_only && "仅点名 · "}{s.short_description || s.description}</span>
                  </span>
                </label>
                {selected && versions.length > 1 && (
                  <select
                    aria-label={skillTitle(s) + "的版本"}
                    value={s.id}
                    onChange={(e) => assign(family, e.target.value)}
                  >
                    {versions.map((v) => (
                      <option value={v.id} key={v.id}>
                        v{v.version}
                      </option>
                    ))}
                  </select>
                )}
                <Icon label={"查看技能 " + skillTitle(s)} onClick={() => show(s)}>
                  <Eye size={15} />
                </Icon>
              </div>
            )
          })}
          {!families.length && (
            <p className="hint">{limit ? "该成员尚未分配技能。" : "可保存工作方法或导入 SKILL.md。"}</p>
          )}
          {!limit && (
            <div className="line">
              <button type="button" className="link" disabled={full} onClick={() => create("method")}>
                <BookOpen size={14} />
                {desktop ? "从技能目录选择" : "从科研方法选择"}
              </button>
              <button type="button" className="link" disabled={full} onClick={() => create("skill")}>
                <Plus size={14} />
                新建并分配技能
              </button>
            </div>
          )}
        </details>

        <details>
          <summary>
            <Wrench size={16} />
            MCP 工具 <span className="grow" />
            <span>{regularCount ? "已选 " + regularCount : "未追加"}</span>
          </summary>
          <p className="hint">
            材料读取和角色所需的协作工具随任务开放。{!limit && "文件复核相关工具仅用于自主委托。"}
          </p>
          {tools.filter(t => !t.destination).map((t) => {
            const disabled =
              (!has(t.id) && value.tools.length >= 16) ||
              (t.id === "run_python" && (!python || (!has(t.id) && tooMany(pythonTools)))) ||
              (t.id === "replay_python" &&
                !has(t.id) &&
                (!has("read_artifact") || !check.python || value.terminal === "read")) ||
              (t.id === "write_output" && value.terminal === "read")
            return (
              <div key={t.id} className={"permission-row" + (t.port ? " external" : "")}>
                <label className="grow">
                  <input
                    type="checkbox"
                    aria-label={t.label}
                    checked={has(t.id)}
                    disabled={disabled}
                    onChange={(e) => toggle(t.id, e.target.checked)}
                  />
                  <span className="grow">
                    {t.label}
                    <span className="hint">
                      {t.port ? "127.0.0.1:" + t.port + " · " + t.name + " · " + t.sha256?.slice(0, 8) : t.id}
                    </span>
                    <span className="hint">
                      {t.id === "replay_python" && !has("read_artifact")
                        ? "先勾选读取交回件。执行前须读完指定文件。"
                        : t.id === "replay_python" && value.terminal === "read"
                          ? "只读终端不允许复跑。"
                          : t.id === "replay_python" && !check.python
                            ? "请先检查专用 Codex 沙箱。"
                            : t.id === "run_python" && !python
                              ? "先选择 Python 实验环境。"
                              : t.id === "write_output" && value.terminal === "read"
                                ? "只读终端不允许写文件。"
                                : t.description}
                    </span>
                    {t.id === "replay_python" && has(t.id) && (
                      <span className="hint warn-text">程序可读取本人的授权材料。只复跑可信代码。</span>
                    )}
                    {t.port && has(t.id) && <span className="hint warn-text">此服务会收到成员提供的参数。</span>}
                  </span>
                </label>
                {!!t.port && has(t.id) && (
                  <label className="grow retention">
                    <input
                      type="checkbox"
                      aria-label={"保存" + t.label + "的返回正文"}
                      disabled={!!limit && !limit.save_responses.includes(t.id)}
                      checked={value.save_responses.includes(t.id)}
                      onChange={(e) => set({
                        save_responses: e.target.checked
                          ? [...value.save_responses, t.id]
                          : value.save_responses.filter((id) => id !== t.id),
                      })}
                    />
                    <span>
                      在本机保存返回正文
                      <span className="hint">
                        {limit && !limit.save_responses.includes(t.id)
                          ? "成员设置只允许保留摘要。"
                          : "可在工作记录中核对原文。未勾选时仅保留来源和摘要。"}
                      </span>
                    </span>
                  </label>
                )}
              </div>
            )
          })}
          {!limit && (
            <button
              type="button"
              className="link"
              disabled={value.tools.length >= 16}
              onClick={() => create("tool")}
            >
              <Plus size={14} />
              接入并分配本机工具
            </button>
          )}
        </details>
        {!!destinations.length && (
          <details>
            <summary>
              <FolderUp size={16} />交付目录<span className="grow" />
              <span>{deliveryCount ? "已选 " + deliveryCount : "未授权"}</span>
            </summary>
            <p className="hint">只允许新建文件。需先在 MCP 工具中勾选保存文件，或启用可写终端。</p>
            {destinations.map(t => (
              <label className="permission-row folder-permission" key={t.id}>
                <input type="checkbox" aria-label={t.label} checked={has(t.id)}
                  disabled={!has(t.id) && (!desktop || t.revoked || (!has("write_output") && value.terminal !== "write") || tooMany([t.id]))}
                  onChange={e => toggle(t.id, e.target.checked)} />
                <span className="grow">{t.label}
                  <span className={"hint" + (t.revoked ? " warn-text" : "")}>
                    {t.revoked ? "已撤回，请取消勾选后保存。" : t.description}
                  </span>
                </span>
              </label>
            ))}
          </details>
        )}
      </div>
      {add === "skill" && <SkillEditor close={() => create(undefined)} saved={(s) => assign(s.family, s.id)} />}
      {add === "method" && (
        <Dialog title={desktop ? "从技能目录选择" : "科研方法"} close={() => create(undefined)} className="skill-editor">
          <div className="dialog-body">
            <MethodLibrary desk={desk} saved={(s) => {
              assign(s.family, s.id)
              create(undefined)
            }} />
          </div>
        </Dialog>
      )}
      {add === "tool" && <RegisterTool close={() => create(undefined)} saved={(t) => toggle(t.id, true)} />}
      {preview && <SkillView skill={preview} desk={desk} close={() => show(undefined)} />}
    </>
  )
}

export function ProjectAccess({
  desk,
  person,
  initial,
  lead,
  close,
  save,
}: {
  desk: Desk
  person: Member
  initial: WorkPlan
  lead: boolean
  close: () => void
  save: (plan: WorkPlan) => void
}) {
  const [work, set] = useState(() => plan(initial))
  return (
    <Dialog className="work-access" title={person.name + "的委托权限"} close={close}>
      <div className="dialog-body form-body">
        <p>只在这项课题的委托中生效。可选范围由成员设置决定。</p>
        <WorkFields desk={desk} limit={person} lead={lead} runtime={person.runtime} value={work} update={set} />
        {!person.skills.length && !person.tools.length && person.terminal === "off" && (
          <p className="hint">要运行实验或读取交回件，请先在「我的成员」中为{person.name}分配相应工具。</p>
        )}
        <div className="recipient">
          <div>
            <strong>保存课题后生效</strong>
            <WorkSummary work={work} data={desk.data} />
          </div>
        </div>
      </div>
      <div className="actions">
        <button type="button" className="quiet" onClick={() => set(emptyPlan)}>
          全部关闭
        </button>
        <span className="spacer" />
        <button type="button" className="secondary" onClick={close}>
          取消
        </button>
        <button type="button" className="primary" onClick={() => save(work)}>
          确认选择
        </button>
      </div>
    </Dialog>
  )
}
