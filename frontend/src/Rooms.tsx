import { useState } from "react"
import { applyChange, ChangeImpact, previewChange, type Change } from "./ChangeImpact"
import { Check, Eye, FileStack, FolderPlus, MessagesSquare, ShieldCheck, UserPlus } from "lucide-react"
import { ProjectAccess, accessText } from "./WorkFields"
import { Avatar } from "./Avatar"
import { EnginePicker } from "./EnginePicker"
import { FileIcon, Import } from "./Files"
import { RoomList } from "./RoomList"
import { desktop, local } from "./desktop"
import { NewRoomDirectory, directoryLabel, useDirectoryChoice } from "./RoomDirectory"
import {
  api,
  emptyPlan,
  plan,
  type WorkPlan,
  goRoom,
  names,
  size,
  useAction,
  type Kind,
  type Member,
  type Participant,
  type Room,
} from "./api"
import { Busy, Confirm, Dialog, ErrorNote, Icon, SearchBox, type Desk } from "./shared"

export function RoomsPage({ desk }: { desk: Desk }) {
  const [editor, edit] = useState<Kind>()
  const [keyword, search] = useState("")
  const [filter, setFilter] = useState<Kind | "all" | "archived">("all")
  const { rooms, members } = desk.data
  const list = rooms.filter(
    (r) =>
      (filter === "archived"
        ? r.stage === "archived"
        : r.stage !== "archived" && (filter === "all" || filter === r.kind)) &&
      [r.title, r.goal, ...members.filter((m) => r.member_ids.includes(m.id)).map((m) => m.name)]
        .join(" ")
        .toLowerCase()
        .includes(keyword.trim().toLowerCase())
  )
  const available = members.filter((m) => !m.disabled)
  return (
    <div className="page-scroll">
      <div className="page rooms">
        <div className="heading">
          <h1>课题与群聊</h1>
          <div className="line">
            <button className="secondary" onClick={() => edit("group")}>
              <MessagesSquare size={16} />
              新建群聊
            </button>
            <button className="primary" onClick={() => edit("project")}>
              <FolderPlus size={16} />
              新建课题
            </button>
          </div>
        </div>
        {rooms.length > 0 ? (
          <>
            <div className="filter-bar">
              <div className="segments">
                {(
                  [
                    ["all", "全部"],
                    ["project", "课题"],
                    ["group", "群聊"],
                    ["archived", "已归档"],
                  ] as const
                ).map(([id, label]) => (
                  <button key={id} aria-pressed={filter === id} onClick={() => setFilter(id)}>
                    {label}
                  </button>
                ))}
              </div>
              <SearchBox value={keyword} set={search} hint="查找名称、目标或成员" />
            </div>
            {list.length ? (
              <RoomList desk={desk} rooms={list} />
            ) : (
              <div className="empty">
                {keyword ? "没有符合条件的记录。" : filter === "archived" ? "还没有归档。" : "暂时没有记录。"}
              </div>
            )}
          </>
        ) : (
          <div className="empty-view room-start">
            <div className="faces-line">
              {available.length ? (
                available.slice(0, 4).map((m) => <Avatar key={m.id} color={m.color} size={48} />)
              ) : (
                <>
                  <Avatar color="indigo" size={46} />
                  <Avatar color="jade" size={50} />
                  <Avatar color="sky" size={46} />
                </>
              )}
            </div>
            <h3>{available.length >= 2 ? "先讨论，还是直接交给团队？" : "从第一个课题开始"}</h3>
            <p>
              群聊可以点名多人，也可以转为课题。
              <br />
              课题可以持续跟进任务、讨论、成果和决定。
            </p>
            {available.length < 2 && (
              <button className="link" onClick={() => desk.edit({})}>
                <UserPlus size={15} />
                创建成员
              </button>
            )}
          </div>
        )}
        {editor && <RoomEditor desk={desk} kind={editor} close={() => edit(undefined)} />}
      </div>
    </div>
  )
}

type Choice = WorkPlan & Pick<Participant, "member_id" | "revision" | "duty" | "can_ask" | "materials" | "library" | "engine">
function choose(person: Member): Choice {
  return { member_id: person.id, revision: person.revision, duty: "", can_ask: false, materials: [], ...emptyPlan }
}
function original(p: Participant): Choice {
  const { member_id, revision, duty, can_ask, materials, library } = p
  return { member_id, revision, duty, can_ask, materials, library: library ?? [], engine: p.engine ?? null, ...plan(p) }
}

function MaterialPicker({
  desk,
  person,
  initial,
  project,
  close,
  save,
}: {
  desk: Desk
  person: Member
  initial: Choice
  project: boolean
  close: () => void
  save: (materials: string[], library: string[]) => void
}) {
  const [attached, setAttached] = useState(initial.materials)
  const [library, setLibrary] = useState(initial.library ?? [])
  const [browsing, browse] = useState(false)
  const [term, filter] = useState("")
  const search = initial.tools.includes("search_material")
  const [ids, select, other, limit] = browsing
    ? [library, setLibrary, attached, 256] as const
    : [attached, setAttached, library, 12] as const
  const files = desk.data.materials.filter((f) => (f.name + " " + f.sha256).toLowerCase().includes(term.toLowerCase().trim()))
  const available = files.filter(f => !other.includes(f.id) && !ids.includes(f.id))
  return (
    <Dialog title={person.name + "的材料"} close={close} className="access team-picker">
      <div className="dialog-body">
        {project && (search || library.length > 0) && (
          <div className="segments">
            <button type="button" aria-pressed={!browsing} onClick={() => browse(false)}>随附材料 {attached.length}</button>
            <button type="button" aria-pressed={browsing} onClick={() => browse(true)}>资料集 {library.length}</button>
          </div>
        )}
        <p className="hint">{browsing
          ? "成员只能在委托中检索和查阅这些材料。材料不会加入群聊或复制到工作区。新版本需另行授权。"
          : "只授权所选版本。" + person.name + "可以在回答中引用内容。未获授权的成员不能直接打开原件。"}</p>
        {project && !search && <p className="hint">需要资料集时，先在{person.tools.includes("search_material") ? "委托权限" : "成员设置和委托权限"}中开启「检索材料」。</p>}
        <div className="filter-bar">
          <SearchBox value={term} set={filter} hint="按文件名或版本查找" />
          <Import
            secondary
            onAdded={(items) => {
              filter("")
              select((current) => [...new Set([...current, ...items.map((f) => f.id).filter(id => !other.includes(id))])].slice(0, limit))
            }}
          />
        </div>
        {browsing && !!term.trim() && available.length > 1 && (
          <button type="button" className="link small" disabled={ids.length + available.length > limit}
            onClick={() => select([...ids, ...available.map(f => f.id)])}>勾选匹配的 {available.length} 份</button>
        )}
        <div className="access-files" key={String(browsing)}>
          {files.map((f) => (
            <div className="access-file" key={f.id}>
              <label>
                <input
                  type="checkbox"
                  checked={ids.includes(f.id)}
                  disabled={other.includes(f.id) || (!ids.includes(f.id) && ids.length >= limit)}
                  onChange={(e) => select(e.target.checked ? [...ids, f.id] : ids.filter((x) => x !== f.id))}
                />
                <FileIcon name={f.name} />
                <span className="grow">
                  <strong>{f.name}</strong>
                  <span className="hint">
                    {size(f.size)}　版本 {f.sha256.slice(0, 8)}
                    {other.includes(f.id) && (browsing ? " · 已随附" : " · 已入资料集")}
                  </span>
                </span>
              </label>
              <Icon label={"预览 " + f.name} onClick={() => desk.preview(f.id)}>
                <Eye size={16} />
              </Icon>
            </div>
          ))}
          {!files.length && (
            <div className="empty">{term ? "没有匹配的文件。" : "还没有材料，可以先上传到材料库。"}</div>
          )}
        </div>
        <p className="hint footnote">已选 {ids.length} / {limit} 份。保存{project ? "课题" : "群聊"}设置后生效。</p>
      </div>
      <div className="actions">
        <button type="button" className="quiet" onClick={() => select([])} disabled={!ids.length}>
          {browsing ? "清空资料集" : "清空选择"}
        </button>
        <span className="spacer" />
        <button type="button" className="secondary" onClick={close}>
          取消
        </button>
        <button type="button" className="primary" onClick={() => save(attached, library)}>
          确认选择
        </button>
      </div>
    </Dialog>
  )
}

export function RoomEditor({
  desk,
  kind,
  room,
  invite,
  close,
}: {
  desk: Desk
  kind: Kind
  invite?: Member
  room?: Room
  close: () => void
}) {
  const [initial] = useState(room)
  const folder = useDirectoryChoice()
  const project = kind === "project"
  const promote = initial?.kind === "group" && project
  const [title, name] = useState(initial?.title || "")
  const [goal, describe] = useState(initial?.goal || "")
  const [lead, appoint] = useState(initial?.lead_id || "")
  const [choices, set] = useState<Choice[]>(() => {
    const roster = initial?.members.filter((p) => !p.disabled).map(original) || []
    if (invite && !roster.some(p => p.member_id === invite.id)) roster.push(choose(invite))
    return roster
  })
  const [picking, pick] = useState<Member>()
  const [working, permissions] = useState<Member>()
  const [confirm, ask] = useState<Change>()
  const action = useAction()
  const people = desk.data.members.filter((m) => !m.disabled)
  // Offer the default team only for an empty new project. A namesake or a
  // personal skill with a similar name cannot silently inherit this grant.
  const templates = desk.data.role_templates
  const reviewers = templates.flatMap(t => {
    const person = people.find(m => m.name === t.name && m.role === t.role && m.instructions === t.instructions)
    if (!person) return []
    return [{
      ...choose(person),
      skills: t.skills.filter(id => person.skills.includes(id)),
      tools: person.tools.filter(tool => tool === "search_material"),
    }]
  })
  const offerTeam = project && !initial && !choices.length && reviewers.length >= 3 &&
    reviewers.length === templates.length
  const stale =
    initial?.revision !== room?.revision ||
    choices.some((p) => !people.some((m) => m.id === p.member_id && m.revision === p.revision))
  const data = {
    kind,
    title: title.trim(),
    goal: goal.trim(),
    lead_id: lead || null,
    members: choices.map((p) => ({
      ...p,
      can_ask: !!lead && p.can_ask,
      duty: p.duty.trim(),
      tools: p.tools.filter((t) => t !== (p.member_id === lead ? "replay_python" : "request_review")),
    })),
  }
  const missingSearch = choices.filter(p => p.library?.length && !p.tools.includes("search_material"))
  const modelChanges = choices.filter(p => p.engine?.runtime !== initial?.members.find(m => m.member_id === p.member_id)?.engine?.runtime ||
    p.engine?.model !== initial?.members.find(m => m.member_id === p.member_id)?.engine?.model)
  const invalid = folder.busy || !data.title || (!project && choices.length < 2) || choices.length > 16 || stale || !!missingSearch.length
  const scopeChanged =
    !!initial &&
    (promote ||
      (!project && data.goal !== initial.goal) ||
      data.lead_id !== initial.lead_id ||
      JSON.stringify(data.members) !== JSON.stringify(initial.members.map(original)))
  const onlyModels = !!initial && !promote && (project || data.goal === initial.goal) && data.lead_id === initial.lead_id &&
    JSON.stringify(data.members.map(p => ({...p,engine:null}))) ===
      JSON.stringify(initial.members.map(p => ({...original(p),engine:null})))
  const label = promote ? "转为课题" : initial ? "保存设置" : project ? "创建课题" : "创建群聊"
  function update(id: string, change: Partial<Choice>) {
    set(choices.map((p) => (p.member_id === id ? { ...p, ...change } : p)))
  }
  function toggle(m: Member, checked: boolean) {
    if (!checked && lead === m.id) appoint("")
    set(checked ? [...choices, choose(m)] : choices.filter((p) => p.member_id !== m.id))
  }
  async function save() {
    const result = !initial && folder.choice && desktop
      ? await local(desktop.createInFolder(data, folder.choice.token, folder.access))
      : await api<Room>("/rooms" + (initial ? "/" + initial.id : ""), initial ? "PUT" : "POST", {
        ...data,
        revision: initial?.revision,
      })
    close()
    if (!initial || promote) goRoom(result.id, promote ? "discussion" : undefined)
  }
  return (
    <Dialog
      className="room-editor"
      title={promote ? "将群聊转为课题" : (initial ? "管理" : "新建") + (project ? "课题" : "群聊")}
      close={close}
      busy={action.busy || folder.busy}
    >
      <form
        onSubmit={(e) => {
          e.preventDefault()
          if (invalid) return
          if (scopeChanged && initial) void action.run(
            () => previewChange("/rooms/" + initial.id, { ...data, revision: initial.revision }), ask
          )
          else void action.run(save)
        }}
      >
        <div className="dialog-body form-body">
          <label>
            {project ? "课题名称" : "群聊名称"}
            <input
              data-focus
              required
              maxLength={100}
              value={title}
              onChange={(e) => name(e.target.value)}
              placeholder={project ? "例如，基于多源数据的城市热风险评估与预警" : "例如，论文讨论"}
            />
          </label>
          <label>
            {project ? "课题目标（可选）" : "讨论主题（可选）"}
            <textarea
              value={goal}
              onChange={(e) => describe(e.target.value)}
              rows={2}
              maxLength={3000}
              placeholder={project ? "这项研究要解决什么问题？最终希望取得什么成果？" : "这次想讨论什么？"}
            />
          </label>
          {!initial && <NewRoomDirectory field={folder} />}
          {offerTeam && <div>
            <button type="button" className="link" onClick={() => {
              appoint(reviewers[0].member_id)
              set(reviewers)
            }}>
              <UserPlus size={15}/>邀请评议团队
            </button>
            <p className="hint">{templates[0].name} 主持，{templates.slice(1).map(t => t.name).join("、")} 独立评议。
              只选已分配的内置技能和材料检索，材料另选。</p>
          </div>}
          {project && (
            <label>
              课题负责人
              <select
                value={lead}
                onChange={(e) => {
                  const id = e.target.value
                  appoint(id)
                  if (id && !choices.some((p) => p.member_id === id))
                    toggle(
                      people.find((m) => m.id === id)!,
                      true
                    )
                }}
              >
                <option value="">我自己带队</option>
                {people.map((m) => (
                  <option
                    key={m.id}
                    value={m.id}
                    disabled={choices.length >= 16 && !choices.some((p) => p.member_id === m.id)}
                  >
                    {m.name} · {names[choices.find(p => p.member_id === m.id)?.engine?.runtime ?? m.runtime]}
                  </option>
                ))}
              </select>
            </label>
          )}
          {project && (
            <p className="hint">
              {lead
                ? "日常讨论由负责人先答。另选至少两位成员，就能在消息类型中选择独立评议。"
                : "默认由第一位成员答复，可以随时更换。"}
            </p>
          )}
          <div>
            <div className="line enrollment-heading">
              <h3 className="grow">
                参与成员 <span className="hint">已选 {choices.length} / 16</span>
              </h3>
              <button
                type="button"
                className="link small"
                disabled={choices.length >= 16}
                onClick={() =>
                  desk.edit({
                    template: { terminal: "off" },
                    onCreated: (member) => set((current) => [...current, choose(member)]),
                  })
                }
              >
                <UserPlus size={14} />
                创建成员
              </button>
              {people.length > 0 && people.length <= 16 && (
                <button
                  type="button"
                  className="link small"
                  onClick={() =>
                    set(people.slice(0, 16).map((m) => choices.find((p) => p.member_id === m.id) || choose(m)))
                  }
                >
                  全选成员
                </button>
              )}
            </div>
            {kind === "group" && <p className="hint">至少选择两位成员，不会带入他们的单聊。</p>}
            {people.length === 0 && (
              <p className="empty">
                {project ? "可以先保存课题，创建成员后再邀请。" : "还没有成员，需要先创建两位。"}
              </p>
            )}
            <div className="enrollment">
              {people.map((m) => {
                const selected = choices.find((p) => p.member_id === m.id)
                const access = data.members.find((p) => p.member_id === m.id)
                const engine = selected?.engine || m
                const confirmed = desk.data.runtimes[engine.runtime].models.some(o => o.id === engine.model)
                return (
                  <div key={m.id} className="candidate">
                    <div className="line">
                      <label className="line grow">
                        <input
                          type="checkbox"
                          aria-label={"邀请" + m.name}
                          checked={!!selected}
                          disabled={!selected && choices.length >= 16}
                          onChange={(e) => toggle(m, e.target.checked)}
                        />
                        <Avatar size={32} color={m.color} />
                        <span className="grow">
                          {m.name}
                          {lead === m.id && <span className="lead-tag">负责人</span>}
                          <span className="hint">
                            {names[engine.runtime]} · {engine.model}
                            {selected && !confirmed && <span className="warn-text"> · 模型待核对</span>}
                          </span>
                        </span>
                      </label>
                      {selected && (
                        <button
                          type="button"
                          className="quiet small"
                          aria-label={m.name + "的材料"}
                          onClick={() => pick(m)}
                        >
                          <FileStack size={14} />
                          {selected.materials.length || selected.library?.length ? "材料 " + (selected.materials.length + (selected.library?.length ?? 0)) : "另附材料"}
                        </button>
                      )}
                    </div>
                    {selected && (
                      <div className="participant-settings">
                        <input
                          maxLength={160}
                          value={selected.duty}
                          aria-label={m.name + "的分工"}
                          placeholder={"分工默认沿用「" + m.role + "」"}
                          onChange={(e) => update(m.id, { duty: e.target.value })}
                        />
                        <details className="participant-options">
                          <summary aria-label={m.name + (project ? "的模型与权限" : "的模型设置")}>
                            {project ? "模型与权限" : "选择模型"}
                            {project && access && <span>　{accessText(access)}{access.can_ask && " · 可咨询其他成员"}</span>}
                            {!!selected.library?.length && <span> · 资料集 {selected.library.length} 份</span>}
                          </summary>
                          <EnginePicker desk={desk} name={m.name} defaultEngine={m} value={selected.engine}
                            terminal={selected.terminal !== "off"} locked={action.busy}
                            onChange={engine => update(m.id, { engine: engine ?? null })} />
                          {!!lead && (
                            <label className="line">
                              <input
                                aria-label={"允许" + m.name + "咨询其他成员"}
                                type="checkbox"
                                checked={selected.can_ask}
                                onChange={(e) => update(m.id, { can_ask: e.target.checked })}
                              />
                              可咨询其他成员
                            </label>
                          )}
                          {project && (
                            <div className="member-work line">
                              <button
                                type="button"
                                className="link small"
                                aria-label={m.name + "的委托权限"}
                                onClick={() => permissions(m)}
                              >
                                <ShieldCheck size={14} />
                                委托权限
                              </button>
                              <span className="hint grow">
                                {selected.skills.length} 项技能 · {access?.tools.length} 项工具
                              </span>
                            </div>
                          )}
                          {!!selected.materials.length && (
                            <div className="hint">
                              {desk.data.materials
                                .filter((f) => selected.materials.includes(f.id))
                                .map((f) => f.name + " · " + f.sha256.slice(0, 6))
                                .join("、")}
                            </div>
                          )}
                          {!!selected.library?.length && <span className="hint">资料集 {selected.library.length} 份 · 仅委托可检索</span>}
                        </details>
                      </div>
                    )}
                  </div>
                )
              })}
            </div>
          </div>
          <div className="recipient">
            <ShieldCheck size={16} />
            <div>
              {initial && <p>成员共享工作目录 · {directoryLabel(initial)}</p>}
              名称、主题和讨论在成员间共享，单聊保留在原会话。
            </div>
          </div>
        </div>
        {stale && <p className="note">成员或设置已变化，请关闭后重新核对。</p>}
        {missingSearch.map(p => <p key={p.member_id} className="note">
          请为{people.find(m => m.id === p.member_id)?.name}恢复「检索材料」权限，或在材料中清空资料集。
        </p>)}
        <ErrorNote message={action.error} />
        <div className="actions">
          <button type="button" className="secondary" onClick={close} disabled={action.busy}>
            取消
          </button>
          <button className="primary" disabled={invalid || action.busy}>
            {action.busy ? <Busy /> : <Check size={15} />}
            {label}
          </button>
        </div>
      </form>
      {working && (
        <ProjectAccess
          desk={desk}
          person={{ ...working, ...choices.find(p => p.member_id === working.id)?.engine }}
          lead={lead === working.id}
          initial={data.members.find((p) => p.member_id === working.id)!}
          close={() => permissions(undefined)}
          save={(work) => {
            update(working.id, work)
            permissions(undefined)
          }}
        />
      )}
      {picking && (
        <MaterialPicker
          desk={desk}
          person={picking}
          initial={choices.find((p) => p.member_id === picking.id)!}
          project={project}
          close={() => pick(undefined)}
          save={(materials, library) => {
            update(picking.id, { materials, library })
            pick(undefined)
          }}
        />
      )}
      {confirm && (
        <Confirm title="按新安排继续？" label="确认更改" close={() => ask(undefined)}
          danger={confirm.impact.work.length > 0}
          onConfirm={async () => { await applyChange(confirm) }}
          afterConfirm={() => { close(); if (promote && initial) goRoom(initial.id, "discussion") }}>
          {!!modelChanges.length && <p>
            后续消息和获准内容可发给以下模型服务。材料授权按本次选择保留。
            {modelChanges.map(p => {
              const m = people.find(person => person.id === p.member_id)
              const engine = p.engine ?? m
              return m && engine && <span className="hint" key={m.id}>{m.name}　{names[engine.runtime]} · {engine.model}</span>
            })}
          </p>}
          {onlyModels ? <p>默认模型仅用于后续消息。保留已有会话、材料授权和排队任务。</p> :
            <p>新增授权仅用于后续消息和新委托。{promote && "转为课题后不能转回群聊。"}</p>}
          <ChangeImpact change={confirm} desk={desk} />
        </Confirm>
      )}
    </Dialog>
  )
}
